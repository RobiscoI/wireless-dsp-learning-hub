"""SDR ICD v1.0 PC 클라이언트: CONFIG -> START -> DATA 수신 -> (STOP) -> 저장·검사.

Python 3.6+ 표준 라이브러리만 사용한다. Windows PC와 Linux/Jetson에서 같은 파일을 실행한다.
결과: <output>/capture.cs16 (받은 순서 그대로의 int16 I/Q), <output>/capture.json (재분석용 설정)
"""
import argparse
import cmath
import json
import math
import os
import socket
import struct
import time

import sdrp

MAX_DATA_PAYLOAD = 16 + 262144 * 2 * 4   # 수신을 허용할 DATA payload 상한


def fft(values):
    """radix-2 FFT. 부호와 scaling은 MATLAB fft와 같다. len(values)는 2의 거듭제곱."""
    a = list(values)
    n = len(a)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    size = 2
    while size <= n:
        step = cmath.exp(-2j * math.pi / size)
        for start in range(0, n, size):
            w = 1.0
            for k in range(start, start + size // 2):
                u, v = a[k], a[k + size // 2] * w
                a[k], a[k + size // 2] = u + v, u - v
                w *= step
        size *= 2
    return a


def analyze(iq_bytes, num_ch, n, fs_hz):
    """첫 블록의 채널별 피크 주파수(Hz), 피크 진폭(ADC count), 평균 전력(count^2)."""
    raw = struct.unpack("<{}h".format(n * num_ch * 2), iq_bytes[:n * num_ch * 4])
    rows = []
    for ch in range(num_ch):
        x = [complex(raw[2 * (k * num_ch + ch)], raw[2 * (k * num_ch + ch) + 1]) for k in range(n)]
        spectrum = fft(x)
        peak = max(range(n), key=lambda k: abs(spectrum[k]))
        rows.append({
            "peak_hz": (peak if peak < n // 2 else peak - n) * fs_hz / n,
            "peak_amplitude": abs(spectrum[peak]) / n,
            "mean_power": sum(abs(v) ** 2 for v in x) / n,
        })
    return rows


def expect_ack(sock, cmd_type, state):
    """다음 메시지가 cmd_type에 대한 ACK(status=0)인지 확인한다."""
    msg_type, seq, payload = sdrp.recv_msg(sock, MAX_DATA_PAYLOAD)
    check_seq(seq, state)
    if msg_type != sdrp.T_ACK:
        raise RuntimeError("ACK를 기다렸는데 type=0x{:02X}".format(msg_type))
    acked, status = sdrp.unpack_ack(payload)
    if acked != cmd_type or status != sdrp.ST_OK:
        raise RuntimeError("ACK cmd=0x{:02X} status={} ({})".format(
            acked, status, sdrp.STATUS_NAME.get(status, "?")))


def check_seq(seq, state):
    if seq != state["rx_seq"]:
        state["seq_errors"] += 1
    state["rx_seq"] = seq + 1


def capture(args):
    num_ch = len(sdrp.channels_of(args.ch_mask))
    state = {"rx_seq": 0, "seq_errors": 0}
    os.makedirs(args.output, exist_ok=True)
    cs16_path = os.path.join(args.output, "capture.cs16")
    blocks, samples, gaps, first_block = 0, 0, 0, b""
    with socket.create_connection((args.host, args.port), timeout=10) as sock, \
            open(cs16_path, "wb") as cs16:
        tx_seq = 0
        config = sdrp.pack_config(args.fc, args.fs, args.bw, args.ch_mask,
                                  args.gain_mode, args.gain_db, args.pkt_samples)
        sock.sendall(sdrp.pack_msg(sdrp.T_CONFIG, tx_seq, config)); tx_seq += 1
        expect_ack(sock, sdrp.T_CONFIG, state)
        sock.sendall(sdrp.pack_msg(sdrp.T_START, tx_seq, sdrp.START.pack(args.blocks))); tx_seq += 1
        expect_ack(sock, sdrp.T_START, state)
        begin = time.perf_counter()
        stop_sent = False
        while True:
            if args.blocks == 0 and not stop_sent and time.perf_counter() - begin >= args.duration:
                sock.sendall(sdrp.pack_msg(sdrp.T_STOP, tx_seq)); tx_seq += 1
                stop_sent = True                       # STOP 뒤에도 이미 보낸 DATA가 더 올 수 있다
            msg_type, seq, payload = sdrp.recv_msg(sock, MAX_DATA_PAYLOAD)
            check_seq(seq, state)
            if msg_type == sdrp.T_ACK:
                acked, status = sdrp.unpack_ack(payload)
                if acked == sdrp.T_STOP and status == sdrp.ST_OK:
                    break                              # 스트림 종료 통보
                raise RuntimeError("예상하지 않은 ACK cmd=0x{:02X} status={}".format(acked, status))
            if msg_type != sdrp.T_DATA:
                raise RuntimeError("예상하지 않은 type=0x{:02X}".format(msg_type))
            first_sample, got_ch, fmt, n_samples, iq = sdrp.unpack_data(payload)
            if (got_ch, fmt) != (num_ch, sdrp.FMT_CI16):
                raise RuntimeError("num_ch={} fmt={}".format(got_ch, fmt))
            if first_sample != samples:                # 기대값 = 이전 first_sample + n_samples
                gaps += 1
            samples = first_sample + n_samples
            blocks += 1
            first_block = first_block or iq
            cs16.write(iq)
        elapsed = time.perf_counter() - begin
    meta = {
        "icd": "SDR ICD v1.0", "format": "ci16_le", "order": "sample-major, RX1 then RX2",
        "fc_hz": args.fc, "fs_hz": args.fs, "bw_hz": args.bw, "ch_mask": args.ch_mask,
        "gain_mode": args.gain_mode, "gain_db": args.gain_db, "pkt_samples": args.pkt_samples,
        "num_ch": num_ch, "blocks": blocks, "samples_per_ch": samples,
        "first_sample_gaps": gaps, "seq_errors": state["seq_errors"],
        "elapsed_s": elapsed, "host": args.host, "port": args.port,
    }
    n = args.pkt_samples
    if first_block and n >= 16 and n & (n - 1) == 0 and n <= 65536:
        meta["first_block"] = analyze(first_block, num_ch, n, args.fs)
    with open(os.path.join(args.output, "capture.json"), "w") as f:
        json.dump(meta, f, indent=2)
    return meta, cs16_path


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1", help="보드(또는 모의 보드)의 IPv4")
    parser.add_argument("--port", type=int, default=sdrp.DEFAULT_PORT)
    parser.add_argument("--fc", type=int, default=2400000000, help="RF 중심 주파수 Hz")
    parser.add_argument("--fs", type=int, default=48000, help="채널당 복소 샘플레이트")
    parser.add_argument("--bw", type=int, default=40000, help="RF 대역폭 Hz")
    parser.add_argument("--ch-mask", type=int, default=3, help="1=RX1, 2=RX2, 3=RX1+RX2")
    parser.add_argument("--gain-mode", type=int, default=1, help="0=manual, 1=slow_attack, 2=fast_attack")
    parser.add_argument("--gain-db", type=int, default=0, help="manual 모드 이득 dB")
    parser.add_argument("--pkt-samples", type=int, default=2048, help="DATA 하나의 채널당 복소 샘플 수")
    parser.add_argument("--blocks", type=int, default=4, help="DATA 개수. 0이면 --duration 뒤 STOP 전송")
    parser.add_argument("--duration", type=float, default=2.0, help="--blocks 0일 때 STOP까지의 초")
    parser.add_argument("--output", default="output/sdrp")
    parser.add_argument("--expect-sim", action="store_true",
                        help="board_sim.py의 톤(RX1 +fs/16 진폭 1000, RX2 -fs/8 진폭 500)과 비교")
    args = parser.parse_args()
    meta, cs16_path = capture(args)
    size = os.path.getsize(cs16_path)
    print(json.dumps(meta, indent=2))
    rate = meta["samples_per_ch"] / meta["elapsed_s"] if meta["elapsed_s"] > 0 else 0.0
    print("{}: {} bytes, 채널당 {:.0f} samples/s, I/Q {:.3f} MB/s".format(
        cs16_path, size, rate, size / max(meta["elapsed_s"], 1e-9) / 1e6))
    assert size == meta["samples_per_ch"] * meta["num_ch"] * 4, "파일 크기 != 샘플 수 x 채널 x 4"
    assert meta["first_sample_gaps"] == 0, "first_sample 불연속"
    assert meta["seq_errors"] == 0, "seq 불연속"
    if args.blocks:
        assert meta["blocks"] == args.blocks, "DATA 개수 != n_blocks"
    if args.expect_sim:
        expected = [(args.fs / 16, 1000.0), (-args.fs / 8, 500.0)]
        rows = meta.get("first_block")
        assert rows, "--expect-sim에는 16 이상 65536 이하의 2의 거듭제곱 pkt_samples가 필요합니다"
        for row, ch in zip(rows, sdrp.channels_of(args.ch_mask)):
            freq, amp = expected[ch]
            assert abs(row["peak_hz"] - freq) < 1e-6, row
            assert abs(row["peak_amplitude"] - amp) < 0.5, row
            assert abs(row["mean_power"] - amp ** 2) < 0.002 * amp ** 2, row
        print("PASS: sequence, continuity, size, frequency, amplitude, power")
    else:
        print("PASS: sequence, continuity, size")


if __name__ == "__main__":
    main()
