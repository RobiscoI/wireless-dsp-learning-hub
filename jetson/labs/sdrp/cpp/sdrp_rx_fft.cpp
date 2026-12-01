// C++11 / Linux POSIX sockets. SDR ICD v1.0 수신·분석기: Jetson Nano 2GB CPU에서 실행한다.
// 보드(또는 모의 보드)에 접속해 CONFIG -> START -> DATA 수신 -> 종료 ACK까지 진행하고
// 블록마다 Hann 창 FFT로 채널별 피크 주파수와 진폭을 계산한다. 외부 FFT 라이브러리 불필요.
// Wire format: eroun99/SDR docs/ICD/SDR_ICD_v1.0.xlsx. 구조체를 그대로 송수신하지 않는다.
#include <arpa/inet.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <complex>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
const uint32_t MAGIC = 0x50524453;   // Little-endian 전송 바이트 53 44 52 50 ("SDRP")
const uint8_t VERSION = 1;
const uint8_t T_CONFIG = 0x10, T_START = 0x11, T_STOP = 0x12, T_ACK = 0x20, T_DATA = 0x30;
const uint32_t MAX_PKT_SAMPLES = 262144;

struct Socket { // 범위를 벗어나면 소켓을 닫는다(RAII).
    int fd;
    explicit Socket(int value) : fd(value) {}
    ~Socket() { if (fd >= 0) ::close(fd); }
    Socket(const Socket&) = delete;
    Socket& operator=(const Socket&) = delete;
};
void require(bool ok, const std::string& why) { if (!ok) throw std::runtime_error(why); }

void read_exact(int fd, unsigned char* dst, size_t n) {
    size_t done = 0;
    while (done < n) { // TCP recv 한 번이 한 메시지라는 보장은 없다.
        ssize_t r = recv(fd, dst + done, n - done, 0);
        if (r < 0 && errno == EINTR) continue;
        require(r > 0, "receive timeout / connection closed / socket error");
        done += static_cast<size_t>(r);
    }
}
void write_all(int fd, const unsigned char* src, size_t n) {
    size_t done = 0;
    while (done < n) {
        ssize_t r = send(fd, src + done, n - done, MSG_NOSIGNAL);
        if (r < 0 && errno == EINTR) continue;
        require(r > 0, "send timeout / disconnected board");
        done += static_cast<size_t>(r);
    }
}
// Little-endian 필드를 바이트 단위로 쓰고 읽는다. CPU의 endian과 struct padding에 의존하지 않는다.
void put_le(std::vector<unsigned char>& out, uint64_t value, int bytes) {
    for (int i = 0; i < bytes; ++i) out.push_back(static_cast<unsigned char>(value >> (8 * i)));
}
uint64_t get_le(const unsigned char* p, int bytes) {
    uint64_t value = 0;
    for (int i = 0; i < bytes; ++i) value |= static_cast<uint64_t>(p[i]) << (8 * i);
    return value;
}
int16_t i16le(const unsigned char* p) { return static_cast<int16_t>(get_le(p, 2)); }

struct Message { uint8_t type; uint32_t seq; std::vector<unsigned char> payload; };

void send_msg(int fd, uint8_t type, uint32_t seq, const std::vector<unsigned char>& payload) {
    std::vector<unsigned char> out;
    put_le(out, MAGIC, 4); put_le(out, VERSION, 1); put_le(out, type, 1);
    put_le(out, 0, 2); put_le(out, seq, 4); put_le(out, payload.size(), 4);   // 공통 HEADER 16 B
    out.insert(out.end(), payload.begin(), payload.end());
    write_all(fd, out.data(), out.size());
}
Message recv_msg(int fd) {
    unsigned char h[16];
    read_exact(fd, h, sizeof(h));                      // 헤더 16 B를 받은 뒤 payload_len 바이트
    require(get_le(h, 4) == MAGIC, "bad magic");
    require(h[4] == VERSION, "bad version");
    Message m;
    m.type = h[5];
    m.seq = static_cast<uint32_t>(get_le(h + 8, 4));
    uint32_t len = static_cast<uint32_t>(get_le(h + 12, 4));
    require(len <= 16 + MAX_PKT_SAMPLES * 2 * 4, "payload_len too large");
    m.payload.resize(len);
    if (len) read_exact(fd, m.payload.data(), len);
    return m;
}
void expect_ack(const Message& m, uint8_t cmd) {
    require(m.type == T_ACK && m.payload.size() == 8, "expected ACK");
    int32_t status = static_cast<int32_t>(get_le(m.payload.data() + 4, 4));
    require(m.payload[0] == cmd && status == 0,
            "ACK cmd=" + std::to_string(m.payload[0]) + " status=" + std::to_string(status));
}

void fft(std::vector<std::complex<double> >& a) {
    const size_t n = a.size();
    // Bit reversal 후 radix-2 butterfly. 부호와 scaling은 MATLAB fft와 동일.
    for (size_t i = 1, j = 0; i < n; ++i) {
        size_t bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) std::swap(a[i], a[j]);
    }
    const double pi = std::acos(-1.0);
    for (size_t len = 2; len <= n; len <<= 1) {
        std::complex<double> step = std::polar(1.0, -2 * pi / len);
        for (size_t i = 0; i < n; i += len) {
            std::complex<double> w(1, 0);
            for (size_t j = 0; j < len / 2; ++j) {
                std::complex<double> u = a[i + j], v = a[i + j + len / 2] * w;
                a[i + j] = u + v; a[i + j + len / 2] = u - v; w *= step;
            }
        }
    }
}
struct Peak { double hz, amplitude; };
}  // namespace

int main(int argc, char** argv) {
    if (argc < 9) {
        std::fprintf(stderr, "usage: %s BOARD_IPV4 PORT FC_HZ FS_HZ BW_HZ CH_MASK PKT_SAMPLES N_BLOCKS [expect-sim]\n"
                             "  예: %s 192.168.0.20 5000 2400000000 5000000 4000000 3 2048 200 expect-sim\n",
                     argv[0], argv[0]);
        return 2;
    }
    try {
        const char* host = argv[1];
        const int port = std::atoi(argv[2]);
        const uint64_t fc = std::strtoull(argv[3], NULL, 10);
        const uint32_t fs = static_cast<uint32_t>(std::strtoul(argv[4], NULL, 10));
        const uint32_t bw = static_cast<uint32_t>(std::strtoul(argv[5], NULL, 10));
        const uint8_t ch_mask = static_cast<uint8_t>(std::atoi(argv[6]));
        const uint32_t n = static_cast<uint32_t>(std::strtoul(argv[7], NULL, 10));
        const uint32_t n_blocks = static_cast<uint32_t>(std::strtoul(argv[8], NULL, 10));
        const bool expect_sim = argc > 9 && std::string(argv[9]) == "expect-sim";
        require(ch_mask >= 1 && ch_mask <= 3, "CH_MASK는 1, 2, 3");
        require(n >= 16 && n <= MAX_PKT_SAMPLES && (n & (n - 1)) == 0, "PKT_SAMPLES는 16 이상 2의 거듭제곱");
        require(n_blocks >= 1, "N_BLOCKS는 1 이상 (자동 종료 ACK까지 받는다)");
        const uint32_t num_ch = ch_mask == 3 ? 2 : 1;

        Socket sock(::socket(AF_INET, SOCK_STREAM, 0));
        require(sock.fd >= 0, "socket failed");
        timeval tv; tv.tv_sec = 5; tv.tv_usec = 0;     // 개별 recv/send 호출의 대기 상한
        setsockopt(sock.fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
        setsockopt(sock.fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
        int one = 1;
        setsockopt(sock.fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
        sockaddr_in addr; std::memset(&addr, 0, sizeof(addr));
        addr.sin_family = AF_INET; addr.sin_port = htons(static_cast<uint16_t>(port));
        require(inet_pton(AF_INET, host, &addr.sin_addr) == 1, "invalid IPv4 address");
        require(connect(sock.fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) == 0,
                std::string("connect failed: ") + std::strerror(errno));

        uint32_t tx_seq = 0, rx_seq = 0, seq_errors = 0;
        std::vector<unsigned char> cfg;                // CONFIG Payload 24 B
        put_le(cfg, fc, 8); put_le(cfg, fs, 4); put_le(cfg, bw, 4);
        put_le(cfg, ch_mask, 1); put_le(cfg, 1, 1);    // gain_mode 1 = slow_attack
        put_le(cfg, 0, 2); put_le(cfg, n, 4);          // gain_db(manual 전용), pkt_samples
        send_msg(sock.fd, T_CONFIG, tx_seq++, cfg);
        Message m = recv_msg(sock.fd);
        seq_errors += m.seq != rx_seq; rx_seq = m.seq + 1;
        expect_ack(m, T_CONFIG);
        std::vector<unsigned char> start; put_le(start, n_blocks, 4);
        send_msg(sock.fd, T_START, tx_seq++, start);
        m = recv_msg(sock.fd);
        seq_errors += m.seq != rx_seq; rx_seq = m.seq + 1;
        expect_ack(m, T_START);

        std::vector<double> window(n);                 // 주기형 Hann. 합은 N/2 (coherent gain 0.5)
        const double pi = std::acos(-1.0);
        for (uint32_t k = 0; k < n; ++k) window[k] = 0.5 - 0.5 * std::cos(2 * pi * k / n);
        std::vector<std::complex<double> > x(n);
        std::vector<Peak> last(num_ch);
        uint64_t expected_first = 0, gaps = 0, blocks = 0, iq_bytes = 0;
        double fft_ms = 0;
        std::chrono::steady_clock::time_point begin = std::chrono::steady_clock::now();
        for (;;) {
            m = recv_msg(sock.fd);
            seq_errors += m.seq != rx_seq; rx_seq = m.seq + 1;
            if (m.type == T_ACK) { expect_ack(m, T_STOP); break; }   // 스트림 종료 통보
            require(m.type == T_DATA && m.payload.size() >= 16, "expected DATA");
            const unsigned char* p = m.payload.data();
            const uint64_t first_sample = get_le(p, 8);
            const uint32_t got_ch = static_cast<uint32_t>(get_le(p + 8, 2));
            const uint32_t fmt = static_cast<uint32_t>(get_le(p + 10, 2));
            const uint32_t got_n = static_cast<uint32_t>(get_le(p + 12, 4));
            require(got_ch == num_ch && fmt == 1 && got_n == n, "DATA num_ch/fmt/n_samples mismatch");
            require(m.payload.size() == 16 + static_cast<size_t>(n) * num_ch * 4, "DATA payload_len mismatch");
            gaps += first_sample != expected_first;    // 기대값 = 이전 first_sample + n_samples
            expected_first = first_sample + n;
            std::chrono::steady_clock::time_point t0 = std::chrono::steady_clock::now();
            for (uint32_t ch = 0; ch < num_ch; ++ch) {
                for (uint32_t k = 0; k < n; ++k) {     // 샘플 k, 채널 ch의 I 위치 = 16 + 4*(k*C + ch)
                    const unsigned char* s = p + 16 + 4 * (static_cast<size_t>(k) * num_ch + ch);
                    x[k] = std::complex<double>(i16le(s), i16le(s + 2)) * window[k];
                }
                fft(x);
                uint32_t peak = 0;
                for (uint32_t k = 1; k < n; ++k) if (std::abs(x[k]) > std::abs(x[peak])) peak = k;
                last[ch].hz = (peak < n / 2 ? double(peak) : double(peak) - n) * fs / n;
                last[ch].amplitude = std::abs(x[peak]) / (n / 2.0);
            }
            fft_ms += std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
            iq_bytes += static_cast<uint64_t>(n) * num_ch * 4;
            if (++blocks <= 3 || blocks % 100 == 0) {
                std::printf("block %llu first_sample=%llu", (unsigned long long)blocks, (unsigned long long)first_sample);
                for (uint32_t ch = 0; ch < num_ch; ++ch)
                    std::printf("  ch%u peak=%.1f Hz amp=%.2f", ch, last[ch].hz, last[ch].amplitude);
                std::printf("\n");
            }
        }
        const double elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - begin).count();
        std::printf("blocks=%llu samples_per_ch=%llu gaps=%llu seq_errors=%u elapsed=%.3f s\n",
                    (unsigned long long)blocks, (unsigned long long)expected_first,
                    (unsigned long long)gaps, seq_errors, elapsed);
        std::printf("rate=%.0f samples/s per ch, iq=%.3f MB/s, fft=%.3f ms/block\n",
                    expected_first / elapsed, iq_bytes / elapsed / 1e6, blocks ? fft_ms / blocks : 0.0);
        bool ok = blocks == n_blocks && gaps == 0 && seq_errors == 0;
        if (expect_sim) {                              // board_sim.py: RX1 +fs/16 진폭 1000, RX2 -fs/8 진폭 500
            const double hz[2] = { fs / 16.0, -(fs / 8.0) }, amp[2] = { 1000.0, 500.0 };
            for (uint32_t i = 0; i < num_ch; ++i) {
                const uint32_t ch = ch_mask == 2 ? 1 : i;
                ok = ok && std::fabs(last[i].hz - hz[ch]) < 1e-6 && std::fabs(last[i].amplitude - amp[ch]) < 0.5;
            }
        }
        std::printf("%s\n", !ok ? "FAIL" : expect_sim ? "PASS: count, continuity, sequence, peak"
                                                         : "PASS: count, continuity, sequence");
        return ok ? 0 : 1;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "error: %s\n", e.what());
        return 1;
    }
}
