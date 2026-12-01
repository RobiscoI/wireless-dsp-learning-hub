# PC·Jetson Edge DSP 트랙 — 교재 00~10장

PC가 만든 복소 IQ를 LAN(TCP)으로 Jetson Nano 2GB에 보내고, Jetson CPU의 C++ FFT·PSD 결과를 PC에서 정답과 비교합니다.
이후 상태 FIR·MUSIC·스트리밍·CPU/GPU 설계로 확장합니다. 교재 본문은 Notion의
[Jetson 실습 — Edge DSP 교재와 GPU 트랙](https://app.notion.com/p/41e2eac098bd816db8afe1782d53b0fa)이 기준이고,
`docs/edge-dsp/`는 같은 원고의 저장소 사본입니다. MATLAB이 정답을 만들고 Jetson 결과를 판정하는 통합 실습은
[2. 실습 랩 — MATLAB·Jetson](https://app.notion.com/p/3e12eac098bd81569f76efed94daf130)에 있습니다.

**모든 명령은 이 `jetson/` 폴더에서 실행합니다** (`cd wireless-dsp-learning-hub/jetson`).
교재에 나오는 `labs/edge_dsp/...`, `build/`, `output/` 경로는 모두 이 폴더 기준입니다.

## 교재

- 1단계 흐름·환경: [00 시작 안내](docs/edge-dsp/00-start-here.md) · [01 PC·Jetson·LAN 설치](docs/edge-dsp/01-system-setup.md) · [02 IQ·FFT·PSD](docs/edge-dsp/02-iq-fft-psd.md)
- 2단계 구현·검증: [03 IQ 프로토콜](docs/edge-dsp/03-protocol.md) · [04 빌드·실행](docs/edge-dsp/04-build-run-code.md) · [05 검증·디버깅](docs/edge-dsp/05-validation-debug.md) · [06 Git·GitHub](docs/edge-dsp/06-git-github.md)
- 3단계 심화: [07 FIR·공분산·MUSIC](docs/edge-dsp/07-advanced-dsp.md) · [08 스트리밍·성능](docs/edge-dsp/08-streaming-performance.md) · [09 24주 과정 연결](docs/edge-dsp/09-wireless-roadmap.md) · [10 프로젝트 지침](docs/edge-dsp/10-project-rules-sources.md)
- ICD 실습(팀 SDR ICD v1.0): [labs/sdrp/README.md](labs/sdrp/README.md) — 코드 5개와 실행 순서
- [실행 검증 기록](docs/edge-dsp/verification.md) · [Notion 학습 허브](https://app.notion.com/p/3e12eac098bd81569f76efed94daf130)

`docs/edge-dsp/` 사본은 2026-10-30 반영본입니다. 그 뒤 Notion에 추가된 절 — 00장 ICD 실습 경로, 01장 §6, 03장 §6(ICD 바이트 규약),
04장 §8~11(ICD 실습 A·B), 05장 §6(MATLAB 결과 분석)·§7(ICD 검증) — 은 본문을 옮기지 않았습니다. 코드는 아래 표의 파일로 반영했고
실행 명령은 [labs/sdrp/README.md](labs/sdrp/README.md)와 아래 「MATLAB으로 결과 분석」에 있습니다. 본문은 Notion에서 읽습니다.

## 폴더

| 경로 | 내용 | 실행 위치 |
|---|---|---|
| `labs/edge_dsp/cpp/server.cpp` | IQ01 TCP 서버, CPU FFT·PSD (C++11, Linux POSIX 소켓) | Jetson · Linux |
| `labs/edge_dsp/python/client.py` | IQ 생성·전송·결과 검증 (Python 3.6+ 표준 라이브러리) | PC · Jetson |
| `labs/edge_dsp/python/advanced_dsp.py` | 상태 FIR · MUSIC · FFT 공분산 (NumPy) | PC · Jetson |
| `labs/edge_dsp/python/make_figures.py` | 교재 그림 재생성 (NumPy, Matplotlib 2.2+) | PC |
| `labs/edge_dsp/matlab/run_edge_client.m` | MATLAB 클라이언트 (`tcpclient`, R2020b+) | PC |
| `labs/edge_dsp/matlab/analyze_edge_results.m` | 여러 번 실행한 `result.json`·`psd.csv`를 정답과 비교, 그림 3장·`summary.csv` (기본 함수만, 05장 §6) | PC |
| `labs/edge_dsp/matlab/qpsk_ofdm_reference.m` | QPSK·AWGN·OFDM 기준 예제 (네트워크 불필요) | PC |
| `labs/edge_dsp/tests/test_transport.py` | 서버 통합시험 6개 (`unittest`) | Linux · Jetson |
| `labs/sdrp/python/` | SDR ICD v1.0 공통 모듈 `sdrp.py` · 모의 보드 `board_sim.py` · 클라이언트 `pc_client.py` | PC · Jetson |
| `labs/sdrp/cpp/sdrp_rx_fft.cpp` | ICD 수신기, 블록마다 Hann 창 FFT 피크 (C++11, Linux POSIX 소켓) | Jetson · Linux |
| `labs/sdrp/tests/test_sdrp.py` | 모의 보드 통합시험 9개 (`unittest`) | Linux · Jetson · Windows |
| `build/`, `output/` | 빌드 산출물 · 실행 결과 (git 제외) | |

## 빠른 실행 — Jetson 내부 통신

```bash
cd ~/wireless-dsp-learning-hub/jetson
mkdir -p build
g++ -std=c++11 -O2 -Wall -Wextra labs/edge_dsp/cpp/server.cpp -o build/edge_server
./build/edge_server 127.0.0.1 5000
```

다른 터미널에서:

```bash
cd ~/wireless-dsp-learning-hub/jetson
python3 labs/edge_dsp/python/client.py --host 127.0.0.1
```

마지막 줄이 `PASS: frequency, amplitude, power, Parseval`이면 통과입니다. PC↔Jetson은 서버 bind 주소와 `--host`를
Jetson의 LAN IPv4로 바꿉니다 (04장). Windows에서는 Python 클라이언트를 실행하고 C++ 서버는 Linux·Jetson에서 빌드합니다.

## MATLAB으로 결과 분석 (05장 §6 · Notion 통합 실습 ①)

Jetson이 남긴 결과 파일만 PC로 옮기면 되므로 Jetson과 MATLAB이 동시에 연결되어 있지 않아도 됩니다.

```bash
# Jetson SSH 창 — 다른 창에서 ./build/edge_server 192.168.0.50 5000 을 먼저 실행해 둔다 (IP는 실제 값으로)
cd ~/wireless-dsp-learning-hub/jetson
for i in $(seq -f "%03g" 1 12); do
  python3 labs/edge_dsp/python/client.py --host 192.168.0.50 --output output/run-$i > /dev/null
done
```

```powershell
# PC PowerShell — PC에 받은 저장소의 jetson 폴더에서. 사용자명과 IP는 실제 Jetson 값으로
scp -r 사용자명@192.168.0.50:/home/사용자명/wireless-dsp-learning-hub/jetson/output .
```

```matlab
% MATLAB R2026b Command Window — 현재 폴더를 저장소의 jetson 폴더로
addpath('labs/edge_dsp/matlab');
s = analyze_edge_results('output')   % output/analysis/ 에 psd_compare.png · psd_error.png · timing.png · summary.csv
```

| 지표 | 합격 기준 |
|---|---|
| PSD 최대 오차 (`psd_error.png`) | 1e-8 미만. 정상이면 float 연산 순서 차이 수준(1e-14 이하) |
| 피크 주파수 | 채널 0 +3000 Hz · 채널 1 −6000 Hz |
| 평균 전력 | 1 · 0.25 (오차 1e-5 미만) |
| 처리·왕복 시간 (`timing.png`) | 합격 기준 없음. 표본 수·median·p95를 기록해 다음 실험과 비교 (첫 실행은 warm-up) |

실선(MATLAB 정답)과 점선(Jetson 결과)이 겹치지 않는 곳이 문제입니다. 피크 부호가 뒤집히면 Q 부호·IQ 교환,
전력이 2배면 단측 PSD 규칙, 진폭이 N배면 FFT 정규화를 먼저 봅니다 (05장 §3).

## 실행 환경과 확인 범위

| 환경 | 상태 |
|---|---|
| Jetson Nano 2GB, JetPack 4.6.x (Ubuntu 18.04) | 2026-10-30 부팅 복구·첫 설정 완료. 이 코드(IQ01·ICD)의 빌드·실행은 아직 |
| Ubuntu 18.04 Python 3.6.9 (WSL2 — JetPack 4와 같은 배포판) | 2026-10-30 Python 파일 4개 구문 검사 통과, `client.make_frame` 실행 확인. 2026-12-01 ICD 통합시험 9개 중 8개 통과·1개 건너뜀(C++ 수신기). g++ 미설치라 C++ 빌드·IQ01 통합시험은 미실행 |
| Windows 11, Python 3.12.10 (작업 PC) | 2026-12-01 ICD 통합시험 9개 중 8개 통과·1개 건너뜀(C++ 수신기). C++ 서버·수신기는 Linux 전용이라 미빌드 |
| Linux x86_64, g++ 13.3, Python 3.12 | 2026-10-04 IQ01 통합시험 6개 · FIR/MUSIC 통과 ([verification.md](docs/edge-dsp/verification.md)) |
| Linux x86_64, g++ 13.3, Python 3.13 (교재 작성 환경) | 2026-11-10 ICD C++ 빌드(`-Werror`)·통합시험 9개 통과, 5 MS/s loopback — Notion 05장 §7의 기록이며 이 PC에서 재실행하지 않음 |
| MATLAB R2026b Update 1 (작업 PC, 기준 릴리스) | 2026-12-01 `qpsk_ofdm_reference.m` 통과. `run_edge_client.m`·`analyze_edge_results.m`·ICD `.cs16` 읽기 코드 실행 통과 — 단 IQ01 상대는 `edge_server`가 아닌 시험용 Python 대역 서버였고 Jetson은 연결하지 않음 ([verification.md](docs/edge-dsp/verification.md)) |
| MATLAB R2018a (작업 PC) | `qpsk_ofdm_reference.m` 통과. `run_edge_client.m`은 R2018a `tcpclient`에 `ByteOrder` 속성이 없어 그대로는 동작하지 않음 → R2026b 또는 Python 클라이언트 사용 |

Jetson 준비 메모 (Ubuntu 18.04 apt 후보 버전, 2026-10-30 확인):

- `g++` 7.4 · `cmake` 3.10.2 — 서버는 C++11만 쓰므로 g++ 7로 충분합니다.
- `python3-numpy` 1.13.3 — `advanced_dsp.py`에 필요. 코드가 오래된 NumPy용 `np.random.RandomState`를 씁니다.
- `python3-matplotlib` 2.1.1 — `make_figures.py`의 `constrained_layout`(2.2+)이 없어 그림 재생성은 PC에서 합니다.

## Jetson Flow Lab과 코드를 섞지 않기

웹 실습실은 JFL1 20바이트 헤더 · TCP 9000 · 8192 Hz, 이 교재는 IQ01 24바이트 헤더 · TCP 5000 · 첫 실습 48000 Hz입니다.
사이트 계산기 설정이 이 폴더의 프로그램 인수를 바꾸지 않습니다. ICD 실습(`labs/sdrp/`)도 같은 TCP 5000을 쓰지만 헤더가 16바이트이고
int16 I/Q를 보내는 다른 규약이므로, 한쪽 서버를 끈 뒤 실행하고 클라이언트를 바꿔 쓰지 않습니다.
