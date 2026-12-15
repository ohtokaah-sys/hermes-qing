#!/usr/bin/env python3
"""本仓检查的单入口：跑与 `make ci` **同一套**五步（纯 Python，跨平台）。

为什么要有它：`Makefile` 是 POSIX shell 语法，Windows 上没有 make 就跑不动；
而这五步本来全是 Python 进程（deps-check / tools-check 两段 shell 也只是一串文件存在性判断）。
收进一个 stdlib 脚本后，任何平台（bash / PowerShell / cmd）都是同一条命令、同一套判定、
同一个退出码，不需要额外装包：

    python3 tools/ci_entry.py                  # 文本模式：逐条跑，末行 SUMMARY pass=… fail=… skip=… of N checks
    python3 tools/ci_entry.py --json           # 机读模式：stdout 只有一个 JSON 对象（可直接 json.loads），
                                               # 同一行摘要走 stderr；2>&1 合并后末行仍是那句话
    python3 tools/ci_entry.py --only claims    # 只跑指定步（逗号分隔，仍按 ci 顺序）
    python3 tools/ci_entry.py --list           # 列出可跑的步名

顺序即判据，与 Makefile 的 `ci` 逐条对应：先查依赖在场、被测文件在场，再做任何判定——
被测物缺失时先报「缺工具」，不让后面的检查替它出一句误导的红。

依赖口径（本入口带来的唯一变化）：链内检查要 **python3 + git**；`make` 只是启动器，
不再是依赖（这正是本入口存在的理由——Windows 上没有 make 也能跑出同一套判定）。
每一子进程用 `sys.executable`（不写死 `python3`）、路径一律 `pathlib`、临时文件一个不建。

退出码：0=全绿；1=有红或有 SKIP（SKIP 既不是通过也不是已核对）；2=入口自身前置失败。
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
TIMEOUT_S = 900
DETAIL_MAX = 300

# 被测物清单：缺任何一个，后面每一步的判定都不可信（README 的条目声明由 claims 另核）
CHECKED = (
    "tools/ci_entry.py",
    "tools/quality_selfcheck.py",
    "tools/quality_thresholds.json",
    "tools/gen_quality_baseline.py",
    "tools/quality_baseline.json",
    "tools/cross_repo_index.json",
    "tools/check_claims.py",
    "tests/hygiene_lib.py",
)

# 原生步（不走子进程）：deps-check / tools-check 只是依赖与文件存在性判断，不必绕一层 shell
NATIVE = ("deps-check", "tools-check")

# 步名 → 传给 Python 的参数元组；原生步用 None。顺序必须与 Makefile 里 `ci` 的顺序一致。
STEPS = (
    ("deps-check", None),
    ("tools-check", None),
    ("claims", ("tools/check_claims.py",)),
    ("baseline-check", ("tools/gen_quality_baseline.py", "--check")),
    ("test", ("-m", "unittest", "discover", "-s", "tests", "-v")),
)

# 文本模式写 stdout；--json 模式下人话改走 stderr（stdout 只留 JSON）
STREAM = sys.stdout


def say(text: str = "") -> None:
    """往当前人话流写一行并立刻 flush（子进程输出与摘要保持先后可读）。"""
    print(text, file=STREAM)
    STREAM.flush()


def argv_for(step_args: tuple) -> list[str]:
    """步参数 → 完整命令行（解释器一律 sys.executable）。"""
    return [PY, *step_args]


def missing_script(step_args: tuple) -> str | None:
    """步里第一项是仓内脚本时，检查它在不在（`-m …` 这类解释器自带的步不算）。

    缺脚本判 FAIL 而不是 SKIP：脚本没了等于这一步没判定过，不能算通过，也不能假装「不适用」。
    """
    head = step_args[0]
    if head.startswith("-"):
        return None
    if (ROOT / head).is_file():
        return None
    return head


def tail_lines(text: str, keep: int = 2) -> str:
    """取输出里最后 keep 条非空行做 detail（整段进 JSON 太长，也藏不住关键行）。"""
    rows = [ln.strip() for ln in (text or "").replace("\r", "").split("\n") if ln.strip()]
    return " | ".join(rows[-keep:])[:DETAIL_MAX]


def run_cmd(argv: list[str]) -> tuple[str, str]:
    """跑一条子进程命令：现场回显 → 返回 (PASS/FAIL, detail 摘要)。"""
    try:
        proc = subprocess.run(argv, cwd=str(ROOT), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return "FAIL", f"超时（>{TIMEOUT_S}s）"
    except OSError as exc:
        return "FAIL", f"无法启动：{exc}"
    for blob in (proc.stdout, proc.stderr):
        if blob:
            say(blob.rstrip("\n"))
    status = "PASS" if proc.returncode == 0 else "FAIL"
    detail = tail_lines(proc.stdout + "\n" + proc.stderr) or f"rc={proc.returncode}"
    return status, f"rc={proc.returncode} {detail}".strip()


def deps_check() -> tuple[str, str]:
    """依赖在场：链内要 python3（就是自己）+ git；make 只用于转发，缺了只报不判红。"""
    python_v = sys.version.split()[0]
    git_bin = shutil.which("git")
    make_bin = shutil.which("make")
    say(f"DEPS | python {python_v} | git {git_bin or '缺'} | "
        f"make {make_bin or '未安装（本入口不依赖 make）'} | 本仓不用 PyYAML")
    if not git_bin:
        return "FAIL", "FAIL 缺依赖：git（链内 test/hygiene 要用 git）"
    return "PASS", f"python {python_v} | git 在场"


def tools_check() -> tuple[str, str]:
    """被测文件在场：只查存在性，不跑检查——缺工具时后面每一步的报红都指向错的地方。"""
    absent = [rel for rel in CHECKED if not (ROOT / rel).is_file()]
    if absent:
        say(f"FAIL 缺被测文件：{' '.join(absent)}（先补齐再谈判定）")
        return "FAIL", f"缺被测文件 {' '.join(absent)}"
    say(f"TOOLS ok | 被测文件 {len(CHECKED)} 个在场")
    return "PASS", f"被测文件 {len(CHECKED)} 个在场"


def run_native(name: str) -> tuple[str, str]:
    """跑原生步：名字不认识就判 FAIL（宁红不静默）。"""
    if name == "deps-check":
        return deps_check()
    if name == "tools-check":
        return tools_check()
    return "FAIL", f"未登记的原生步：{name}"


def run_step(name: str, step_args: tuple | None) -> dict:
    """跑一步：回显标题 → （子进程步先查脚本在不在）→ 一条 PASS/FAIL 结论行。"""
    say(f"== {name} ==")
    if step_args is None:
        status, detail = run_native(name)
        say(f"{name}: {status}")
        return {"name": name, "status": status, "detail": detail}
    absent = missing_script(step_args)
    if absent is not None:
        say(f"{name}: FAIL 缺仓内脚本 {absent}")
        return {"name": name, "status": "FAIL", "detail": f"缺仓内脚本 {absent}"}
    status, detail = run_cmd(argv_for(step_args))
    say(f"{name}: {status}")
    return {"name": name, "status": status, "detail": detail}


def summarize(results: list[dict]) -> dict:
    """统计四个计数。skip 单列：未判定既不算通过，也不该混进 fail。"""
    counted = {key: [row["status"] for row in results].count(key) for key in ("PASS", "FAIL", "SKIP")}
    return {"pass": counted["PASS"], "fail": counted["FAIL"],
            "skip": counted["SKIP"], "total": len(results)}


def summary_line(summary: dict) -> str:
    """末行摘要：文本模式走 stdout，--json 模式走 stderr，位置不变（合并输出后仍是末行）。"""
    return (f"SUMMARY pass={summary['pass']} fail={summary['fail']} "
            f"skip={summary['skip']} of {summary['total']} checks")


def return_code(summary: dict) -> int:
    """有红 → 1；有 SKIP → 1（未核对不算通过）；全绿 → 0。"""
    return 1 if (summary["fail"] or summary["skip"]) else 0


def select_steps(only: str | None) -> list[tuple] | None:
    """按 --only 过滤（保持 STEPS 顺序）；步名不认识返回 None，让 main 报 2。"""
    if not only:
        return list(STEPS)
    wanted = [part.strip() for part in only.split(",") if part.strip()]
    known = {name for name, _ in STEPS}
    unknown = [name for name in wanted if name not in known]
    if unknown:
        say(f"FAIL 未知步名 {unknown}；可选：{sorted(known)}")
        return None
    return [step for step in STEPS if step[0] in wanted]


def emit(results: list[dict], summary: dict, as_json: bool) -> int:
    """输出层：JSON 只进 stdout，人话摘要进当前人话流；返回进程退出码。"""
    rc = return_code(summary)
    if as_json:
        blob = {"checks": results, "summary": summary, "rc": rc}
        print(json.dumps(blob, ensure_ascii=False))
        print(summary_line(summary), file=sys.stderr)
        return rc
    say(summary_line(summary))
    return rc


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="本仓检查单入口（与 make ci 同一套五步）")
    ap.add_argument("--json", action="store_true",
                    help="机读输出：stdout 只有一个 JSON 对象，摘要行改走 stderr")
    ap.add_argument("--only", default=None, help="只跑指定的步（逗号分隔）")
    ap.add_argument("--list", action="store_true", help="只列出步名")
    return ap.parse_args()


def main() -> int:
    global STREAM
    args = parse_args()
    if args.list:
        for name, step_args in STEPS:
            tail = "（原生步：不启子进程）" if step_args is None else " ".join(step_args)
            say(f"{name:16} {tail}")
        return 0
    steps = select_steps(args.only)
    if steps is None:
        return 2
    if not (ROOT / "tools").is_dir():
        say(f"FAIL 仓根不像仓根：{ROOT} 下没有 tools/")
        return 2
    if args.json:
        STREAM = sys.stderr
    else:
        say(f"ROOT {ROOT} | python {sys.version.split()[0]}")
    results = [run_step(name, step_args) for name, step_args in steps]
    return emit(results, summarize(results), args.json)


if __name__ == "__main__":
    raise SystemExit(main())
