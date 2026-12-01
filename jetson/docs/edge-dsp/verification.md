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

# 2026-12-01 작업 PC 추가 확인 — ICD 실습 코드

Notion 04·05장에만 있던 ICD 실습 코드 5개(`labs/sdrp/`)를 저장소에 옮긴 날 작업 PC에서 실행한 결과입니다.
모든 명령은 저장소의 `jetson/` 폴더에서 실행했습니다.

## 실행 환경

| 이름 | 내용 |
|---|---|
| Windows | Windows 11 Pro, Python 3.12.10 |
| WSL2 | Ubuntu 18.04.6 LTS, Python 3.6.9 (Jetson JetPack 4와 같은 배포판·Python), g++ 미설치 |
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

## 아직 확인하지 않은 범위 (2026-12-01 기준)

- Jetson Nano 2GB ARM64(g++ 7, Python 3.6.9)에서 IQ01·ICD 코드의 빌드·실행·메모리·온도·처리 속도
- PC↔Jetson 실제 LAN 전송, Windows 방화벽 동작, 실제 PlutoSky 보드(SDRP magic 바이트 포함)
- ICD 고장 실험 6개(05장 §7)와 5 MS/s 수신, CUDA/GPU, RF 하드웨어
