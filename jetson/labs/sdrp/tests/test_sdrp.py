"""SDR ICD v1.0 통합시험: 실제 board_sim.py 프로세스를 띄우고 TCP로 확인한다.

jetson/ 폴더에서 실행:  python3 -m unittest discover -s labs/sdrp/tests -v
Python 3.6+ 표준 라이브러리만 사용한다. build/sdrp_rx_fft가 있으면 C++ 수신기도 함께 시험한다.
"""
import os
import socket
import struct
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PYDIR = os.path.join(HERE, "..", "python")
sys.path.insert(0, PYDIR)
import sdrp  # noqa: E402

RX_FFT = os.path.join(HERE, "..", "..", "..", "build", "sdrp_rx_fft")
GOOD = dict(fc_hz=2400000000, fs_hz=48000, bw_hz=40000, ch_mask=3,
            gain_mode=1, gain_db=0, pkt_samples=2048)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Link:
    """시험용 PC 측. 방향별 seq를 직접 센다."""

    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.tx_seq, self.rx_seq = 0, 0

    def send(self, msg_type, payload=b""):
        self.sock.sendall(sdrp.pack_msg(msg_type, self.tx_seq, payload))
        self.tx_seq += 1

    def recv(self):
        msg_type, seq, payload = sdrp.recv_msg(self.sock, 1 << 22)
        assert seq == self.rx_seq, "board seq {} != {}".format(seq, self.rx_seq)
        self.rx_seq += 1
        return msg_type, payload

    def ack(self):
        msg_type, payload = self.recv()
        assert msg_type == sdrp.T_ACK, msg_type
        return sdrp.unpack_ack(payload)

    def config(self, **changes):
        fields = dict(GOOD, **changes)
        self.send(sdrp.T_CONFIG, sdrp.pack_config(**fields))
        return self.ack()

    def close(self):
        self.sock.close()


class SdrpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.server = subprocess.Popen(
            [sys.executable, os.path.join(PYDIR, "board_sim.py"), "--port", str(cls.port), "--no-pace"],
            stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", cls.port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        cls.server.wait()

    def setUp(self):
        self.link = Link(self.port)

    def tearDown(self):
        self.link.close()

    def test_golden_bytes(self):
        """ICD 필드 정의 표의 오프셋·크기와 바이트 단위로 일치하는가."""
        msg = sdrp.pack_msg(sdrp.T_CONFIG, 0, sdrp.pack_config(**GOOD))
        self.assertEqual(len(msg), 40)
        self.assertEqual(msg.hex(), "53445250" "01" "10" "0000" "00000000" "18000000"
                         "00180d8f00000000" "80bb0000" "409c0000" "03" "01" "0000" "00080000")
        self.assertEqual(len(sdrp.pack_msg(sdrp.T_START, 1, sdrp.START.pack(4))), 20)
        self.assertEqual(len(sdrp.pack_msg(sdrp.T_STOP, 2)), 16)
        self.assertEqual(sdrp.pack_msg(sdrp.T_ACK, 0, sdrp.pack_ack(0x10, -22)).hex(),
                         "53445250" "01" "20" "0000" "00000000" "08000000" "10" "000000" "eaffffff")

    def test_finite_blocks_two_channels(self):
        """CONFIG -> ACK -> START -> ACK -> DATA x3 -> 자동 종료 ACK(cmd_type=STOP)."""
        self.assertEqual(self.link.config(), (sdrp.T_CONFIG, 0))
        self.link.send(sdrp.T_START, sdrp.START.pack(3))
        self.assertEqual(self.link.ack(), (sdrp.T_START, 0))
        expected_first = 0
        for _ in range(3):
            msg_type, payload = self.link.recv()
            self.assertEqual(msg_type, sdrp.T_DATA)
            self.assertEqual(len(payload), 16 + 2048 * 2 * 4)      # 전체 메시지 16416 B
            first, num_ch, fmt, n, iq = sdrp.unpack_data(payload)
            self.assertEqual((first, num_ch, fmt, n), (expected_first, 2, 1, 2048))
            expected_first += n
            raw = struct.unpack("<8h", iq[:16])                    # I1[0],Q1[0],I2[0],Q2[0],I1[1],...
            self.assertEqual(raw[:4], (1000, 0, 500, 0))
            self.assertEqual(raw[4:], (924, 383, 354, -354))       # RX1 +22.5도, RX2 -45도
        self.assertEqual(self.link.ack(), (sdrp.T_STOP, 0))

    def test_single_channel_size_and_phase(self):
        """RX2만: 1채널 2048샘플 = 전체 8224 B. pkt_samples가 16의 배수가 아니어도 위상이 이어진다."""
        self.assertEqual(self.link.config(ch_mask=2), (sdrp.T_CONFIG, 0))
        self.link.send(sdrp.T_START, sdrp.START.pack(1))
        self.link.ack()
        _type, payload = self.link.recv()
        self.assertEqual(16 + len(payload), 8224)
        self.assertEqual(struct.unpack("<4h", payload[16:24]), (500, 0, 354, -354))
        self.link.ack()
        self.assertEqual(self.link.config(ch_mask=1, pkt_samples=10), (sdrp.T_CONFIG, 0))
        self.link.send(sdrp.T_START, sdrp.START.pack(2))
        self.link.ack()
        samples = []
        for _ in range(2):
            _type, payload = self.link.recv()
            samples += struct.unpack("<20h", payload[16:])
        self.link.ack()
        self.assertEqual(samples[20:22], [-707, -707])             # 샘플 10 = 225도
        self.assertEqual(samples[32:34], samples[0:2])             # 샘플 16 = 샘플 0

    def test_stop_ends_continuous_stream(self):
        """n_blocks=0은 STOP까지 계속. STOP 뒤에도 DATA가 더 올 수 있고 마지막은 ACK(STOP)."""
        self.link.config()
        self.link.send(sdrp.T_START, sdrp.START.pack(0))
        self.link.ack()
        for _ in range(5):
            self.assertEqual(self.link.recv()[0], sdrp.T_DATA)
        self.link.send(sdrp.T_STOP)
        while True:
            msg_type, payload = self.link.recv()
            if msg_type == sdrp.T_ACK:
                self.assertEqual(sdrp.unpack_ack(payload), (sdrp.T_STOP, 0))
                break
        self.assertEqual(self.link.config(), (sdrp.T_CONFIG, 0))   # 종료 ACK 뒤 재설정 가능

    def test_command_during_stream_is_einval(self):
        """스트리밍 중에는 STOP만. CONFIG에는 EINVAL로 답하고 스트림은 계속된다."""
        self.link.config()
        self.link.send(sdrp.T_START, sdrp.START.pack(0))
        self.link.ack()
        self.link.send(sdrp.T_CONFIG, sdrp.pack_config(**GOOD))
        seen = None
        for _ in range(100000):
            msg_type, payload = self.link.recv()
            if msg_type == sdrp.T_ACK:
                seen = sdrp.unpack_ack(payload)
                break
        self.assertEqual(seen, (sdrp.T_CONFIG, sdrp.ST_EINVAL))
        self.assertEqual(self.link.recv()[0], sdrp.T_DATA)
        self.link.send(sdrp.T_STOP)
        while self.link.recv()[0] != sdrp.T_ACK:
            pass

    def test_error_status(self):
        """EINVAL(-22): 상태·설정 오류, ENOSYS(-38): 미지원 명령."""
        self.link.send(sdrp.T_START, sdrp.START.pack(1))           # CONFIG 전의 START
        self.assertEqual(self.link.ack(), (sdrp.T_START, sdrp.ST_EINVAL))
        self.assertEqual(self.link.config(ch_mask=0), (sdrp.T_CONFIG, sdrp.ST_EINVAL))
        self.assertEqual(self.link.config(gain_mode=3), (sdrp.T_CONFIG, sdrp.ST_EINVAL))
        self.assertEqual(self.link.config(pkt_samples=0), (sdrp.T_CONFIG, sdrp.ST_EINVAL))
        self.assertEqual(self.link.config(fc_hz=10000000), (sdrp.T_CONFIG, sdrp.ST_EINVAL))
        self.link.send(sdrp.T_CONFIG, b"\x00" * 20)                # payload_len이 24가 아님
        self.assertEqual(self.link.ack(), (sdrp.T_CONFIG, sdrp.ST_EINVAL))
        self.link.send(0x77, b"abc")                               # 정의되지 않은 type
        self.assertEqual(self.link.ack(), (0x77, sdrp.ST_ENOSYS))
        self.link.send(sdrp.T_STOP)                                # 스트리밍 중이 아닌 STOP
        self.assertEqual(self.link.ack(), (sdrp.T_STOP, sdrp.ST_EINVAL))
        self.assertEqual(self.link.config(), (sdrp.T_CONFIG, 0))   # 오류 뒤에도 연결은 유효

    def test_fragmented_and_coalesced(self):
        """TCP 경계 != 메시지 경계: 1바이트씩 보낸 CONFIG, 한 번에 이어 보낸 CONFIG+START."""
        message = sdrp.pack_msg(sdrp.T_CONFIG, 0, sdrp.pack_config(**GOOD))
        for i in range(len(message)):
            self.link.sock.sendall(message[i:i + 1])
        self.link.tx_seq = 1
        self.assertEqual(self.link.ack(), (sdrp.T_CONFIG, 0))
        both = (sdrp.pack_msg(sdrp.T_CONFIG, 1, sdrp.pack_config(**GOOD)) +
                sdrp.pack_msg(sdrp.T_START, 2, sdrp.START.pack(1)))
        self.link.sock.sendall(both)
        self.assertEqual(self.link.ack(), (sdrp.T_CONFIG, 0))
        self.assertEqual(self.link.ack(), (sdrp.T_START, 0))
        self.assertEqual(self.link.recv()[0], sdrp.T_DATA)
        self.assertEqual(self.link.ack(), (sdrp.T_STOP, 0))

    def test_bad_magic_closes_then_recovers(self):
        """잘못된 magic·version은 연결을 닫는다. 다음 연결은 정상 처리된다."""
        self.link.close()                                          # 모의 보드는 한 번에 한 연결만 처리
        for header in (struct.pack("<IBBHII", 0x31305149, 1, 0x10, 0, 0, 0),      # "IQ01"
                       struct.pack("<IBBHII", sdrp.MAGIC, 2, 0x10, 0, 0, 0)):
            link = Link(self.port)
            link.sock.sendall(header)
            self.assertEqual(link.sock.recv(16), b"")              # EOF
            link.close()
        half = Link(self.port)                                     # 헤더 도중 종료
        half.sock.sendall(b"SDRP\x01")
        half.close()
        self.link = Link(self.port)
        self.assertEqual(self.link.config(), (sdrp.T_CONFIG, 0))

    def test_pc_client_and_cpp_receiver(self):
        """제공 클라이언트 전체 경로. C++ 수신기는 빌드되어 있을 때만 시험한다."""
        self.link.close()
        out = os.path.join(HERE, "..", "..", "..", "output", "sdrp-test")
        cmd = [sys.executable, os.path.join(PYDIR, "pc_client.py"), "--port", str(self.port),
               "--blocks", "4", "--expect-sim", "--output", out]
        result = subprocess.Popen(cmd, stdout=subprocess.PIPE, universal_newlines=True)
        text = result.communicate()[0]
        self.assertEqual(result.returncode, 0, text)
        self.assertIn("PASS: sequence, continuity, size, frequency, amplitude, power", text)
        self.assertEqual(os.path.getsize(os.path.join(out, "capture.cs16")), 4 * 2048 * 2 * 4)
        if not os.path.exists(RX_FFT):
            self.skipTest("build/sdrp_rx_fft 없음: C++ 수신기는 빌드 후 다시 시험")
        cmd = [RX_FFT, "127.0.0.1", str(self.port), "2400000000", "5000000", "4000000",
               "3", "2048", "50", "expect-sim"]
        result = subprocess.Popen(cmd, stdout=subprocess.PIPE, universal_newlines=True)
        text = result.communicate()[0]
        self.assertEqual(result.returncode, 0, text)
        self.assertIn("ch0 peak=312500.0 Hz", text)                # +fs/16
        self.assertIn("ch1 peak=-625000.0 Hz", text)               # -fs/8
        self.assertIn("PASS", text)


if __name__ == "__main__":
    unittest.main()
