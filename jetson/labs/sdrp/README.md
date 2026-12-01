# SDR ICD v1.0 실습 코드 (SDRP) — 교재 03장 §6 · 04장 §8~11 · 05장 §7

팀 SDR 프로젝트의 통신 규약 **SDR ICD v1.0**을 그대로 따르는 실습 코드입니다. Jetson Nano 2GB가
실습 A에서는 모의 SDR 보드(서버)가 되어 합성 I/Q를 보내고, 실습 B에서는 수신 측(클라이언트)이 되어 받은 I/Q를 C++ FFT로 분석합니다.
기존 IQ01 실습(`../edge_dsp/`)은 그대로이며, **두 규약의 코드는 섞어 쓰지 않습니다.**

모든 명령은 저장소의 `jetson/` 폴더에서 실행합니다.

## 파일

| 파일 | 실행 위치 | 역할 |
|---|---|---|
| `python/sdrp.py` | PC · Jetson | ICD 메시지 직렬화·수신 공통 모듈 (헤더 16 B, Little-endian, 패딩 없음) |
| `python/board_sim.py` | Jetson(실습 A) · PC(실습 B) | 모의 보드. SDRP 서버, 합성 CI16 I/Q 송신 (RX1 +fs/16 진폭 1000, RX2 −fs/8 진폭 500) |
| `python/pc_client.py` | PC · Jetson | CONFIG → START → DATA 수신 → (STOP) → `capture.cs16`·`capture.json` 저장과 검사 |
| `cpp/sdrp_rx_fft.cpp` | Jetson · Linux | C++11 수신기. 블록마다 Hann 창 FFT로 채널별 피크 계산 (Linux POSIX 소켓) |
| `tests/test_sdrp.py` | Linux · Jetson · Windows | 모의 보드를 띄운 통합시험 9개 (`unittest`, 표준 라이브러리만) |

Python 파일은 Python 3.6+ 표준 라이브러리만 씁니다 (Jetson의 Ubuntu 18.04 Python 3.6.9와 같은 문법 범위).

## 두 규약 비교

| | IQ01 (`../edge_dsp/`) | SDR ICD v1.0 (이 폴더) |
|---|---|---|
| 서버 | Jetson `edge_server` | 보드 — 실습 A는 Jetson `board_sim.py`, 실습 B는 PC `board_sim.py` 또는 실제 보드 |
| 헤더 | 24 B (magic `IQ01` · seq · M · N · Fs · 바이트 수) | 공통 헤더 16 B (magic · version · type · reserved · seq · payload_len) |
| 흐름 | 요청 한 번 → 응답(길이 4 B + JSON) | CONFIG·START → ACK → DATA 연속 → STOP 또는 자동 종료 ACK |
| 샘플 | float32 I/Q | int16 I/Q (`I1, Q1, I2, Q2, …` 샘플 순서로 채널 교차) |
| 포트 | TCP 5000 | TCP 5000 — 같은 포트이므로 한쪽 서버를 끄고 실행. 첫 4바이트(magic)에서 규약이 갈림 |

## 실행

### 1. Jetson 한 대 안에서 확인 (04장 §8)

```bash
# Jetson SSH 창 A: 모의 보드. IQ01 edge_server가 5000번을 쓰고 있으면 먼저 Ctrl+C로 끈다.
cd ~/wireless-dsp-learning-hub/jetson
python3 labs/sdrp/python/board_sim.py
# 기대 출력: Listening 127.0.0.1:5000 (SDRP v1, 모의 보드)
```

```bash
# Jetson SSH 창 B: 클라이언트
cd ~/wireless-dsp-learning-hub/jetson
python3 labs/sdrp/python/pc_client.py --blocks 4 --expect-sim
# 마지막 줄: PASS: sequence, continuity, size, frequency, amplitude, power
```

기본 설정은 fc 2.4 GHz, fs 48,000, bw 40,000, 2채널, N=2048이므로 피크는 +3000 Hz와 −6000 Hz입니다.
진폭이 정확히 1000·500이 아닌 이유는 int16 반올림입니다 (예: 500×cos 45° = 353.55 → 354). 허용차는 진폭 ±0.5, 전력 ±0.2%입니다.

### 2. 실습 A — Jetson이 모의 보드, PC가 클라이언트 (04장 §9)

```bash
# Jetson SSH 창 A — 192.168.0.50은 예시. 실제 Jetson LAN IP로 바꾼다
python3 labs/sdrp/python/board_sim.py --bind 192.168.0.50
```

```bash
# PC Git Bash, 저장소의 jetson 폴더. py가 없으면 python으로 실행
py -3 labs/sdrp/python/pc_client.py --host 192.168.0.50 --blocks 4 --expect-sim
```

`--blocks 0 --duration 5`(STOP까지 계속), `--ch-mask 1`·`2`(한 채널), `--fs 5000000 --bw 4000000`(초기 목표 I/Q 40 MB/s),
`--pkt-samples 1024`·`4096`으로 한 가지씩 바꿔 봅니다. 5 MS/s로 5초면 `capture.cs16`이 약 200 MB이므로 디스크 여유를 먼저 확인합니다.

### 3. 실습 B — PC가 모의 보드, Jetson이 C++ 수신기 (04장 §10)

```bash
# Jetson: 빌드
cd ~/wireless-dsp-learning-hub/jetson
mkdir -p build
g++ -std=c++11 -O2 -Wall -Wextra labs/sdrp/cpp/sdrp_rx_fft.cpp -o build/sdrp_rx_fft
```

```bash
# PC Git Bash, 저장소의 jetson 폴더: 모의 보드 (192.168.0.20은 PC LAN IP 예시, Windows 방화벽은 「개인 네트워크」 허용)
py -3 labs/sdrp/python/board_sim.py --bind 192.168.0.20
```

```bash
# Jetson SSH — 인수: 보드IP 포트 fc fs bw ch_mask pkt_samples n_blocks [expect-sim]
./build/sdrp_rx_fft 192.168.0.20 5000 2400000000 48000 40000 3 2048 20 expect-sim
./build/sdrp_rx_fft 192.168.0.20 5000 2400000000 5000000 4000000 3 2048 2000 expect-sim
```

5 MS/s에서 블록 하나는 `N/fs = 2048/5,000,000 = 0.4096 ms`입니다. 출력의 `fft=… ms/block`(두 채널 합)이 이보다 크면
Jetson이 실시간으로 따라가지 못해 `rate`가 5,000,000보다 낮게 나옵니다. 이 값은 Jetson에서 실측해 기록합니다.

### 4. 통합시험 (05장 §7)

```bash
cd ~/wireless-dsp-learning-hub/jetson
mkdir -p build
g++ -std=c++11 -O2 -Wall -Wextra labs/sdrp/cpp/sdrp_rx_fft.cpp -o build/sdrp_rx_fft
python3 -m unittest discover -s labs/sdrp/tests -v
```

기대 출력은 `Ran 9 tests`와 `OK`입니다. 시험이 별도 포트에 모의 보드를 스스로 띄우고 끝내므로 서버를 수동으로 켜지 않습니다.
`build/sdrp_rx_fft`가 없으면 C++ 수신기 부분만 건너뛰고 `OK (skipped=1)`이 나옵니다. 시험 출력은 `output/sdrp-test/`(git 제외)에 남습니다.

### 5. MATLAB에서 캡처 읽기 (04장 §9)

```matlab
% MATLAB Command Window — 현재 폴더: 저장소의 jetson 폴더
meta = jsondecode(fileread('output/sdrp/capture.json'));
fid = fopen('output/sdrp/capture.cs16', 'r', 'ieee-le');
raw = fread(fid, inf, 'int16=>double'); fclose(fid);
C = meta.num_ch; N = meta.pkt_samples;
raw = reshape(raw, 2*C, []);                 % 행: I1, Q1, I2, Q2 / 열: 시간
x = raw(1:2:end, :) + 1j*raw(2:2:end, :);    % C x 샘플 수
X = fftshift(fft(x(:, 1:N), [], 2), 2) / N;  % 첫 블록의 양측 스펙트럼
f = (-N/2:N/2-1) * meta.fs_hz / N;
plot(f/1e3, 20*log10(abs(X).' + 1e-12)); grid on
xlabel('Frequency (kHz)'); ylabel('Amplitude (dB re 1 count)');
```

## 실제 보드로 바꾸기 전에 확인할 것 (04장 §11)

- **magic 바이트:** 이 코드는 uint32 값 `0x50524453`(전송 바이트 `53 44 52 50` = `"SDRP"`)을 씁니다. ICD v1.0 필드 정의의
  비고에는 `53 44 52 00`으로 적혀 있어 값과 바이트가 서로 다릅니다. 실제 보드에 연결하기 전에 ICD 작성자에게 확인합니다.
- **미정 동작:** 스트리밍 중이 아닐 때의 STOP 같은 상황은 ICD에 정의되어 있지 않습니다. 모의 보드는 EINVAL로 답하지만
  실제 보드는 다를 수 있습니다.
- **지원 범위:** 보드가 받는 fs·bw·gain 범위와 int16 값의 스케일을 확인합니다. 실제 신호에서는 `--expect-sim`을 빼고
  순서·연속성·크기까지만 합격 기준으로 씁니다.
- **한 번에 한 클라이언트:** 모의 보드는 연결을 하나씩 처리합니다.

## 출처

- **규약:** [eroun99/SDR](https://github.com/eroun99/SDR) 저장소의 `docs/ICD/SDR_ICD_v1.0.xlsx` (팀 SDR 프로젝트 문서).
  ICD 파일 자체는 이 저장소에 복사하지 않았습니다. 2026-12-01 확인 당시 그 저장소는 공개이며 LICENSE 파일이 없습니다.
- **코드:** 위 ICD의 바이트 규약에 맞춰 Edge DSP 교재(Notion 04장 · 05장 「전체 파일」, 2026-11-10 추가)용으로 새로 작성한
  교육 구현입니다. eroun99/SDR의 소스를 복사하지 않았고 외부 라이브러리 의존성이 없습니다. 2026-12-01에 Notion 원문을 그대로 옮겼습니다.
- 이 코드는 합성 신호용 소프트웨어 시험 도구입니다. 실제 PlutoSky 보드의 동작이나 RF 수신 정확도의 근거가 아닙니다.

## 검증 범위

[`../../docs/edge-dsp/verification.md`](../../docs/edge-dsp/verification.md)의 「ICD 실습 코드」 절에 있습니다.
요약: Windows Python 3.12.10과 WSL2 Ubuntu 18.04.6 Python 3.6.9에서 통합시험 9개 중 8개 통과·1개 건너뜀(C++ 수신기 미빌드, 2026-12-01).
C++ 빌드와 5 MS/s 수신은 교재 작성 환경(Linux x86_64, 2026-11-10)의 기록만 있고, Jetson ARM64·실제 LAN·실제 보드는 미확인입니다.
