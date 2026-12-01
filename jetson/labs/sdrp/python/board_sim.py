"""SDR ICD v1.0 모의 보드(SDRP 서버). 실제 RF 대신 합성 CI16 I/Q를 DATA로 보낸다.

Python 3.6+ 표준 라이브러리만 사용한다. Jetson Nano 2GB(역할 A)와 Windows PC(역할 B의 대역) 모두에서 실행된다.
  RX1: 진폭 1000, 주파수 +fs/16      RX2: 진폭 500, 주파수 -fs/8
두 톤의 주기가 16샘플이므로 16샘플 표 하나로 어떤 pkt_samples에서도 위상이 이어진다.
fc_hz·bw_hz·gain은 범위만 검사하고 파형에는 반영하지 않는다.
"""
import argparse
import math
import select
import socket
import struct
import sys
import time

import sdrp

PERIOD = 16
TONES = [(1000, 1), (500, -2)]   # (진폭, 16샘플당 회전 수). RX1=+fs/16, RX2=-2*fs/16=-fs/8
MAX_CMD_PAYLOAD = 64             # PC -> 보드 명령의 payload 상한. 넘으면 연결을 닫는다.
MAX_PKT_SAMPLES = 262144         # 모의 보드의 메모리 상한(ICD 값 아님)


def log(*parts):
    print(time.strftime("%H:%M:%S"), *parts, file=sys.stderr, flush=True)


def check_config(cfg):
    """ICD와 SDR 기능 정의서(HW-05, HW-06) 범위 검사. 통과하면 None, 아니면 이유 문자열."""
    if not 70000000 <= cfg["fc_hz"] <= 6000000000:
        return "fc_hz는 70 MHz ~ 6 GHz"
    if not 1 <= cfg["fs_hz"] <= 61440000:
        return "fs_hz는 1 ~ 61,440,000"
    if not 1 <= cfg["bw_hz"] <= 56000000:
        return "bw_hz는 1 ~ 56,000,000"
    if cfg["ch_mask"] not in (1, 2, 3):
        return "ch_mask는 1, 2, 3"
    if cfg["gain_mode"] not in (0, 1, 2):
        return "gain_mode는 0, 1, 2"
    if not 1 <= cfg["pkt_samples"] <= MAX_PKT_SAMPLES:
        return "pkt_samples는 1 ~ {}".format(MAX_PKT_SAMPLES)
    return None


def make_pattern(ch_mask):
    """16샘플 한 주기의 CI16 바이트. 샘플 순서로 채널을 교차 배치한다(ICD I/Q 배열 규칙)."""
    values = []
    for n in range(PERIOD):
        for ch in sdrp.channels_of(ch_mask):
            amp, turns = TONES[ch]
            angle = 2 * math.pi * turns * n / PERIOD
            values += [int(round(amp * math.cos(angle))), int(round(amp * math.sin(angle)))]
    return struct.pack("<{}h".format(len(values)), *values)


class Session:
    """연결 하나. seq는 송신 방향별로 0부터 메시지마다 1씩 증가한다."""

    def __init__(self, conn, pace):
        self.conn, self.pace = conn, pace
        self.tx_seq = 0
        self.rx_seq = 0
        self.cfg = None

    def send(self, msg_type, payload=b""):
        self.conn.sendall(sdrp.pack_msg(msg_type, self.tx_seq, payload))
        self.tx_seq += 1

    def ack(self, cmd_type, status):
        self.send(sdrp.T_ACK, sdrp.pack_ack(cmd_type, status))
        log("  -> ACK cmd=0x{:02X} status={} ({})".format(
            cmd_type, status, sdrp.STATUS_NAME.get(status, "?")))

    def recv(self):
        msg_type, seq, payload = sdrp.recv_msg(self.conn, MAX_CMD_PAYLOAD)
        if seq != self.rx_seq:
            log("  ! PC seq {} (기대 {})".format(seq, self.rx_seq))
        self.rx_seq = seq + 1
        return msg_type, payload

    def serve(self):
        while True:
            msg_type, payload = self.recv()
            name = sdrp.TYPE_NAME.get(msg_type, "0x{:02X}".format(msg_type))
            log("<- {} payload_len={}".format(name, len(payload)))
            if msg_type == sdrp.T_CONFIG:
                self.on_config(payload)
            elif msg_type == sdrp.T_START:
                self.on_start(payload)
            elif msg_type == sdrp.T_STOP:
                # 스트리밍 중이 아닐 때의 STOP은 ICD에 없다. 모의 보드는 상태 오류로 답한다.
                self.ack(sdrp.T_STOP, sdrp.ST_EINVAL)
            else:
                self.ack(msg_type, sdrp.ST_ENOSYS)

    def on_config(self, payload):
        if len(payload) != sdrp.CONFIG.size:
            return self.ack(sdrp.T_CONFIG, sdrp.ST_EINVAL)
        cfg = sdrp.unpack_config(payload)
        why = check_config(cfg)
        if why:
            log("  거절:", why, cfg)
            return self.ack(sdrp.T_CONFIG, sdrp.ST_EINVAL)
        self.cfg = cfg
        log("  설정:", cfg)
        self.ack(sdrp.T_CONFIG, sdrp.ST_OK)

    def on_start(self, payload):
        if len(payload) != sdrp.START.size or self.cfg is None:
            return self.ack(sdrp.T_START, sdrp.ST_EINVAL)  # CONFIG 성공 전의 START는 상태 오류
        n_blocks = sdrp.START.unpack(payload)[0]
        self.ack(sdrp.T_START, sdrp.ST_OK)
        self.stream(n_blocks)

    def stream(self, n_blocks):
        cfg = self.cfg
        num_ch = len(sdrp.channels_of(cfg["ch_mask"]))
        n = cfg["pkt_samples"]
        pattern = make_pattern(cfg["ch_mask"])
        unit = num_ch * 4                              # 복소 샘플 1개(모든 채널)의 바이트 수
        table = pattern * ((PERIOD + n + PERIOD - 1) // PERIOD)
        first_sample, sent = 0, 0                      # START마다 0부터
        begin = time.monotonic()
        while n_blocks == 0 or sent < n_blocks:
            due = begin + sent * n / cfg["fs_hz"] if self.pace else 0.0
            wait = max(0.0, due - time.monotonic())
            readable = select.select([self.conn], [], [], wait)[0]   # 블록 사이에 STOP 확인
            if readable:
                msg_type, _payload = self.recv()
                if msg_type == sdrp.T_STOP:
                    log("<- STOP (스트리밍 중)")
                    break
                self.ack(msg_type, sdrp.ST_EINVAL)     # 스트리밍 중에는 STOP만 허용
                continue
            phase = first_sample % PERIOD
            iq = table[phase * unit:(phase + n) * unit]
            self.send(sdrp.T_DATA, sdrp.pack_data(first_sample, num_ch, n, iq))
            first_sample += n
            sent += 1
        elapsed = max(time.monotonic() - begin, 1e-9)
        log("  DATA {}개, 채널당 {}샘플, {:.3f} s, {:.3f} MB/s".format(
            sent, first_sample, elapsed, sent * (32 + n * unit) / elapsed / 1e6))
        self.ack(sdrp.T_STOP, sdrp.ST_OK)              # STOP 요청·자동 종료 모두 cmd_type=STOP


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bind", default="127.0.0.1", help="수신 대기 IPv4. LAN 실습은 이 장비의 LAN IP")
    parser.add_argument("--port", type=int, default=sdrp.DEFAULT_PORT)
    parser.add_argument("--no-pace", action="store_true", help="fs에 맞춰 기다리지 않고 최대 속도로 전송")
    args = parser.parse_args()
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind((args.bind, args.port))
    listener.listen(1)
    listener.settimeout(1.0)                           # Ctrl+C가 바로 듣도록 1초마다 깨어난다
    log("Listening {}:{} (SDRP v{}, 모의 보드)".format(args.bind, args.port, sdrp.VERSION))
    try:
        while True:
            try:
                conn, peer = listener.accept()
            except socket.timeout:
                continue
            log("연결:", peer)
            conn.settimeout(None)
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            try:
                Session(conn, not args.no_pace).serve()
            except EOFError:
                log("연결 종료:", peer)
            except (sdrp.ProtocolError, OSError) as error:
                log("연결을 닫습니다:", error)
            finally:
                conn.close()
    except KeyboardInterrupt:
        log("종료")
    finally:
        listener.close()


if __name__ == "__main__":
    main()
