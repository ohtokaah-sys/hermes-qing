#!/usr/bin/env python3
"""本仓声明核对：README 里「几个条目」「几处补丁」这类数字必须等于命令实测。

本仓没有代码，只有声明——所以 CI 能做的、也是唯一值得做的，就是不让声明变成手抄的传言。
口径：
  - 条目数：`ls -A | grep -v '^\\.git$'` 的行数（README 里写成「本仓 N 个条目」）
  - 补丁数：`grep -cE '^## P[0-9]' PRODUCT_PATCHES.md`（README 里写成「当前 N 处」）
  - 必存在文件：README 列出的每个路径都要真在
  - 跨仓锚点：README 指到 qing-plugins 的 packages/... 路径 —— 单仓克隆时无从核对，显式 SKIP
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CN = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}

results = []
runs = []


def check(name, fn):
    runs.append(name)
    try:
        results.append((name, "PASS", fn()))
    except AssertionError as e:
        results.append((name, "FAIL", str(e)))


def preflight():
    """目标仓完整性：缺 README/PRODUCT_PATCHES 时给一句人话并 exit 2（不抛 traceback）。"""
    lost = [n for n in ("README.md", "PRODUCT_PATCHES.md") if not (ROOT / n).is_file()]
    if lost:
        print(f"FAIL 缺目标：{ROOT} 下缺 {lost}")
        print("hint 本工具核对的是仓库声明，须在仓库根（含 README.md 与 PRODUCT_PATCHES.md）里运行")
        sys.exit(2)


def run_cmd(cmd):
    """跑外部命令；命令不在这台机器上时给一句人话并 exit 2（不留 traceback）。"""
    try:
        return subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        print(f"FAIL 缺依赖：找不到命令 {cmd[0]}——本检查依赖系统 ls/grep")
        print("hint 缺依赖判红、不猜结果；在完整 Linux/macOS 环境运行")
        sys.exit(2)


def cn2int(s):
    if s.isdigit():
        return int(s)
    if len(s) == 1 and s in CN:
        return CN[s]
    raise AssertionError(f"读不懂中文数字 {s!r}")


def entries():
    p = run_cmd(["ls", "-A", str(ROOT)])
    return [n for n in p.stdout.split() if n != ".git"]


def readme():
    return (ROOT / "README.md").read_text(encoding="utf-8")


def claims_count():
    """README 声称的条目数 == ls -A 实测条目数，且逐个列出的路径都真在。"""
    text = readme()
    m = re.search(r"本仓([一二三四五六七八九十0-9]+)个条目[^\n]*", text)
    assert m, "README 里找不到「本仓N个条目」这句声明——声明被删了检查就失效"
    claimed = cn2int(m.group(1))
    real = entries()
    assert claimed == len(real), f"README 声称 {claimed} 个条目，实测 {len(real)} 个：{sorted(real)}"
    # 只核枚举子句里的路径（`ls -A ...` 这条命令本身、以及句尾「代码在 `qing-plugins`」都不算本仓文件）
    seg = m.group(0).split("这里不放代码")[0]
    seg = seg.split("）：", 1)[-1]
    listed = re.findall(r"`([A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-/]*)?)`", seg)
    for p in sorted(set(listed)):
        assert (ROOT / p.rstrip("/")).exists(), f"README 列出的 `{p}` 不存在"
    return f"{claimed} 个条目，实测一致；列出 {len(set(listed))} 个路径均在"


def patch_count():
    """README 声称的补丁条数 == grep -cE '^## P[0-9]' 实测。"""
    text = readme()
    m = re.search(r"当前\s*([0-9]+)\s*处", text)
    assert m, "README 里找不到「当前 N 处」这句声明"
    claimed = int(m.group(1))
    p = run_cmd(["grep", "-cE", "^## P[0-9]", str(ROOT / "PRODUCT_PATCHES.md")])
    real = int((p.stdout or "0").strip() or 0)
    assert claimed == real, f"README 声称 {claimed} 处，grep 实测 {real} 处"
    return f"{claimed} 处，实测一致"


def required_files():
    need = ["README.md", "PRODUCT_PATCHES.md", "LICENSE", ".gitignore", "Makefile",
            "tools/check_claims.py", ".github/workflows/ci.yml"]
    lost = [n for n in need if not (ROOT / n).exists()]
    assert not lost, f"缺文件：{lost}"
    return f"{len(need)} 个入口文件均在"


def cross_repo_status():
    """README 指向 qing-plugins 的 packages/ 路径：单仓克隆核对不了，显式 SKIP，不计通过。"""
    return sorted(set(re.findall(r"`(packages/[A-Za-z0-9_.\-/]+)`", readme())))


preflight()
check("entries-claim", claims_count)
check("patch-count", patch_count)
check("required-files", required_files)

# 跨仓锚点：单仓克隆无从核对 → SKIP 行，既不计 pass 也不计 fail（别的仓的 anchors 口径本仓无从核对，不引）
refs = cross_repo_status()
if refs:
    results.append(("cross-repo-anchors", "SKIP",
                    f"{len(refs)} 条指向 qing-plugins 的 packages/ 路径未核（本仓不持有目标仓）"))
else:
    results.append(("cross-repo-anchors", "PASS", "无跨仓 packages/ 锚点"))

passed = sum(1 for _, st, _ in results if st == "PASS")
failed = sum(1 for _, st, _ in results if st == "FAIL")
skipped = sum(1 for _, st, _ in results if st == "SKIP")
for name, st, detail in results:
    print(f"  {st:4} {name:22} {detail}")
print(f"pass={passed} fail={failed} skip={skipped} of {len(results)} checks")
if failed:
    sys.exit(1)
if skipped:
    print(f"OK 无 FAIL；SKIP {skipped} 项跨仓锚点未核（不计通过，也不等于已核对）")
sys.exit(0)
