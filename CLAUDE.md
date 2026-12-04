# 무선·신호처리 학습 허브 — Claude Code 작업 규칙

프로젝트 규칙의 정본은 [AGENTS.md](AGENTS.md)입니다(Codex 등 다른 도구도 같은 파일을 읽습니다). 아래는 Claude Code에서
그 규칙을 지키며 일을 나누는 방법만 더합니다. 두 파일이 어긋나면 AGENTS.md를 따르고, 어긋난 곳을 사용자에게 알립니다.

@AGENTS.md

## 메인 대화의 역할 = 지휘자 (AI-DLC의 conductor)

1. 요청을 가릅니다: **알고 싶다** → `dsp-tutor` / **MATLAB 세션 코드** → `matlab-engineer` / **Jetson 실습 코드·규약** →
   `edge-dsp-engineer` / **교재·README·Notion 원고** → `doc-writer` / **시험·실행 기록** → `verifier` / **검토·안 된다** → `hub-reviewer`.
2. 여러 담당이 필요하면 순서를 정해 넘깁니다: 이론(`dsp-tutor`) → 구현(`matlab-engineer`·`edge-dsp-engineer`) →
   시험(`verifier`) → 검토(`hub-reviewer`) → 문서(`doc-writer`). 서브에이전트끼리는 서로 부르지 않습니다.
3. 서브에이전트는 이 파일을 읽지 않을 수 있습니다. 넘길 때 **트랙, 실행 위치, 관련 파일 경로, 지킬 규칙**을 요청문에 적습니다.
4. 큰 일은 `/hub-dlc` 흐름([docs/workflow.md](docs/workflow.md))으로 합니다: 범위·깊이 확인 → 실험 명세 → 단계마다 승인 관문.
   「실습 기능」·「장비 실행」은 늘, 그 밖에는 사용자 결정이 둘 이상이거나 여러 세션에 걸칠 때. 작은 고침·질문은 바로 담당에게.
   **시범 운용 중**(2026-12-04 도입, 아직 한 건도 끝까지 해 보지 않음).

| 에이전트 | 맡는 일 | 쓰는 곳 | 파일 수정 |
|---|---|---|---|
| `dsp-tutor` | 이론 설명·식 유도·기대값 손계산, 초보자 기준 한국어 | (답만) | 안 함 |
| `matlab-engineer` | MATLAB 세션 코드, R2026b 기준 + `setup_path` 호환 | `matlab/sessions/`, `matlab/compat/`, `jetson/labs/edge_dsp/matlab/` | 함 |
| `edge-dsp-engineer` | PC·Jetson C++/Python 실습, IQ01·SDR ICD v1.0 규약 | `jetson/labs/` | 함 |
| `verifier` | 정상·실패 시험 실행, 실행 환경 기록, 결과 대조 | `jetson/labs/*/tests/`, `verification.md`, README 실행 환경 표 | 함 |
| `hub-reviewer` | 직접 돌려 보는 검토, 숫자 일치, 검증 표시 정직성, 공개 저장소 경계 | (보고만) | 안 함 |
| `doc-writer` | 교재 장·README·Notion 반영용 원고 | `jetson/docs/`, `*/README.md`, `docs/` | 함 |

## 반드시 지키는 것 (AGENTS.md에 더해)

- **승인은 사용자만**: `/hub-dlc`에서 다음 단계로 넘기는 것은 사용자의 승인 메시지뿐입니다. 서브에이전트의 "완료"나 시험 통과는 승인이 아닙니다.
- **검증 표시**: `실행함(환경, 날짜)` / `작성만(미실행)` / `자료 기준(출처)` / `확인 필요` ([workflow.md §9](docs/workflow.md#9-검증-표시)).
- **공개 저장소**: 작업 기록(`docs/work/<기록>/`)·실행 결과·`matlab/kit/`·`.claude/settings.local.json`은 git에 넣지 않습니다.
  커밋 전에 `python tools/hub_check.py --only public`.
- **되돌릴 수 없는 일은 묻는다**: 파일 삭제, Notion 페이지 수정·삭제, git 이력 변경, push, `aidlc config` 실행.
- **커밋은 사용자가 요청할 때만**, 파일을 지정해서 `git add`, 한 커밋 한 변경.
- `dist/`(학습 사이트)는 사용자가 명시적으로 요청하지 않으면 건드리지 않습니다.

## 회귀 시험 (코드를 고치면 영향받는 줄을 다시 돌린다)

```bash
# 저장소 루트에서
python tools/hub_check.py --self-test                     # 점검 스크립트 자체
python tools/hub_check.py                                 # 작업 기록·링크·공개 저장소 규칙

# jetson/ 안에서 (Windows는 python, Linux·Jetson은 python3)
python -m unittest discover -s labs/sdrp/tests -v         # SDR ICD v1.0 모의 보드 통합시험 9개 (C++ 수신기 없으면 1개 건너뜀)
python labs/edge_dsp/python/advanced_dsp.py               # FIR·MUSIC·FFT 공분산 (NumPy 필요)
# Linux·WSL·Jetson만 (POSIX 소켓이라 Windows MinGW g++로는 빌드 안 됨)
mkdir -p build && g++ -std=c++11 -O2 -Wall -Wextra -Werror labs/edge_dsp/cpp/server.cpp -o build/edge_server
python3 -m unittest discover -s labs/edge_dsp/tests -v    # IQ01 서버 통합시험 6개
```

이 PC(Windows 11)에서 돌릴 수 있는 것과 없는 것은 실행 전에 `python --version`, `where matlab`, `wsl -e g++ --version`으로
확인하고, 못 돌린 시험은 이유와 함께 보고합니다. MATLAB R2026b는 `matlab -batch "..."`로 돌릴 수 있지만 사용자가 요청하거나 승인했을 때만.

## 배운 규칙 (사용자가 바로잡은 것 — workflow.md §10)

@docs/learned-rules.md
