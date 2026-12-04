# AI-DLC (awslabs/aidlc-workflows) — AI 코딩 도구에 단계·승인·기록을 붙이는 방법

> **확인 기준:** 2026-12-01 · 최신 안정판 **AI-DLC 2.11.5** (태그 `v2.11.5`, 2026-11-25 공개) ·
> 저장소 main `ee3b926` (2026-12-01) · 라이선스 **MIT-0**
>
> **이 저장소에는 AI-DLC를 설치하지도, 실행하지도 않았습니다.** 아래 명령·경로·숫자는
> [awslabs/aidlc-workflows](https://github.com/awslabs/aidlc-workflows)의 README와 `docs/guide/` 문서
> (Getting Started, Workflow Profiles, Scopes and Depth, Install and Lifecycle)를 위 기준일에 읽고 옮긴 것입니다.
> 새 릴리스에서는 이름·숫자가 바뀔 수 있으니 실행 전에 원문을 다시 확인합니다.
>
> **이 저장소에서 실제로 쓰는 흐름은 [workflow.md](workflow.md)(Hub-DLC)입니다** (2026-12-04). AI-DLC를 설치하는 대신
> 원칙과 장치(범위·깊이, 승인 관문, 질문 파일, 상태 파일, 추적표, 점검 스크립트, 배운 규칙)만 이 저장소 규칙에 맞게 옮겼습니다.
> 이 문서는 AI-DLC 자체의 설명과, 나중에 설치를 검토할 때의 주의로 남겨 둡니다.

## 1. 한 줄 요약

AI-DLC(AI-Driven Development Life Cycle)는 Claude Code·Codex CLI 같은 AI 코딩 도구가 작업마다
**질문 → 문서 → 리뷰 → 사람의 승인**을 거치게 만드는 AWS Labs의 오픈소스 워크플로입니다.
이 저장소가 이미 쓰는 「실험 명세 → 기준값 → 전체 코드 → 실패까지 시험 → commit」 규칙
([10장](../jetson/docs/edge-dsp/10-project-rules-sources.md))과 같은 생각을 소프트웨어 개발 전체로 넓힌 것입니다.

## 2. 왜 쓰나 — 목적과 가정

- **문제:** AI에게 곧바로 "코드 짜 줘"라고 하면, 프로젝트가 커질수록 요구사항·결정·시험 근거가 대화 속에 흩어집니다.
  README의 표현으로는 "Ad-hoc AI coding loses context as projects grow."
- **방법:** 요구사항 → 설계 → 구현 → 시험 → 운영을 하나의 기록(audit) 안에서 잇고, 단계마다 사람이 승인해야 다음 단계로 넘어갑니다.
- **가정:** AI 코딩 도구가 설치·로그인되어 있고, 사람이 승인할 때마다 만들어진 문서를 실제로 읽습니다.
- **하지 않는 것:** AI-DLC는 FFT 정규화나 IQ 부호가 맞는지 스스로 알지 못합니다. 기준값·허용차·실패 시험은
  우리가 명세에 적어야 합니다 (§7, §9-6).

## 3. 먼저 알아 둘 말

| 말 | 뜻 |
|---|---|
| harness | AI-DLC가 올라타는 AI 코딩 도구. `claude`(Claude Code), `codex`(Codex CLI), `opencode`, `cursor`, `copilot`(GitHub Copilot), `kiro`(Kiro IDE·Kiro CLI v3), `kiro-v2`(Kiro CLI V2) |
| phase · stage | 큰 단계 5개와 그 안의 세부 단계 33개 |
| scope = workflow profile | 이번 작업이 지나갈 stage 경로. 예: `bugfix`는 6개 stage만 지난다 |
| intent | 작업 하나. 기록은 `aidlc/spaces/default/intents/<id>/`에 쌓인다 |
| 승인 게이트 | stage 끝에서 **Approve** 또는 **Request Changes**를 고르는 지점 |
| audit | 모든 질문·답·승인이 일어난 순서대로 남는 기록 |
| agent | 역할을 나눈 AI. 분야 전문가 11 · 리뷰어 2 · 작업에 맞춰 경로를 짜는 composer 1, 모두 14개 |

## 4. 구조 — phase 5개, stage 33개

| phase | stage (번호는 원문 그대로) |
|---|---|
| 0 Initialization | 0.1~0.3 준비 단계 3개 — 모든 profile이 먼저 실행 |
| 1 Ideation | 1.1 Intent Capture & Framing · 1.2 Market Research · 1.3 Feasibility & Constraints · 1.4 Scope Definition · 1.5 Team Formation · 1.6 Rough Mockups · 1.7 Approval & Handoff |
| 2 Inception | 2.1 Reverse Engineering · 2.2 Practices Discovery · 2.3 Requirements Analysis · 2.4 User Stories · 2.5 Refined Mockups · 2.6 Domain Design · 2.7 Units Generation · 2.8 Contract Design · 2.9 Delivery Planning |
| 3 Construction | 3.1 Functional Design · 3.2 NFR Requirements · 3.3 NFR Design · 3.4 Infrastructure Design · 3.5 Code Generation · 3.6 Build and Test · 3.7 CI Pipeline |
| 4 Operation | 4.1 Deployment Pipeline · 4.2 Environment Provisioning · 4.3 Deployment Execution · 4.4 Observability Setup · 4.5 Incident Response · 4.6 Performance Validation · 4.7 Feedback & Optimization |

- **2.3 Requirements Analysis, 3.5 Code Generation, 3.6 Build and Test**는 11개 profile 모두에 들어 있습니다.
- 일부 stage는 조건부입니다. 예를 들어 **2.1 Reverse Engineering**은 이미 코드가 있는 프로젝트(brownfield)에서만 실행되고,
  빈 프로젝트에서는 스스로 건너뜁니다. 이 저장소는 코드가 있으므로 실행되는 쪽입니다.
- Unit 분해(2.7)가 들어 있는 profile에서는 Construction을 Unit 하나씩 차례로 진행하고, Unit마다 코드 계획을 승인받습니다.
  `express`처럼 Unit 분해를 건너뛰는 profile은 stage 순서대로 진행합니다.

## 5. stage 하나가 진행되는 모습

```text
질문 파일 → 답하는 방식 선택 → 답 확인 → 문서 작성 → 리뷰 에이전트 → 승인 게이트 (Approve / Request Changes)
```

1. stage가 질문 파일을 만들고, 답하는 방식을 묻습니다. **Guide me**(대화형으로 하나씩), **I'll edit the file**(파일에 직접 작성),
   **Chat**(자유 대화에서 결정을 추출) 중 하나를 고르면 이후 stage도 같은 방식을 씁니다.
2. 답을 모두 하면 요약을 보여 주고 **Looks correct / Request changes**로 한 번 더 확인합니다.
3. 문서를 쓰고 리뷰 에이전트가 읽어 `R-01`, `R-02`… 지적 사항을 남깁니다.
4. **승인 게이트**에서 **Approve**를 고르면 남은 지적 사항을 위험으로 받아들이고 다음 stage로, **Request Changes**를 고르면
   해당 문서로 돌아가 고칩니다. **승인 전에 그 stage 폴더의 문서를 직접 열어 봅니다.**

작업 하나(intent)의 기록 예 (원문 Getting Started의 실제 실행 화면):

```text
aidlc/spaces/default/intents/261013-inventory-rest-api/
  aidlc-state.md                 지금 어디까지 왔는지
  audit/                         모든 질문·답·승인 (일어난 순서대로)
  project-description.json       처음 요청한 문장 그대로
  ideation/intent-capture/       intent-statement.md, stakeholder-map.md, intent-capture-questions.md, reviews/review-01.md
  ideation/feasibility/          다음 stage (진행 중)
```

## 6. workflow profile 고르기

`/aidlc <profile>`로 직접 고르거나, 작업을 설명하면 AI-DLC가 profile을 제안하고 확인을 받습니다.
아래 stage 수는 Initialization 3개를 뺀 수입니다 (원문 Workflow Profiles 표).

| profile | 언제 | stage | 깊이 |
|---|---|---|---|
| `classic` | 기본값. Inception과 Construction을 거쳐 Build and Test에서 끝남 | 15 / 30 | Standard |
| `express` | 요구가 이미 분명할 때 가장 짧은 요구→코드→시험 경로 | 7 / 30 | Minimal |
| `feature` | 실제 기능을 전체 수명주기로 | 30 / 30 | Standard |
| `enterprise` | 규제·고위험·감사 대응 | 30 / 30 | Comprehensive |
| `mvp` | 첫 제품 증분. Operation 제외 | 20 / 30 | Standard |
| `poc` | 그 방법이 되는지만 확인 | 5 / 30 | Minimal |
| `bugfix` | 알려진 결함을 고치고 회귀 시험 | 6 / 30 | Minimal |
| `refactor` | 동작은 그대로, 내부 구조만 개선 | 7 / 30 | Minimal |
| `infra` | 환경·IaC·배포 기반 | 12 / 30 | Standard |
| `security-patch` | CVE 등 좁은 보안 수정 | 7 / 30 | Minimal |
| `workshop` | 진행자가 이끄는 교육 세션 | 23 / 30 | Standard |

**이 저장소에서의 권장 (판단 기준):** 이 저장소는 배포·운영하는 서비스가 아니므로 Operation(4.x)이 들어간
`feature`·`enterprise`·`workshop`은 대부분 해당하지 않습니다. 새 수치 실험의 가능성 확인은 `poc`,
알려진 오류 수정은 `bugfix`, 동작을 바꾸지 않는 정리는 `refactor`, 명세가 이미 정리된 작은 작업은 `express`가 맞습니다.
맞는 것이 없으면 `/aidlc compose "작업 설명"`으로 작업에 맞춘 경로를 제안받고, 승인한 뒤에만 시작합니다.

## 7. 이 저장소의 규칙과 맞춰 보기

| AI-DLC | 이 저장소에서 같은 역할을 하는 것 | 위치 |
|---|---|---|
| 2.1 Reverse Engineering | 기존 코드를 읽는 순서 | [04장 §5~6](../jetson/docs/edge-dsp/04-build-run-code.md) |
| 2.3 Requirements Analysis | 실험 명세 — 목적·입력·출력·단위·M×N 배열·endian·복소 부호·scale·seed·허용차 | [10장 §3](../jetson/docs/edge-dsp/10-project-rules-sources.md), [AGENTS.md](../AGENTS.md) |
| 2.8 Contract Design | 바이트 규약 — IQ01(24 B 헤더), SDR ICD v1.0(16 B 헤더) | [03장](../jetson/docs/edge-dsp/03-protocol.md), [labs/sdrp](../jetson/labs/sdrp/README.md) |
| 3.5 Code Generation | 주석 포함 전체 실행 파일과 정확한 실행 명령 | AGENTS.md |
| 3.6 Build and Test | 정상 시험 + 실패 시험(잘린 프레임, 잘못된 헤더, NaN, timeout), 실행한 환경과 못 한 환경 구분 | [05장](../jetson/docs/edge-dsp/05-validation-debug.md), [verification.md](../jetson/docs/edge-dsp/verification.md) |
| 승인 게이트 | "지침 파일이 정확도를 보장하지 않는다 — 사람도 결과를 확인한다" | 10장 §2 |
| `audit/`, `aidlc-state.md` | git commit과 Notion 각 수업·장의 「학습 기록」 | [06장](../jetson/docs/edge-dsp/06-git-github.md) |
| 4.x Operation | 해당 없음. 성능 측정 규칙은 08장에서 따로 | [08장](../jetson/docs/edge-dsp/08-streaming-performance.md) |

Requirements Analysis의 질문에는 10장 §3 실험 명세 표를 그대로 채워 답합니다. 그러면 AI-DLC의 Build and Test가
"어떤 입력에서 어떤 허용차를 통과했는가"를 확인하는 시험이 됩니다.

## 8. 설치와 첫 실행 (선택 · PC에서)

### 8-1. 설치 — Windows PowerShell (관리자 권한이 아닌 일반 창)

가장 짧은 방법 (원문 README):

```powershell
irm https://github.com/awslabs/aidlc-workflows/releases/latest/download/install.ps1 | iex
```

설치 스크립트를 내려받아 내용을 먼저 확인한 뒤 실행하는 방법 (원문 Install and Lifecycle):

```powershell
$download = Join-Path $env:TEMP "aidlc-install-$PID"
New-Item -ItemType Directory -Force $download | Out-Null
$installer = Join-Path $download install.ps1
Invoke-WebRequest `
  -Uri https://github.com/awslabs/aidlc-workflows/releases/latest/download/install.ps1 `
  -OutFile $installer
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
& $installer
Remove-Item -Recurse -Force $download
```

- `Set-ExecutionPolicy -Scope Process`는 이 PowerShell 창에만 적용되고 저장된 정책은 바꾸지 않습니다.
- 설치 위치는 `%LOCALAPPDATA%\aidlc\versions\`, 명령은 `%LOCALAPPDATA%\aidlc\bin\aidlc.exe`입니다. User PATH에 등록되므로
  **이미 열려 있던 VS Code·터미널은 완전히 닫았다가 다시 엽니다** (새 탭으로는 부족).
- Bun·Node.js는 필요 없습니다. macOS·Linux·WSL은 `curl -fsSL https://github.com/awslabs/aidlc-workflows/releases/latest/download/install.sh | sh`.
- 확인: `aidlc version`

### 8-2. 연습 폴더에서 먼저 설정

AI-DLC에는 한 프로젝트에서만 AI-DLC를 걷어 내는 명령이 없습니다 (원문: "No command removes AI-DLC from one project").
그래서 이 저장소가 아니라 **새 연습 폴더**에서 먼저 익힙니다. 이유는 §9에 있습니다.

```powershell
# PC PowerShell — 저장소 밖의 새 폴더. <사용자>는 본인 Windows 계정 폴더 이름
New-Item -ItemType Directory C:\Users\<사용자>\Desktop\Project\aidlc-practice
cd C:\Users\<사용자>\Desktop\Project\aidlc-practice
git init
aidlc config --harness claude --dry-run    # 무엇을 만들지 미리 보기. 파일을 쓰지 않는다
aidlc config --harness claude --mcp none   # 실제 설정. MCP 서버는 끈다 (§9-4)
aidlc doctor                               # fail 줄이 없으면 정상. warn은 안내
```

다른 도구를 쓸 때는 `claude` 대신 아래 값을 넣습니다. 버전은 2026-12-01 작업 PC에서 `--version`으로 확인한 값입니다.

| 도구 | `--harness` | 여는 명령 | 시작 명령 | 원문 최소 버전 | 작업 PC |
|---|---|---|---|---|---|
| Claude Code | `claude` | `claude` | `/aidlc` | 명시 없음 | 2.1.333 |
| opencode | `opencode` | `opencode` | `/aidlc` | 1.18.29 | 1.19.0 |
| Codex CLI | `codex` | `codex` | `$aidlc` | 0.145.0 | 0.162.1 |

### 8-3. 첫 요청

도구를 연습 폴더에서 연 뒤 (Claude Code는 이미 열려 있었다면 종료 후 다시 시작):

```text
/aidlc poc 실험 결과 폴더(output/run-NNN/)에 commit·OS·compiler·Python 버전을 자동으로 기록하는 스크립트
```

위 문장은 예시입니다 (05장 §4가 "현재 서버가 이 항목을 자동으로 기록하지 않는다"고 적어 둔 과제).
AI-DLC가 plan을 제안하면 stage 수와 승인 게이트 수를 확인하고 **Go ahead**를 고릅니다.
Requirements Analysis 질문에는 10장 §3의 실험 명세를 채워 답하고, 승인 게이트마다 문서를 열어 본 뒤 결정합니다.

재현을 위해 버전을 고정하려면 `aidlc config --pin 2.11.5` 후 `.aidlc-version`만 commit합니다.
갱신은 `aidlc update` → 프로젝트 폴더에서 `aidlc doctor` → `aidlc config` 순서입니다.

## 9. 이 저장소에 바로 설치하지 않는 이유 — 주의할 점

1. **기록이 공개된다.** AI-DLC는 `.claude/`·`aidlc/`·`.gitignore`·`.mcp.json`·`aidlc.settings.json`을 commit하도록 안내합니다.
   `aidlc/`의 `audit/`에는 모든 질문·답·승인이 그대로 남습니다. 이 저장소는 공개이고 개인 학습 기록·장비 주소를
   올리지 않는 규칙이 있습니다 ([README](../README.md#공개-저장소-규칙)). 이 저장소에 적용할지는 소유자가 정합니다 —
   (a) 비공개 연습 폴더에서만 사용, (b) 비공개 fork에서 사용, (c) 기록을 commit하지 않음. (c)는 AI-DLC의 설계와 달라
   `aidlc doctor`가 "uncommitted change(s) under aidlc/" 경고를 계속 냅니다.
2. **권한을 미리 허용한다.** Claude Code용 `.claude/settings.json`은 여러 도구 권한을 미리 허용합니다
   (원문 예시 화면: 45개, `Edit(/**)` 포함). 폴더를 신뢰(trust)하기 전에 목록을 읽습니다.
3. **공유 파일에 블록을 추가한다.** `.gitignore`에는 AI-DLC 표시 블록 하나가 추가되고, Codex·Cursor·opencode·Copilot·Kiro를
   고르면 `AGENTS.md`에도 AI-DLC 블록이 추가됩니다 (기존 지침은 보존). 이 저장소의 `AGENTS.md`는 프로젝트 규칙이므로
   추가된 부분을 diff로 확인한 뒤에만 commit합니다.
4. **MCP 서버는 끈다.** 기본 MCP 서버 5개 가운데 4개(`aws-mcp`, `aws-pricing`, `aws-iac`, `aws-serverless`)는 AWS 자격 증명과
   `uvx`가 필요하고, `context7`은 `CONTEXT7_API_KEY`가 필요합니다. 이 프로젝트의 기본 실습은 PC·Jetson·LAN만 쓰므로 필요 없습니다.
   켜더라도 비밀값은 commit되는 `.mcp.json`에 넣지 않습니다.
5. **Jetson에서는 쓰지 않는다.** 릴리스 파일은 Linux arm64(glibc)를 포함하지만, Nano의 JetPack 4(Ubuntu 18.04)에서 AI-DLC와
   AI 코딩 도구가 동작하는지는 확인하지 않았습니다. AI-DLC는 PC에서 쓰고 Jetson에서는 지금처럼 빌드·시험만 합니다.
6. **수치 정확성은 사람이 정한다.** 리뷰 에이전트는 문서를 검토하고, Build and Test는 사람이 승인한 명령을 실행합니다.
   기준값·허용차·실패 시험(05장)을 명세에 넣지 않으면 "시험 통과"가 DSP 결과가 맞다는 뜻이 되지 않습니다.
7. **생성물과 비용을 확인한다.** 원문 README도 "Generative AI can make mistakes. Review generated output and costs"라고 경고합니다.

## 10. 옛 자료와 섞지 않기

AI-DLC는 버전에 따라 사용법이 크게 다릅니다. 웹 글이나 블로그를 볼 때 어느 쪽 기준인지 먼저 확인합니다.

| | 초기 v0.1.0 (2026-01-22 공개) | 현재 2.x (이 문서 기준 2.11.5) |
|---|---|---|
| 설치 | `aidlc-rules/aws-aidlc-rules/`(예: `core-workflow.md`)를 `.amazonq/rules/` 또는 `.kiro/steering/`에 복사 | `aidlc` 명령 설치 → `aidlc config --harness <이름>` |
| 시작 | 채팅에 "Using AI-DLC, ..." | `/aidlc <작업 설명>` (Codex는 `$aidlc`) |
| 산출물 | `aidlc-docs/` | `aidlc/spaces/default/intents/<id>/` |

## 11. 출처와 라이선스

- 저장소: <https://github.com/awslabs/aidlc-workflows> — README, `docs/guide/01-getting-started.md`,
  `docs/guide/workflow-profiles.md`, `docs/guide/05-scopes-and-depth.md`, `docs/guide/18-install-and-lifecycle.md` (2026-12-01 main 기준)
- 릴리스: <https://github.com/awslabs/aidlc-workflows/releases> — 안정판 2.11.5. 이름에 `-preview`가 붙은 릴리스는 매일 나오는
  미리보기이므로 학습용으로 쓰지 않습니다.
- 배경: [AWS 블로그 — AI-Driven Development Life Cycle](https://aws.amazon.com/blogs/devops/ai-driven-development-life-cycle/)
- 라이선스: MIT No Attribution (SPDX `MIT-0`), Copyright Amazon.com, Inc. or its affiliates.
- 이 저장소는 AI-DLC의 코드나 규칙 파일을 가져오지 않았고 설명만 썼습니다. 나중에 `aidlc config`로 파일을 추가하면
  그 파일이 AI-DLC 산출물이라는 것과 버전(`aidlc version`)을 commit 메시지에 남깁니다.
