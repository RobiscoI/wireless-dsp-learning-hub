#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hub_check.py - Hub-DLC 작업 기록 형식, Markdown 링크, 공개 저장소 규칙 점검.

목적
    docs/workflow.md 의 흐름(Hub-DLC)이 정한 형식을 사람 판단 없이 확인한다 (AI-DLC 의 sensor 역할).
    오류(ERROR)는 다른 사람이나 도구가 잘못 읽을 수 있는 깨짐이고, 경고(WARN)는 알리기만 한다.

실행 위치
    어디서든. 저장소 루트는 이 파일의 부모 폴더의 부모로 정한다 (--root 로 바꿀 수 있음).
    Python 3.6 이상, 표준 라이브러리만 (Jetson JetPack 4 의 Python 3.6.9 에서도 돌아가게).

사용
    python tools/hub_check.py                  # 전부
    python tools/hub_check.py --only work,links
    python tools/hub_check.py --strict         # 경고도 종료 코드 1
    python tools/hub_check.py --self-test      # 틀린 예를 만들어 점검이 잡는지 확인

점검 코드
    R-ENC       ERROR  UTF-8(BOM 허용)로 읽을 수 없는 .md 파일
    W-STATE     ERROR  기록 폴더에 state.md 가 없음, 필수 줄(요청·범위·상태·지금 단계) 없음, 상태 어휘가 진행/보류/끝남이 아님
    W-MARK      ERROR  단계 표기가 [ ] [~] [?] [x] [-] [!] 가 아님
    W-REASON    WARN   [-] 건너뜀 / [!] 막힘 에 이유가 없음
    W-APPROVAL  ERROR  [x] 단계인데 승인 기록에 그 단계의 사용자 말이 없음
    W-ANSWER    ERROR  승인된 단계의 질문 파일에 빈 [답]: 이 남음
    W-OTHER     WARN   선택지가 있는 질문에 'X.' (기타) 선택지가 없음
    W-STRAY     WARN   틀 파일 questions.md 가 기록 폴더 뿌리에 남음 (questions/ 로 옮겨야 함)
    W-SPEC      ERROR  1.3 이 승인됐는데 spec.md 표에 빈 칸이 있음 (WARN: spec.md 자체가 없음)
    T-TRACE     ERROR  trace.md 의 상태·실행한 환경 칸 어휘가 정해진 것이 아님
    T-OPEN      WARN   상태: 끝남 인데 trace.md 에 '빈 곳' 이 남음
    L-LINK      ERROR  상대 링크가 가리키는 파일이 없음
    L-CASE      ERROR  링크 대소문자가 실제 파일과 다름 (Windows 에서는 열리지만 GitHub·Linux 에서는 깨짐)
    P-PUBLIC    ERROR  git index 에 공개 저장소에 올리면 안 되는 파일이 있음
    P-IGNORE    ERROR  작업 기록 폴더나 개인 설정이 .gitignore 에 걸리지 않음
    P-SIZE      WARN   git index 의 파일이 5 MB 를 넘음
"""

from __future__ import print_function

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

try:  # Windows 콘솔·파이프에서 한글이 깨지지 않게 (3.7+)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except AttributeError:
    pass

DEFAULT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECKS = ("work", "links", "public")
SIZE_LIMIT = 5 * 1024 * 1024

STAGE_RE = re.compile(r"^- \[(.)\] (\d\.\d)\b(.*)$")
VALID_MARKS = set(" ~?x-!")
STATE_REQUIRED = ("- 요청(원문):", "- 범위:", "- 상태:", "- 지금 단계:")
STATE_VALUES = ("진행", "보류", "끝남")
TRACE_STATUS = ("연결됨", "빈 곳", "미룸(", "해당 없음(")
TRACE_ENV = ("—", "-", "실행함(", "작성만(미실행)", "자료 기준(", "확인 필요")


class Report(object):
    """점검 결과를 모은다. 각 항목 = (심각도, 코드, 경로, 줄, 내용)."""

    def __init__(self, root):
        self.root = root
        self.items = []

    def add(self, sev, code, path, line, msg):
        rel = os.path.relpath(path, self.root).replace(os.sep, "/") if path else "-"
        self.items.append((sev, code, rel, line, msg))

    def error(self, code, path, line, msg):
        self.add("ERROR", code, path, line, msg)

    def warn(self, code, path, line, msg):
        self.add("WARN", code, path, line, msg)

    def counts(self):
        e = sum(1 for i in self.items if i[0] == "ERROR")
        return e, len(self.items) - e

    def codes(self):
        return set(i[1] for i in self.items)


def read_text(path, rep):
    """UTF-8(BOM 허용)로 읽는다. 실패하면 R-ENC 오류를 남기고 None."""
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return f.read()
    except UnicodeDecodeError:
        rep.error("R-ENC", path, 0, "UTF-8 로 읽을 수 없음")
        return None


def table_rows(lines, start):
    """start 줄부터 Markdown 표를 읽는다. 머리줄과 구분줄을 뺀 (줄 번호, 칸 목록) 목록."""
    rows = []
    i = start
    while i < len(lines) and not lines[i].lstrip().startswith("|"):
        if lines[i].startswith("## "):
            return rows
        i += 1
    header_seen = False
    while i < len(lines) and lines[i].lstrip().startswith("|"):
        cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
        if not header_seen:
            header_seen = True
        elif not all(re.match(r"^:?-{3,}:?$", c) for c in cells if c):
            rows.append((i + 1, cells))
        i += 1
    return rows


def find_heading(lines, title):
    for i, ln in enumerate(lines):
        if ln.strip() == title:
            return i
    return -1


# ---------------------------------------------------------------- work
def check_work(root, rep):
    work = os.path.join(root, "docs", "work")
    if not os.path.isdir(work):
        return
    for name in sorted(os.listdir(work)):
        rec = os.path.join(work, name)
        if name.startswith("_") or name.startswith(".") or not os.path.isdir(rec):
            continue
        check_record(rec, rep)


def check_record(rec, rep):
    state_path = os.path.join(rec, "state.md")
    if not os.path.isfile(state_path):
        rep.error("W-STATE", rec, 0, "state.md 가 없음")
        return
    text = read_text(state_path, rep)
    if text is None:
        return
    lines = text.splitlines()

    for key in STATE_REQUIRED:
        if not any(ln.startswith(key) for ln in lines):
            rep.error("W-STATE", state_path, 0, "필수 줄 없음: %s" % key)
    status = ""
    for n, ln in enumerate(lines, 1):
        if ln.startswith("- 상태:"):
            status = ln.split(":", 1)[1].strip()
            if status not in STATE_VALUES:
                rep.error("W-STATE", state_path, n, "상태는 진행/보류/끝남 중 하나: '%s'" % status)

    stages = {}
    for n, ln in enumerate(lines, 1):
        m = STAGE_RE.match(ln)
        if not m:
            continue
        mark, num, rest = m.group(1), m.group(2), m.group(3)
        if mark not in VALID_MARKS:
            rep.error("W-MARK", state_path, n, "단계 표기 [%s] 는 쓰지 않음" % mark)
            continue
        stages[num] = mark
        if mark in "-!" and not ("—" in rest or "(" in rest):
            rep.warn("W-REASON", state_path, n, "%s [%s] 에 이유가 없음 ('— 이유' 또는 '(이유)')" % (num, mark))

    approved_words = set()
    h = find_heading(lines, "## 승인 기록")
    if h >= 0:
        for _n, cells in table_rows(lines, h + 1):
            if len(cells) < 4:
                continue
            stage = cells[1].split()[0] if cells[1].split() else ""
            words = cells[3].strip().strip('"').strip("“”").strip()
            if stage and words:
                approved_words.add(stage)
    for num, mark in sorted(stages.items()):
        if mark == "x" and num not in approved_words:
            rep.error("W-APPROVAL", state_path, 0, "%s 이 [x] 인데 승인 기록에 사용자 말이 없음" % num)

    approved = set(k for k, v in stages.items() if v == "x")
    qdir = os.path.join(rec, "questions")
    if os.path.isdir(qdir):
        for qn in sorted(os.listdir(qdir)):
            if qn.endswith(".md"):
                check_questions(os.path.join(qdir, qn), approved, rep)
    if os.path.isfile(os.path.join(rec, "questions.md")):
        rep.warn("W-STRAY", os.path.join(rec, "questions.md"), 0, "질문 틀은 questions/<번호>-<이름>.md 로 옮긴다")

    spec = os.path.join(rec, "spec.md")
    if "1.3" in approved:
        if not os.path.isfile(spec):
            rep.warn("W-SPEC", rec, 0, "1.3 이 승인됐지만 spec.md 가 없음")
        else:
            check_spec(spec, rep)

    trace = os.path.join(rec, "trace.md")
    if os.path.isfile(trace):
        check_trace(trace, status, rep)


def check_questions(path, approved, rep):
    text = read_text(path, rep)
    if text is None:
        return
    stage = os.path.basename(path).split("-")[0]
    lines = text.splitlines()
    blocks = []  # (시작 줄 번호, 줄 목록)
    for n, ln in enumerate(lines, 1):
        if re.match(r"^#{2,3} Q\d+", ln):
            blocks.append((n, [ln]))
        elif blocks:
            blocks[-1][1].append(ln)
    for start, blk in blocks:
        # HTML 주석 줄은 빼고 본다
        body = [b for b in blk[1:] if not b.strip().startswith("<!--")]
        opts = [b for b in body if re.match(r"^[A-W]\. ", b)]
        if opts and not any(re.match(r"^X\. ", b) for b in body):
            rep.warn("W-OTHER", path, start, "선택지 끝에 'X. 기타' 가 없음")
        if stage in approved:
            for k, b in enumerate(body):
                if b.strip().startswith("[답]:"):
                    ans = b.strip()[len("[답]:"):].strip()
                    nxt = [x for x in body[k + 1:] if x.strip()]
                    if not ans and (not nxt or nxt[0].startswith("#")):
                        rep.error("W-ANSWER", path, start, "%s 승인됐는데 빈 [답]: (%s)" % (stage, blk[0].strip()))


def check_spec(path, rep):
    text = read_text(path, rep)
    if text is None:
        return
    lines = text.splitlines()
    for n, cells in table_rows(lines, 0):
        if len(cells) >= 2 and cells[0] and not cells[1]:
            rep.error("W-SPEC", path, n, "명세 '%s' 칸이 비어 있음 (해당 없으면 '해당 없음(이유)')" % cells[0])


def check_trace(path, status, rep):
    text = read_text(path, rep)
    if text is None:
        return
    lines = text.splitlines()
    open_rows = 0
    for n, cells in table_rows(lines, 0):
        if len(cells) < 7:
            continue
        env, st = cells[4], cells[6]
        if not st.startswith(TRACE_STATUS):
            rep.error("T-TRACE", path, n, "상태 '%s' 는 연결됨/빈 곳/미룸(이유)/해당 없음(이유) 중 하나" % st)
        if env and not env.startswith(TRACE_ENV):
            rep.error("T-TRACE", path, n, "실행한 환경 '%s' 는 —/실행함(…)/작성만(미실행)/자료 기준(…)/확인 필요 중 하나" % env)
        if st.startswith("빈 곳"):
            open_rows += 1
    if status == "끝남" and open_rows:
        rep.warn("T-OPEN", path, 0, "작업은 끝남인데 '빈 곳' %d 줄" % open_rows)


# ---------------------------------------------------------------- links
SKIP_DIRS = {".git", "node_modules", "dist", "build", "output", ".venv", "__pycache__", ".sites-runtime"}
LINK_RE = re.compile(r"!?\[[^\]]*\]\(\s*(<[^>]+>|[^)\s]+)(?:\s+\"[^\"]*\")?\s*\)")
REFDEF_RE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(<[^>]+>|\S+)")


def md_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root).replace(os.sep, "/")
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not (rel == "matlab" and d == "kit")]
        for fn in filenames:
            if fn.lower().endswith(".md"):
                yield os.path.join(dirpath, fn)


def strip_code(text):
    """코드 블록(``` ~~~), 인라인 코드, HTML 주석을 같은 줄 수의 빈 줄로 바꾼다."""
    out, fence = [], None
    for ln in text.splitlines():
        s = ln.lstrip()
        if fence:
            if s.startswith(fence):
                fence = None
            out.append("")
            continue
        if s.startswith("```") or s.startswith("~~~"):
            fence = s[:3]
            out.append("")
            continue
        out.append(re.sub(r"`[^`]*`", "", ln))
    joined = "\n".join(out)
    return re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), joined, flags=re.S)


def case_ok(root, target):
    """target 의 각 경로 조각이 실제 이름과 대소문자까지 같은지."""
    target = os.path.normpath(target)
    rel = os.path.relpath(target, root)
    if rel.startswith(".."):
        return True  # 저장소 밖은 보지 않는다
    cur = root
    for part in rel.split(os.sep):
        if part in (".", ""):
            continue
        try:
            names = os.listdir(cur)
        except OSError:
            return True
        if part not in names:
            return False
        cur = os.path.join(cur, part)
    return True


def check_links(root, rep):
    try:
        from urllib.parse import unquote
    except ImportError:  # pragma: no cover
        from urllib import unquote
    for path in md_files(root):
        text = read_text(path, rep)
        if text is None:
            continue
        body = strip_code(text)
        for n, ln in enumerate(body.splitlines(), 1):
            targets = [m.group(1) for m in LINK_RE.finditer(ln)]
            m = REFDEF_RE.match(ln)
            if m and not ln.lstrip().startswith("[답]:"):  # 질문 파일의 답 칸은 링크 정의가 아니다
                targets.append(m.group(1))
            for t in targets:
                t = t.strip("<>")
                if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", t) or t.startswith("#") or t.startswith("//"):
                    continue
                t = unquote(t.split("#", 1)[0].split("?", 1)[0])
                if not t:
                    continue
                base = root if t.startswith("/") else os.path.dirname(path)
                full = os.path.normpath(os.path.join(base, t.lstrip("/")))
                if not os.path.exists(full):
                    rep.error("L-LINK", path, n, "링크 대상 없음: %s" % t)
                elif not case_ok(root, full):
                    rep.error("L-CASE", path, n, "대소문자가 실제 파일과 다름: %s" % t)


# ---------------------------------------------------------------- public
FORBIDDEN_EXT = (".mat", ".asv", ".tar", ".cs16", ".cf32", ".iq", ".sigmf-data", ".slxc")


def git(root, *args):
    return subprocess.run(["git"] + list(args), cwd=root, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=False)


def public_reason(p):
    """공개 저장소에 올리면 안 되는 경로면 이유, 아니면 None."""
    parts = p.split("/")
    low = p.lower()
    if p.startswith("matlab/kit/"):
        return "Notion 워크북 키트 원본 (matlab/kit/)"
    if p.startswith("docs/work/") and p != "docs/work/README.md" and not p.startswith("docs/work/_template/"):
        return "작업 기록 폴더 (개인 기록, docs/work/<기록>/)"
    if p == ".claude/settings.local.json":
        return "개인 Claude Code 설정"
    if "build" in parts[:-1] or "output" in parts[:-1]:
        return "빌드·실행 출력 (build/, output/)"
    if p.startswith("matlab/sessions/") and any(x.startswith("results") or x == "comparisons" for x in parts[:-1]):
        return "MATLAB 실행 결과 (results*/, comparisons/)"
    if low.endswith(FORBIDDEN_EXT):
        return "실행 결과·원시 IQ·압축 파일 (%s)" % os.path.splitext(low)[1]
    base = parts[-1]
    if base == ".env" or (base.startswith(".env.") and base != ".env.example"):
        return "환경 변수·비밀값 파일"
    return None


def check_public(root, rep):
    r = git(root, "rev-parse", "--is-inside-work-tree")
    if r.returncode != 0:
        rep.warn("P-PUBLIC", None, 0, "git 저장소가 아니라 공개 규칙 점검을 건너뜀")
        return
    r = git(root, "ls-files", "-z")
    for raw in r.stdout.split(b"\0"):
        if not raw:
            continue
        p = raw.decode("utf-8", "replace")
        why = public_reason(p)
        full = os.path.join(root, p)
        if why:
            rep.error("P-PUBLIC", full, 0, "git index 에 있음 - %s. 'git rm --cached' 로 빼고 .gitignore 확인" % why)
        elif os.path.isfile(full) and os.path.getsize(full) > SIZE_LIMIT:
            rep.warn("P-SIZE", full, 0, "%.1f MB - 큰 파일은 만드는 방법을 대신 올린다" % (os.path.getsize(full) / 1048576.0))
    # 저장소의 .gitignore 만으로 판단한다. 개인 전역 무시 파일(~/.config/git/ignore 등)은 다른 PC 에 없을 수 있으므로
    # core.excludesFile 을 없는 파일로 덮어 끈다.
    no_global = "core.excludesFile=" + os.path.join(root, ".hub-check-no-global-excludes")
    for probe in ("docs/work/000000-probe/state.md", ".claude/settings.local.json"):
        if git(root, "-c", no_global, "check-ignore", "-q", "--no-index", probe).returncode != 0:
            rep.error("P-IGNORE", os.path.join(root, ".gitignore"), 0, "%s 가 .gitignore 에 걸리지 않음" % probe)


# ---------------------------------------------------------------- 실행
def run(root, only):
    rep = Report(root)
    if "work" in only:
        check_work(root, rep)
    if "links" in only:
        check_links(root, rep)
    if "public" in only:
        check_public(root, rep)
    return rep


def print_report(rep):
    for sev, code, path, line, msg in sorted(rep.items, key=lambda i: (i[0] != "ERROR", i[2], i[3])):
        loc = "%s:%d" % (path, line) if line else path
        print("%-5s %-10s %s - %s" % (sev, code, loc, msg))
    e, w = rep.counts()
    print("hub_check: 오류 %d, 경고 %d" % (e, w))


# ---------------------------------------------------------------- 자가 시험
GOOD_STATE = """# 작업 상태 - 예시

- 요청(원문): "FIR 단계를 넣고 싶어"
- 범위: 실습 기능 (깊이 표준)
- 상태: 진행
- 지금 단계: 1.3 실험 명세
- 수정 요청 횟수(지금 단계): 0

## 단계

- [x] 0.1 시작 - 범위 확인
- [x] 1.1 현황 파악
- [-] 1.2 이론 확인 — 건너뜀(범위 밖)
- [x] 1.3 실험 명세
- [ ] 2.1 구현 계획

## 승인 기록

| 날짜 | 단계 | 결정 | 사용자 말(그대로) |
|---|---|---|---|
| 2026-12-04 | 0.1 | 범위 확인 | "1" |
| 2026-12-04 | 1.1 | 승인 | "좋아" |
| 2026-12-04 | 1.3 | 승인 | "ㅇㅋ" |

## 산출물 (링크만)

- [명세](spec.md)
"""

GOOD_Q = """# 1.3 실험 명세 - 질문

## Q1 [명세] 크기?
A. 1x2048
X. 기타
[답]: A

## Q2 [환경] Jetson?
A. 안 함
X. 기타
[답]:
PC loopback 만
"""

GOOD_SPEC = """# 실험 명세

| 항목 | 내용 |
|---|---|
| 실험 ID | EDSP-002 |
| 허용차 | 1e-5 |
"""

GOOD_TRACE = """# 추적표

| 명세 항목 | 내용 | 구현 | 시험 | 실행한 환경 | 못 한 환경 | 상태 |
|---|---|---|---|---|---|---|
| 기대값 | peak | a.py | t.py | 실행함(Windows 11, 2026-12-04) | Jetson | 연결됨 |
| 실패 시험 | NaN | | | — | | 빈 곳 |
"""

GOOD_README = """# 저장소

[작업 흐름](docs/workflow.md), [기록](docs/work/README.md#새-기록을-만들-때), [밖](https://example.com)

```text
[코드 블록 안은 안 봄](없는/파일.md)
```

`[인라인 코드도](없는.md)`
"""

GOOD_GITIGNORE = "docs/work/*\n!docs/work/README.md\n!docs/work/_template/\n.claude/settings.local.json\nbuild/\noutput/\n"


def write(root, rel, text):
    path = os.path.join(root, *rel.split("/"))
    d = os.path.dirname(path)
    if not os.path.isdir(d):
        os.makedirs(d)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def make_fixture(root):
    write(root, "README.md", GOOD_README)
    write(root, "docs/workflow.md", "# 흐름\n\n[README](../README.md)\n")
    write(root, "docs/work/README.md", "# 기록\n\n## 새 기록을 만들 때\n")
    write(root, "docs/work/_template/state.md", "# 틀 - 점검하지 않음\n- [?] 9.9 아무거나\n")
    write(root, "docs/work/261204-demo/state.md", GOOD_STATE)
    write(root, "docs/work/261204-demo/questions/1.3-spec.md", GOOD_Q)
    write(root, "docs/work/261204-demo/spec.md", GOOD_SPEC)
    write(root, "docs/work/261204-demo/trace.md", GOOD_TRACE)
    write(root, ".gitignore", GOOD_GITIGNORE)


def git_init(root):
    if shutil.which("git") is None:
        return False
    for args in (("init", "-q"), ("add", "-A")):
        if git(root, *args).returncode != 0:
            return False
    return True


def self_test():
    """좋은 예에서는 아무것도 나오지 않고, 틀린 예마다 기대한 코드가 나오는지 본다."""
    # (이름, 기대 코드, 고장 내는 함수)
    def edit(rel, old, new):
        def f(root):
            path = os.path.join(root, *rel.split("/"))
            with open(path, encoding="utf-8") as fh:
                t = fh.read()
            assert old in t, (rel, old)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(t.replace(old, new, 1))
        return f

    def add(rel, text):
        return lambda root: write(root, rel, text)

    def raw(rel, data):
        def f(root):
            with open(os.path.join(root, *rel.split("/")), "wb") as fh:
                fh.write(data)
        return f

    rec = "docs/work/261204-demo/"
    cases = [
        ("state.md 없음", "W-STATE", lambda r: os.remove(os.path.join(r, *(rec + "state.md").split("/")))),
        ("필수 줄 없음", "W-STATE", edit(rec + "state.md", "- 지금 단계: 1.3 실험 명세\n", "")),
        ("상태 어휘", "W-STATE", edit(rec + "state.md", "- 상태: 진행", "- 상태: 하는 중")),
        ("단계 표기", "W-MARK", edit(rec + "state.md", "- [ ] 2.1", "- [o] 2.1")),
        ("건너뜀 이유 없음", "W-REASON", edit(rec + "state.md", "- [-] 1.2 이론 확인 — 건너뜀(범위 밖)", "- [-] 1.2 이론 확인")),
        ("승인 말 없음", "W-APPROVAL", edit(rec + "state.md", '| 1.3 | 승인 | "ㅇㅋ" |', '| 1.3 | 승인 | "" |')),
        ("승인 줄 없음", "W-APPROVAL", edit(rec + "state.md", "- [ ] 2.1", "- [x] 2.1")),
        ("빈 답", "W-ANSWER", edit(rec + "questions/1.3-spec.md", "[답]: A", "[답]:")),
        ("빈 답 (마지막 질문)", "W-ANSWER", edit(rec + "questions/1.3-spec.md", "[답]:\nPC loopback 만\n", "[답]:\n")),
        ("기타 없음", "W-OTHER", edit(rec + "questions/1.3-spec.md", "A. 1x2048\nX. 기타", "A. 1x2048\nB. 2x2048")),
        ("틀 파일 남음", "W-STRAY", add(rec + "questions.md", "# 틀\n")),
        ("명세 빈 칸", "W-SPEC", edit(rec + "spec.md", "| 허용차 | 1e-5 |", "| 허용차 | |")),
        ("명세 없음", "W-SPEC", lambda r: os.remove(os.path.join(r, *(rec + "spec.md").split("/")))),
        ("추적 상태 어휘", "T-TRACE", edit(rec + "trace.md", "| 연결됨 |", "| 통과 |")),
        ("추적 환경 어휘", "T-TRACE", edit(rec + "trace.md", "실행함(Windows 11, 2026-12-04)", "Jetson 에서 됨")),
        ("끝났는데 빈 곳", "T-OPEN", edit(rec + "state.md", "- 상태: 진행", "- 상태: 끝남")),
        ("깨진 링크", "L-LINK", edit("README.md", "(docs/workflow.md)", "(docs/flow.md)")),
        # Windows·macOS 는 대소문자를 가리지 않아 파일이 "있고" L-CASE, Linux 는 파일이 "없어" L-LINK
        ("대소문자", ("L-CASE", "L-LINK"), edit("README.md", "(docs/workflow.md)", "(docs/Workflow.md)")),
        ("인코딩", "R-ENC", raw("docs/workflow.md", "# 흐름\n".encode("cp949"))),
    ]
    nothing = lambda root: None
    # (이름, 기대 코드, 고장 내는 함수, 'git add -f' 로 강제로 넣을 경로 — 실수로 무시 규칙을 넘어 add 한 경우)
    git_cases = [
        ("기록 commit", "P-PUBLIC", nothing, rec + "state.md"),
        ("키트 commit", "P-PUBLIC", add("matlab/kit/README_FIRST_KO.txt", "kit\n"), None),
        ("기록 폴더 무시 안 됨", "P-IGNORE", edit(".gitignore", "docs/work/*\n", ""), None),
        ("개인 설정 무시 안 됨", "P-IGNORE", edit(".gitignore", ".claude/settings.local.json\n", ""), None),
        ("mat 파일", "P-PUBLIC", add("matlab/sessions/W01-S1/x.mat", "x"), None),
        ("출력 폴더", "P-PUBLIC", add("jetson/output/run-001/result.json", "{}"), "jetson/output/run-001/result.json"),
        ("env 파일", "P-PUBLIC", add(".env", "TOKEN=x\n"), None),
        ("큰 파일", "P-SIZE", add("big.bin", "0" * (SIZE_LIMIT + 1)), None),
    ]

    failures = []
    tmp_parent = tempfile.mkdtemp(prefix="hub_check_")
    try:
        counter = [0]

        def fresh():
            counter[0] += 1
            root = os.path.join(tmp_parent, "case%02d" % counter[0])
            os.makedirs(root)
            make_fixture(root)
            return root

        # 1) 좋은 예: 아무것도 나오지 않아야 한다
        root = fresh()
        rep = run(root, ("work", "links"))
        if rep.items:
            failures.append("좋은 예에서 나옴: %r" % rep.items)
        has_git = git_init(root)
        if has_git:
            rep = run(root, ("public",))
            if rep.items:
                failures.append("좋은 예(public)에서 나옴: %r" % rep.items)

        # 2) 틀린 예: 기대한 코드가 나와야 한다
        for name, code, breaker in cases:
            root = fresh()
            breaker(root)
            got = run(root, ("work", "links")).codes()
            if not got.intersection(code if isinstance(code, tuple) else (code,)):
                failures.append("%s: %s 를 기대했지만 %s" % (name, code, sorted(got) or "없음"))
        if has_git:
            for name, code, breaker, force in git_cases:
                root = fresh()
                breaker(root)
                git_init(root)
                if force:
                    git(root, "add", "-f", "--", force)
                got = run(root, ("public",)).codes()
                if code not in got:
                    failures.append("%s: %s 를 기대했지만 %s" % (name, code, sorted(got) or "없음"))
        else:
            print("git 이 없어 public 자가 시험 %d 개를 건너뜀" % len(git_cases))
    finally:
        shutil.rmtree(tmp_parent, ignore_errors=True)

    total = 1 + len(cases) + (1 + len(git_cases) if has_git else 0)
    for f in failures:
        print("FAIL " + f)
    print("hub_check self-test: %d 개 중 %d 개 통과" % (total, total - len(failures)))
    return 1 if failures else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Hub-DLC 작업 기록·링크·공개 저장소 규칙 점검")
    ap.add_argument("--only", default=",".join(CHECKS), help="쉼표로 구분: work, links, public")
    ap.add_argument("--strict", action="store_true", help="경고도 실패로 (종료 코드 1)")
    ap.add_argument("--root", default=DEFAULT_ROOT, help="저장소 루트 (기본: 이 파일의 ../)")
    ap.add_argument("--self-test", action="store_true", help="틀린 예를 만들어 점검이 잡는지 확인")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    only = tuple(x.strip() for x in a.only.split(",") if x.strip())
    bad = [x for x in only if x not in CHECKS]
    if bad:
        ap.error("모르는 점검: %s (가능: %s)" % (", ".join(bad), ", ".join(CHECKS)))
    rep = run(os.path.abspath(a.root), only)
    print_report(rep)
    e, w = rep.counts()
    return 1 if e or (a.strict and w) else 0


if __name__ == "__main__":
    sys.exit(main())
