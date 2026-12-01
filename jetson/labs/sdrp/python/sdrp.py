"""SDR ICD v1.0 (SDRP) 메시지 직렬화·수신 공통 모듈.

Python 3.6+ 표준 라이브러리만 사용한다 (Jetson Nano 2GB의 Ubuntu 18.04 Python 3.6.9, Windows PC 공통).
기준 문서: eroun99/SDR 저장소의 docs/ICD/SDR_ICD_v1.0.xlsx
  - TCP, 보드가 서버(기본 포트 5000), PC가 클라이언트
  - 모든 다중 바이트 정수는 Little-endian, 암묵적 패딩 없음
  - 한 메시지 = 공통 HEADER 16 Bytes + type에 해당하는 Payload
"""
import struct

# magic은 uint32 값 0x50524453 이다. Little-endian으로 보내면 53 44 52 50 = b"SDRP".
# (ICD v1.0 필드 정의의 비고에는 "53 44 52 00"으로 적혀 있어 값과 바이트가 서로 다르다.
#  이 모듈은 uint32 값을 따른다. 실제 보드와 연결하기 전에 ICD 작성자에게 확인한다.)
MAGIC = 0x50524453
VERSION = 1
DEFAULT_PORT = 5000

T_CONFIG, T_START, T_STOP, T_ACK, T_DATA = 0x10, 0x11, 0x12, 0x20, 0x30
TYPE_NAME = {T_CONFIG: "CONFIG", T_START: "START", T_STOP: "STOP",
             T_ACK: "ACK", T_DATA: "DATA"}

ST_OK, ST_EIO, ST_EINVAL, ST_ENOSYS = 0, -5, -22, -38
STATUS_NAME = {ST_OK: "OK", ST_EIO: "EIO", ST_EINVAL: "EINVAL", ST_ENOSYS: "ENOSYS"}

FMT_CI16 = 1  # signed int16 I + signed int16 Q

# "<"는 Little-endian + 패딩 없음. 문자 하나가 ICD 필드 정의 표의 한 행이다.
HEADER = struct.Struct("<IBBHII")    # magic, version, type, reserved, seq, payload_len
CONFIG = struct.Struct("<QIIBBhI")   # fc_hz, fs_hz, bw_hz, ch_mask, gain_mode, gain_db, pkt_samples
START = struct.Struct("<I")          # n_blocks
ACK = struct.Struct("<B3xi")         # cmd_type, reserved[3], status
DATA_HEAD = struct.Struct("<QHHI")   # first_sample, num_ch, fmt, n_samples
assert (HEADER.size, CONFIG.size, START.size, ACK.size, DATA_HEAD.size) == (16, 24, 4, 8, 16)


class ProtocolError(Exception):
    """프레임 경계를 더 믿을 수 없는 오류(잘못된 magic·version, 과도한 길이)."""


def channels_of(ch_mask):
    """ch_mask(1=RX1, 2=RX2, 3=RX1+RX2) -> 전송 순서의 채널 번호 목록 [0], [1], [0, 1]."""
    return [i for i in range(2) if ch_mask & (1 << i)]


def pack_msg(msg_type, seq, payload=b""):
    return HEADER.pack(MAGIC, VERSION, msg_type, 0, seq & 0xFFFFFFFF, len(payload)) + payload


def pack_config(fc_hz, fs_hz, bw_hz, ch_mask, gain_mode, gain_db, pkt_samples):
    return CONFIG.pack(fc_hz, fs_hz, bw_hz, ch_mask, gain_mode, gain_db, pkt_samples)


def unpack_config(payload):
    keys = ("fc_hz", "fs_hz", "bw_hz", "ch_mask", "gain_mode", "gain_db", "pkt_samples")
    return dict(zip(keys, CONFIG.unpack(payload)))


def pack_ack(cmd_type, status):
    return ACK.pack(cmd_type, status)


def unpack_ack(payload):
    if len(payload) != ACK.size:
        raise ProtocolError("ACK payload_len {} != 8".format(len(payload)))
    return ACK.unpack(payload)  # (cmd_type, status)


def pack_data(first_sample, num_ch, n_samples, iq_bytes):
    assert len(iq_bytes) == n_samples * num_ch * 4
    return DATA_HEAD.pack(first_sample, num_ch, FMT_CI16, n_samples) + iq_bytes


def unpack_data(payload):
    """DATA Payload -> (first_sample, num_ch, fmt, n_samples, iq_bytes). 길이 식을 검사한다."""
    if len(payload) < DATA_HEAD.size:
        raise ProtocolError("DATA payload_len {} < 16".format(len(payload)))
    first_sample, num_ch, fmt, n_samples = DATA_HEAD.unpack_from(payload)
    if len(payload) != 16 + n_samples * num_ch * 4:
        raise ProtocolError("DATA payload_len {} != 16 + {}*{}*4".format(
            len(payload), n_samples, num_ch))
    return first_sample, num_ch, fmt, n_samples, payload[16:]


def recv_exact(sock, count):
    """count 바이트가 모일 때까지 recv를 반복한다. TCP recv 1회 != 메시지 1개."""
    data = bytearray()
    while len(data) < count:
        part = sock.recv(count - len(data))
        if not part:
            raise EOFError("{}바이트 중 {}바이트에서 연결이 종료되었습니다".format(count, len(data)))
        data.extend(part)
    return bytes(data)


def recv_msg(sock, max_payload):
    """헤더 16 B를 받은 뒤 payload_len 바이트를 받는다. -> (type, seq, payload)"""
    magic, version, msg_type, _reserved, seq, payload_len = HEADER.unpack(recv_exact(sock, 16))
    if magic != MAGIC:
        raise ProtocolError("magic 0x{:08X} != 0x{:08X}".format(magic, MAGIC))
    if version != VERSION:
        raise ProtocolError("version {} != {}".format(version, VERSION))
    if payload_len > max_payload:
        raise ProtocolError("payload_len {} > 허용 상한 {}".format(payload_len, max_payload))
    return msg_type, seq, recv_exact(sock, payload_len)
