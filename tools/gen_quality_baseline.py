#!/usr/bin/env python3
"""生成 tools/quality_baseline.json（结构债基线）。

口径与 qing-plugins/tools/gen_baseline.py、pd-repo 同一条：**数字只由命令产出，人不许手敲**。
本脚本不测量也不判断，只做三件事：调用质量工具 scan、把绝对路径改写成仓内相对路径、写盘。
质量工具是**仓内 vendored 副本** tools/quality_selfcheck.py（来源与改动见 tools/NOTICE.md），
所以本仓脱离任何本机路径也能跑：CI 与 `env HOME=... make ci` 同一份代码、同一套阈值。

为什么要改写路径：quality_selfcheck 的扫描键是 `Path(...).resolve()` 出来的绝对路径，
原样落盘会把本机家目录前缀带进公开仓（privacy_gate P1 机器扫描直接判红），
所以这里的键一律是仓内相对路径（如 `tools/check_claims.py`）。
代价要讲清楚：共享工具 compare() 是按绝对路径查基线的，相对键在它那里匹配不上，
**B5 那一道靠的是硬阈值（文件 600 行 / 函数 80 行 / 嵌套 4 / CCN 15 / 裸 except>0）**，
逐文件比对由本脚本 --check 按相对键做「逐键严格相等」：涨是漂移，**降也是漂移**，键增删同样漂移——
基线不是「下限」，是「当前实况的快照」；要改就重跑 `make baseline`，让改动进 git diff 见人。

用法：
    python3 tools/gen_quality_baseline.py            # 重新测量并写盘
    python3 tools/gen_quality_baseline.py --check    # 只比对已提交基线，漂移即 exit 1
环境变量：
    QUALITY_SELFCHECK  质量工具路径（默认=仓内 tools/quality_selfcheck.py，CI 与干净环境都可跑）
退出码：0=写盘成功/无漂移；1=漂移；2=质量工具不可用（此时不写盘，避免写出空基线冒充绿）
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, "quality_baseline.json")
TOOL_ENV = "QUALITY_SELFCHECK"
DEFAULT_TOOL = os.path.join(HERE, "quality_selfcheck.py")
ROOTS = ("tools",)                 # 只统计本仓定制代码；tests/ 由 B5 的硬阈值兜底
FUNC_KEYS = ("length", "nesting", "ccn")
SCHEMA = "quality_selfcheck/baseline-relative-v1"
NOTE = (
    "键为仓内相对路径（不写本机绝对路径，避免隐私泄露）。质量工具 compare() 按绝对路径查基线，"
    "因此本文件的逐文件条目在 B5 里不参与匹配——B5 靠硬阈值判红绿；逐文件条目由 "
    "tests/test_quality_baseline.py 在 make test 里按相对键**严格相等**比对：指标涨、降、"
    "键增删都算漂移，一律红（旧文案写成单向放宽，与实现的比对方式不符，已按现状改写）。"
    "数字全部由本脚本测量产出，禁手改。"
)


def fail(msg: str, code: int = 2) -> None:
    """结构性失败：一句人话 + 固定退出码 2（不抛 traceback、不写空基线冒充绿）。"""
    print(msg)
    raise SystemExit(code)


def import_tool(path: str):
    """按路径加载共享质量工具（不装包、不复制代码，避免两份口径漂移）。"""
    spec = importlib.util.spec_from_file_location("quality_selfcheck_shared", path)
    if spec is None or spec.loader is None:
        fail(f"FAIL 质量工具无法加载：{path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def measure() -> dict:
    """跑共享工具扫 tools/，返回相对键的基线体（含实测 totals 与 meta）。"""
    tool = os.environ.get(TOOL_ENV) or DEFAULT_TOOL
    if not os.path.isfile(tool):
        fail(f"FAIL 质量工具不可用：{tool}（用 {TOOL_ENV} 指定路径）")
    qs = import_tool(tool)
    qs.load_thresholds(qs.DEFAULT_THRESHOLDS)
    roots = [os.path.join(ROOT, name) for name in ROOTS if os.path.isdir(os.path.join(ROOT, name))]
    if not roots:
        fail("FAIL tools/ 不存在，无从测量")
    current = qs.scan(roots, qs.DEFAULT_EXCLUDES)
    files = {os.path.relpath(abs_path, ROOT).replace(os.sep, "/"): data
             for abs_path, data in current["files"].items()}
    totals = {
        "violations": qs.total_violations(current),
        "files": len(files),
        "wide_except_handlers": sum(d["wide_except"] for d in files.values()),
    }
    meta = {
        "recorded_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "tool": "tools/gen_quality_baseline.py",
        "quality_selfcheck": os.path.basename(tool),
        "thresholds": os.path.basename(qs.DEFAULT_THRESHOLDS),
        "thresholds_sha256": qs.THRESHOLDS_SHA256,
        "limits": dict(qs.LIMITS),
        "max_file_lines": qs.MAX_FILE_LINES,
    }
    return {"schema": SCHEMA, "_note": NOTE, "roots": list(ROOTS),
            "files": files, "debt_totals": totals, "meta": meta}


def write_body(body: dict) -> None:
    text = json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(text)
    totals = body["debt_totals"]
    print(f"WROTE {os.path.relpath(OUT, ROOT)}  files={totals['files']} "
          f"violations={totals['violations']} wide_except={totals['wide_except_handlers']} "
          f"thr={body['meta']['thresholds_sha256'][:8]}")


def drift_file(rel: str, data: dict, old: dict) -> list[str]:
    """单文件对基线：**逐键严格相等**。

    涨（新债/旧债变重）与降（有人顺手改瘦了但没重测）都判红，理由同一个：
    基线必须是「当前实况的快照」，否则「+999 行也算没漂移」这种缺口就永远存在——
    只要判据是「只降不升」，把基线数字往上改就能静默藏债。要改基线，跑 `make baseline`。
    """
    if data == old:
        return []
    out = []
    if data["file_lines"] != old.get("file_lines"):
        out.append(f"DRIFT {rel}: file_lines {old.get('file_lines')}->{data['file_lines']}")
    old_funcs_raw = old.get("funcs")
    new_funcs_raw = data.get("funcs")
    old_funcs: dict = old_funcs_raw if isinstance(old_funcs_raw, dict) else {}
    new_funcs: dict = new_funcs_raw if isinstance(new_funcs_raw, dict) else {}
    for name in sorted(set(new_funcs) | set(old_funcs)):
        if name not in old_funcs:
            out.append(f"DRIFT {rel}: 基线外新增函数 {name}")
        elif name not in new_funcs:
            out.append(f"DRIFT {rel}: 基线内函数消失 {name}")
        else:
            base_raw = old_funcs[name]
            base: dict = base_raw if isinstance(base_raw, dict) else {}
            out += [f"DRIFT {rel}: func_{key}[{name}] {base.get(key)}->{new_funcs[name][key]}"
                    for key in FUNC_KEYS if new_funcs[name][key] != base.get(key)]
    if data.get("wide_except") != old.get("wide_except"):
        out.append(f"DRIFT {rel}: wide_except {old.get('wide_except')}->{data.get('wide_except')}")
    if set(data) != set(old):
        out.append(f"DRIFT {rel}: 结构键不一致 {sorted(set(data) ^ set(old))}")
    if not out:
        out.append(f"DRIFT {rel}: 条目与基线不相等（差异不在上面这些字段里）")
    return out


def drift_new_file(rel: str, data: dict) -> list[str]:
    """键集合不同即红：基线外的文件先登记（make baseline），才谈得上「有没有变坏」。"""
    return [f"DRIFT {rel}: 基线外新增文件（实测 file_lines={data['file_lines']}，先 make baseline 登记）"]


def drift_totals(body: dict, base: dict) -> list[str]:
    """debt_totals 严格相等：总量上调（藏债）与下调（基线不是实况）都红。"""
    now = body["debt_totals"]
    old = base.get("debt_totals")
    if not isinstance(old, dict):
        return ["DRIFT 基线缺 debt_totals（先跑 make baseline）"]
    out = [f"DRIFT 总量 {key} {old.get(key)}->{now[key]}"
           for key in sorted(now) if now[key] != old.get(key)]
    out += [f"DRIFT 总量 基线多出键 {key}" for key in sorted(set(old) - set(now))]
    return out


def drift_lines(body: dict, base: dict) -> list[str]:
    """当前实测 vs 已提交基线：键集合、逐键严格相等、debt_totals 严格相等（空 = 无漂移）。"""
    base_files = base.get("files") or {}
    now_files = body["files"]
    out: list[str] = []
    for rel in sorted(now_files):
        old = base_files.get(rel)
        out += (drift_new_file(rel, now_files[rel]) if old is None
                else drift_file(rel, now_files[rel], old))
    out += [f"DRIFT {rel}: 基线内文件已从扫描面消失（删/改名也算漂移）"
            for rel in sorted(set(base_files) - set(now_files))]
    out += drift_totals(body, base)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只比对已提交基线，不写盘")
    args = ap.parse_args()
    body = measure()
    if not args.check:
        write_body(body)
        return 0
    if not os.path.exists(OUT):
        print(f"FAIL 基线文件不存在：{os.path.relpath(OUT, ROOT)}（先跑 make baseline）")
        return 2
    with open(OUT, encoding="utf-8") as fh:
        base = json.load(fh)
    problems = drift_lines(body, base)
    for line in problems:
        print(line)
    print(f"CHECK files={body['debt_totals']['files']} violations={body['debt_totals']['violations']} "
          f"baseline_files={len(base.get('files') or {})} drift={len(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
