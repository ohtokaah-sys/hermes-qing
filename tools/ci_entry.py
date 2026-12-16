#!/usr/bin/env python3
"""本仓检查的单入口：跑与 `make ci` **同一套**五步（纯 Python，跨平台）。

为什么要有它：`Makefile` 是 POSIX shell 语法，Windows 上没有 make 就跑不动；
而这五步本来全是 Python 进程（deps-check / tools-check 两段 shell 也只是一串文件存在性判断）。
收进一个 stdlib 脚本后，任何平台（bash / PowerShell / cmd）都是同一条命令、同一套判定、
同一个退出码，不需要额外装包：

    python3 tools/ci_entry.py                  # 文本模式：逐条跑，末行 SUMMARY pass=… fail=… skip=… of N checks
    python3 tools/ci_entry.py --json           # 机读模式：stdout 只有一个 JSON 对象（可直接 json.loads）；
                                               # stderr 只留错误——成功路径 stderr 必须 0 字节
    python3 tools/ci_entry.py --only claims    # 只跑指定步（逗号分隔，仍按 ci 顺序）
    python3 tools/ci_entry.py --list           # 列出可跑的步名：一行一个、无装饰（步名即 --only 的输入）
    python3 tools/ci_entry.py --help           # 步 → 命令 的对照表在这里（信息不丢，只是不进 --list）

机读契约 = **三条共用契约**（JSON 单对象 / 小写三态 / 非法值→非零），外加**本仓收紧一条**：`skip > 0` 即非 0 退出（只豁免 `--only` 的显式缩小范围）；改这几条要同步改 pd / hq / qing 的 ci_entry 与各自 README，README 有完整版：

    · `--json` 时 stdout **只有一个** JSON 对象；每个 check 的 `status` 取值**只能**是小写的
      `"pass"` / `"fail"` / `"skip"`（大写 `"PASS"` 一律算非法值）。所有记录——子进程步、原生步、
      `--only` 的 skip 行——都在 `emit()` 过同一道 `VALID_STATUSES` 校验（出口只有一个）。
    · `status` 出现集合外的值 ⇒ 不输出 JSON、stderr 明确报「非法 status」、退出码 2。
    · `--only <names>`：未选中的步记 `skip`（不是删掉），JSON 带 `"partial": true`；退出码仍只由
      `fail` 决定（这种 skip 不导致非 0）。但「检查器自己判不出的 skip」仍判红——SKIP 不计通过是
      本仓红线，`--only` 只豁免「用户显式缩小范围」这一种。

顺序即判据，与 Makefile 的 `ci` 逐条对应：先查依赖在场、被测文件在场，再做任何判定——
被测物缺失时先报「缺工具」，不让后面的检查替它出一句误导的红。
依赖口径：链内要 **python3 + git**；`make` 只是启动器，不再是依赖（这正是本入口存在的理由）。
子进程一律用 `sys.executable`、路径一律 `pathlib`、临时文件一个不建。

退出码：0=全绿（含 `--only` 未选中项）；1=有红，或有「不是 --only 造成」的 skip（未判定既不是通过、
也不是已核对）；2=入口自身前置失败（未知步名 / 非法 status / 仓根不像仓根）。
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

# 机读契约的三个合法 status：只能小写。字面写死，不由三个常量拼出来——
# 否则把某个常量改坏时，合法集合跟着一起变宽，出口校验形同虚设（变异用例①就是钉这一点）。
VALID_STATUSES = ("pass", "fail", "skip")
STATUS_PASS, STATUS_FAIL, STATUS_SKIP = VALID_STATUSES
# `--only` 未选中项的 detail 前缀：用它把「用户缩小了范围」和「检查器判不出」分开
UNSELECTED = "未选中"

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

# 文本模式写 stdout；--json 模式下人话一律不打（None = 静音），stderr 只留给错误
STREAM = sys.stdout


def say(text: str = "") -> None:
    """往当前人话流写一行并立刻 flush（--json 时流是 None ⇒ 一个字都不打）。"""
    if STREAM is None:
        return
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
    """跑一条子进程命令：现场回显 → 返回 (pass/fail, detail 摘要)。"""
    try:
        proc = subprocess.run(argv, cwd=str(ROOT), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return STATUS_FAIL, f"超时（>{TIMEOUT_S}s）"
    except OSError as exc:
        return STATUS_FAIL, f"无法启动：{exc}"
    for blob in (proc.stdout, proc.stderr):
        if blob:
            say(blob.rstrip("\n"))
    status = STATUS_PASS if proc.returncode == 0 else STATUS_FAIL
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
        return STATUS_FAIL, "FAIL 缺依赖：git（链内 test/hygiene 要用 git）"
    return STATUS_PASS, f"python {python_v} | git 在场"


def tools_check() -> tuple[str, str]:
    """被测文件在场：只查存在性，不跑检查——缺工具时后面每一步的报红都指向错的地方。"""
    absent = [rel for rel in CHECKED if not (ROOT / rel).is_file()]
    if absent:
        say(f"FAIL 缺被测文件：{' '.join(absent)}（先补齐再谈判定）")
        return STATUS_FAIL, f"缺被测文件 {' '.join(absent)}"
    say(f"TOOLS ok | 被测文件 {len(CHECKED)} 个在场")
    return STATUS_PASS, f"被测文件 {len(CHECKED)} 个在场"


def run_native(name: str) -> tuple[str, str]:
    """跑原生步：名字不认识就判 FAIL（宁红不静默）。"""
    if name == "deps-check":
        return deps_check()
    if name == "tools-check":
        return tools_check()
    return STATUS_FAIL, f"未登记的原生步：{name}"


def run_step(name: str, step_args: tuple | None) -> dict:
    """跑一步：回显标题 → （子进程步先查脚本在不在）→ 一条 pass/fail 结论行。"""
    say(f"== {name} ==")
    if step_args is None:
        status, detail = run_native(name)
        say(f"{name}: {status}")
        return {"name": name, "status": status, "detail": detail}
    absent = missing_script(step_args)
    if absent is not None:
        say(f"{name}: {STATUS_FAIL} 缺仓内脚本 {absent}")
        return {"name": name, "status": STATUS_FAIL, "detail": f"缺仓内脚本 {absent}"}
    status, detail = run_cmd(argv_for(step_args))
    say(f"{name}: {status}")
    return {"name": name, "status": status, "detail": detail}


def skipped_step(name: str) -> dict:
    """`--only` 未选中的步：记 skip 并写明原因（未选中 ≠ 通过，更 ≠ 已核对）。"""
    return {"name": name, "status": STATUS_SKIP, "detail": f"{UNSELECTED}（--only 未选）"}


def summarize(results: list[dict]) -> dict:
    """统计四个计数。键名固定小写 pass/fail/skip，与 status 取值一一对应。"""
    counted = {"pass": 0, "fail": 0, "skip": 0}
    for row in results:
        counted[row["status"]] += 1
    return {**counted, "total": len(results)}


def summary_line(summary: dict) -> str:
    """末行摘要：只在文本模式打（--json 时人话全静音，stderr 只留错误）。"""
    return (f"SUMMARY pass={summary['pass']} fail={summary['fail']} "
            f"skip={summary['skip']} of {summary['total']} checks")


def invalid_statuses(results: list[dict]) -> str:
    """契约校验：status 只能是三个小写值；别的一律非法，返回人类可读清单（用于报错）。"""
    bad = [f"{row.get('name', '?')}={row.get('status')!r}"
           for row in results if row.get("status") not in VALID_STATUSES]
    return ", ".join(bad)


def return_code(results: list[dict], summary: dict) -> int:
    """退出码只由 fail 决定，外加一条收紧：**不是** --only 造成的 skip 也算红（未判定 ≠ 通过）。

    `--only` 未选中项记 skip 但不判红——那是用户显式缩小范围，JSON 里已用 partial=true 写明。
    """
    if summary["fail"]:
        return 1
    unselected = sum(1 for row in results
                     if row["status"] == STATUS_SKIP and str(row.get("detail", "")).startswith(UNSELECTED))
    return 1 if summary["skip"] - unselected > 0 else 0


def plan_steps(only: str | None) -> list[tuple[str, tuple | None, bool]] | None:
    """按 --only 排期（保持 STEPS 顺序）：未选中的步**不删**，标记 selected=False 让它们记 skip。

    步名不认识返回 None，让 main 报 2。
    """
    wanted = None
    if only:
        wanted = {part.strip() for part in only.split(",") if part.strip()}
        known = {name for name, _ in STEPS}
        unknown = sorted(wanted - known)
        if unknown:
            print(f"FAIL 未知步名 {unknown}；可选：{sorted(known)}", file=sys.stderr)
            return None
    return [(name, step_args, wanted is None or name in wanted) for name, step_args in STEPS]


def emit(results: list[dict], as_json: bool) -> int:
    """输出层唯一出口：所有记录先过同一道 VALID_STATUSES 校验（非法 → 报错 + 非 0），再吐 JSON 或人话。"""
    bad = invalid_statuses(results)
    if bad:
        # 判定层被改坏（例如有人把状态写成大写）就当场出声红，不猜、不归一，也不吐半截 JSON
        print(f"FAIL 非法 status：{bad}（只允许 {'/'.join(VALID_STATUSES)}）", file=sys.stderr)
        return 2
    summary = summarize(results)
    partial = summary["skip"] > 0
    rc = return_code(results, summary)
    if as_json:
        blob = {"checks": results, "summary": summary, "partial": partial, "rc": rc}
        print(json.dumps(blob, ensure_ascii=False))
        return rc
    if partial:
        say(f"PARTIAL 只跑了 {summary['pass'] + summary['fail']} 步，其余 {summary['skip']} 步记 skip"
            "（未选中 ≠ 通过，JSON 里 partial=true）")
    say(summary_line(summary))
    return rc


def steps_table() -> str:
    """步 → 命令 的对照表：给 --help 用，不进 --list（--list 只留可机读的步名）。"""
    width = max(len(name) for name, _ in STEPS)
    rows = [f"  {name:<{width}}  "
            + ("（原生步：不启子进程）" if step_args is None else " ".join(step_args))
            for name, step_args in STEPS]
    return ("步名与命令（--only 直接接步名：--only " + ",".join(name for name, _ in STEPS) + "）：\n"
            + "\n".join(rows))


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="本仓检查单入口（与 make ci 同一套五步）",
        epilog=steps_table()
        + "\n\n机读契约：--json 时 stdout 只有一个 JSON 对象，stderr 只留错误（成功路径 0 字节）；"
          "每个 check 的 status 只能是 pass/fail/skip（小写；出现别值 → 不输出 JSON、"
          "stderr 报「非法 status」、退出码 2）。--only 未选中的步记 skip 并在 JSON 里带 partial=true，"
          "其 skip 不参与退出码（退出码只由 fail 决定）；但检查器自身判不出的 skip 仍判红。",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true",
                    help="机读输出：stdout 只有一个 JSON 对象，stderr 只留错误（成功路径 0 字节）")
    ap.add_argument("--only", default=None,
                    help="只跑指定的步（逗号分隔，仍按 ci 顺序）；未选中的步记 skip 并带 partial=true，"
                         "这种 skip 不导致非 0——退出码只由 fail 决定")
    ap.add_argument("--list", action="store_true", help="只列出步名：一行一个，无装饰")
    return ap.parse_args()


def main() -> int:
    global STREAM
    args = parse_args()
    if args.json:
        STREAM = None  # 机读模式：人话一个字都不打；stderr 只留给错误
    if args.list:
        for name, _ in STEPS:  # 一行一个步名，无装饰（机器可读，直接喂 --only）
            print(name)
        return 0
    plan = plan_steps(args.only)
    if plan is None:
        return 2
    if not (ROOT / "tools").is_dir():
        print(f"FAIL 仓根不像仓根：{ROOT} 下没有 tools/", file=sys.stderr)
        return 2
    if not args.json:
        say(f"ROOT {ROOT} | python {sys.version.split()[0]}")
    results: list[dict] = []
    for name, step_args, selected in plan:
        if selected:
            results.append(run_step(name, step_args))
        else:
            results.append(skipped_step(name))
    return emit(results, args.json)


if __name__ == "__main__":
    raise SystemExit(main())
