# 새 Edge DSP 코드 검증 기록

작성·실행일: 2026-10-04. 아래는 작성 환경에서 실제 실행한 결과입니다.

## 실행 환경

- Linux x86_64, kernel 6.18.44, glibc 2.39
- g++ 13.3.0, C++11, -O2 -Wall -Wextra -Werror
- Python 3.12.14, NumPy 2.3.5
- 네트워크: 동일 호스트의 TCP loopback

## 결과

| 시험 | 결과 |
|---|---|
| C++ 컴파일, 경고를 오류 처리 | 통과 |
| signed tone / persistent connection | 통과 |
| fragmented TCP / independent DFT | 통과 |
| coalesced two frames | 통과 |
| invalid headers / lengths / NaN | 통과 |
| truncated header / payload | 통과 |
| receive timeout | 통과 |
| unittest 합계 | 6 tests, OK |
| FIR streaming vs whole convolution 최대오차 | 3.3306690738754696e-16 |
| MUSIC 정답 / 추정 | [-20°,30°] / [-20°,30°] |
| unitary FFT 전후 covariance 상대오차 | 2.8452219289213545e-16 |

## 직접 실행한 명령

2026-10-04 실행 당시에는 저장소 루트 기준이었습니다. 2026-10-30 저장소 반영 이후에는 같은 명령을 `jetson/` 폴더에서 실행합니다.

```bash
mkdir -p build
g++ -std=c++11 -O2 -Wall -Wextra -Werror labs/edge_dsp/cpp/server.cpp -o build/edge_server
python3 -m unittest discover -s labs/edge_dsp/tests -v
python3 labs/edge_dsp/python/advanced_dsp.py
```

## 아직 확인하지 않은 범위

- Jetson Nano 2GB ARM64에서의 빌드·실행·메모리·온도·처리속도
- Windows Python 실행 및 PC↔Jetson 실제 LAN
- MATLAB run_edge_client와 qpsk_ofdm_reference 실행
- CUDA/GPU, 지속적인 실시간 입력, RF 하드웨어

이 결과는 Jetson 성능 측정이나 RF 수신 정확도의 근거가 아닙니다. 제시한 허용차는 합성 입력을 사용하는 소프트웨어 회귀 기준입니다. 사용자 장비에서 같은 시험을 수행하고 환경과 결과를 추가하세요.

---

# 2026-12-01 작업 PC 추가 확인 — ICD 실습 코드와 MATLAB R2026b

Notion 04·05장에만 있던 ICD 실습 코드 5개(`labs/sdrp/`)와 `analyze_edge_results.m`을 저장소에 옮긴 날 작업 PC에서 실행한 결과입니다.
모든 명령은 저장소의 `jetson/` 폴더에서 실행했습니다.

## 실행 환경

| 이름 | 내용 |
|---|---|
| Windows | Windows 11 Pro, Python 3.12.10 |
| WSL2 | Ubuntu 18.04.6 LTS, Python 3.6.9 (Jetson JetPack 4와 같은 배포판·Python), g++ 미설치 |
| MATLAB | R2026b Update 1 (`26.2.0.3433840`), Windows, `matlab -batch`로 실행 |
| 네트워크 | 같은 PC 안의 TCP loopback (127.0.0.1) |

## ICD 실습 코드 (`labs/sdrp/`)

```bash
python -m unittest discover -s labs/sdrp/tests -v      # Windows
python3 -m unittest discover -s labs/sdrp/tests -v     # WSL2 Ubuntu 18.04
```

| 시험 | Windows Python 3.12.10 | WSL2 Python 3.6.9 |
|---|---|---|
| golden bytes (CONFIG 40 B, ACK EINVAL 바이트 비교) | 통과 | 통과 |
| 유한 블록 2채널 · 1채널 크기와 위상 연속 | 통과 | 통과 |
| STOP으로 연속 스트림 종료 · 스트리밍 중 CONFIG → EINVAL | 통과 | 통과 |
| 오류 상태(EINVAL·ENOSYS) · 1바이트 분할/두 메시지 결합 | 통과 | 통과 |
| 잘못된 magic·version 뒤 다음 연결 정상 | 통과 | 통과 |
| `pc_client.py --expect-sim` 전체 경로 → C++ 수신기 | 클라이언트 통과, C++ 부분 건너뜀 | 클라이언트 통과, C++ 부분 건너뜀 |
| 합계 | `Ran 9 tests` · `OK (skipped=1)` | `Ran 9 tests` · `OK (skipped=1)` |

건너뛴 부분은 `build/sdrp_rx_fft`가 없어서입니다. `sdrp_rx_fft.cpp`와 IQ01 `server.cpp`는 Linux POSIX 소켓을 쓰므로 Windows에서
빌드하지 않았고, WSL2에는 g++가 없습니다. C++ 빌드(`-Werror`)·9개 전체 통과·5 MS/s loopback 기록은 Notion 05장 §7의
교재 작성 환경(Linux x86_64, g++ 13.3.0, Python 3.13.18, 2026-11-10) 기록이며 이 PC에서 재실행하지 않았습니다.

## MATLAB R2026b

| 대상 | 입력 | 결과 |
|---|---|---|
| `qpsk_ofdm_reference.m` | 네트워크 없음, seed 42, Eb/N0 0:2:8 dB | 통과. OFDM EVM 2.3720e-16 (기준 1e-12). BER [0.0792 0.0379 0.0127 0.0024 1.30e-4], 이론 [0.0786 0.0375 0.0125 0.0024 1.91e-4] |
| `run_edge_client.m` | IQ01 시험용 대역 서버 (아래) | `PASS: PSD / frequency / amplitude / power`. R2026b `tcpclient`의 `ByteOrder`·`write`·`read`로 요청 32,792 B 송신·응답 수신 확인 |
| `analyze_edge_results.m` | 대역 서버에 `client.py` 12회 실행한 `run-001`~`run-012` | 그림 3장·`summary.csv` 생성. PSD 최대 오차 채널0 3.539e-16 · 채널1 5.204e-17 (기준 1e-8), 피크 3000 / −6000 Hz, 평균 전력 1.000000 / 0.250000. 한글 축·범례 표시 정상 |
| ICD `.cs16` 읽기 코드 ([labs/sdrp/README.md](../../labs/sdrp/README.md) §5) | `test_sdrp.py`가 남긴 `output/sdrp-test` (4블록, 2채널) | `x` 2×8192. 채널0 피크 3000.0 Hz 진폭 1000.0785, 채널1 −6000.0 Hz 진폭 500.3158 — `pc_client.py`의 `first_block` 값과 같음 |

**IQ01 시험용 대역 서버:** `edge_server`를 이 PC에서 빌드할 수 없어, `server.cpp`와 같은 JSON 필드(`seq`, `channels`, `n`, `fs_hz`,
`results[].peak_hz·peak_amplitude·mean_power·psd_integral·psd`, `processing_ms`)와 같은 PSD 정의(`|X[k]|²/(fs·N)`, 양측, 직사각 창)로
응답하는 Python 서버를 작업 폴더 밖(임시 폴더)에 만들어 썼습니다. 저장소에는 넣지 않았습니다. 따라서 위 MATLAB 결과는
**MATLAB 함수와 R2026b `tcpclient`의 동작 확인**이며, `edge_server`의 C++ 계산이나 Jetson 결과를 확인한 것이 아닙니다.
이 실행의 처리·왕복 시간(`analyze_edge_results`의 처리 median 8.6 ms, `run_edge_client`의 RTT 2291 ms)은 순수 Python 대역 서버와
MATLAB 첫 연결 비용이 섞인 값이라 성능 근거로 쓰지 않습니다.

## 아직 확인하지 않은 범위 (2026-12-01 기준)

- Jetson Nano 2GB ARM64(g++ 7, Python 3.6.9)에서 IQ01·ICD 코드의 빌드·실행·메모리·온도·처리 속도
- PC↔Jetson 실제 LAN 전송, Windows 방화벽 동작, 실제 PlutoSky 보드(SDRP magic 바이트 포함)
- 실제 `edge_server` 결과를 상대로 한 `run_edge_client.m`·`analyze_edge_results.m` 실행
- ICD 고장 실험 6개(05장 §7)와 5 MS/s 수신, CUDA/GPU, RF 하드웨어
