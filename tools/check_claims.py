#!/usr/bin/env python3
"""本仓声明核对：README 里「几个条目」「几处补丁」这类数字必须等于命令实测。

本仓没有代码，只有声明——所以 CI 能做的、也是唯一值得做的，就是不让声明变成手抄的传言。
口径：
  - 条目数：git 工作区按 `git ls-files` 里路径的顶层分量数（README 里写成「本仓 N 个条目」）——
    只算仓内已跟踪路径：本机多一个 `.venv/`、`.DS_Store` 不该让本项变红，CI 的干净树也不该变绿；
    非 git 工作区（无 `.git`，或本目录只是别的仓的子目录）降级为「按目录条目计」并出声，
    排除 `.git`/`.venv`/`__pycache__` 等噪声——不 exit 2，rc 照常由核对结果给
  - 补丁数：`^## P` 后接数字的行数（README 里写成「当前 N 处」）
  - 必存在文件：README 列出的每个路径都要真在
  - 跨仓锚点：README 指到 packages/<名> 的锚点，逐个对 tools/cross_repo_index.json 的快照核
    （快照里没这个包 ⇒ 红）；本仓没有该仓快照、或 README 没写「代码在 `<仓>`」⇒ SKIP
  - **SKIP 不计通过**：skip>0 时本工具 exit 1——未核对既不是通过、也不是已核对；
    要么补快照、要么删掉那条无从核对的声称
"""
import json
import os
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
        print(f"FAIL 缺依赖：找不到命令 {cmd[0]}——本检查依赖系统 git")
        print("hint 缺依赖判红、不猜结果；在装了 git 的 Linux/macOS/Windows 环境运行")
        sys.exit(2)


def cn2int(s):
    if s.isdigit():
        return int(s)
    if len(s) == 1 and s in CN:
        return CN[s]
    raise AssertionError(f"读不懂中文数字 {s!r}")


NOISE = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
         ".idea", ".vscode", "node_modules", ".DS_Store", "Thumbs.db"}


def is_git_root():
    """ROOT 本身是不是 git 工作区的顶层。

    只跑 `git ls-files` 不够：ROOT 若是某个仓的子目录（夹具常落在临时目录，而临时目录
    可能正好在别的仓下），`ls-files` 会 rc=0 但一条不列——那等于把「没核到」当成「0 个条目」。
    所以先认顶层，认不上就降级成目录口径。
    """
    p = run_cmd(["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"])
    if p.returncode != 0:
        return False
    return pathlib.Path(p.stdout.strip()).resolve() == ROOT.resolve()


def tracked_entries():
    """已跟踪路径的顶层分量；取不到清单返回 None，交调用方降级（不 exit 2）。"""
    p = run_cmd(["git", "-C", str(ROOT), "ls-files", "-z"])
    if p.returncode != 0:
        print(f"NOTE 取不到 git 清单（git ls-files 退出 {p.returncode}）——改按目录条目计")
        return None
    return sorted({n.split("/", 1)[0] for n in p.stdout.split("\0") if n})


def dir_entries():
    """非 git 工作区：按目录条目计，排除 .git/.venv/__pycache__ 等本机噪声——降级必须出声。"""
    print("NOTE 非 git 工作区：按目录条目计（已排除 .git/.venv/__pycache__ 等噪声；"
          "跟踪与否无从判定，rc 仍按核对结果给）")
    return sorted(n for n in os.listdir(ROOT) if n not in NOISE)


def entries():
    """仓内顶层条目：git 工作区按已跟踪路径计；否则按目录条目计（出声降级，不崩）。"""
    if not is_git_root():
        return dir_entries()
    return tracked_entries() or dir_entries()


def readme():
    return (ROOT / "README.md").read_text(encoding="utf-8")


def claims_count():
    """README 声称的条目数 == 顶层条目数（git 工作区按已跟踪路径，否则按目录条目），且逐个列出的路径都真在。"""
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
    headings = re.findall(r"^## P\d", (ROOT / "PRODUCT_PATCHES.md").read_text(encoding="utf-8"), re.M)
    real = len(headings)
    assert claimed == real, f"README 声称 {claimed} 处，实测 {real} 处（^## P 计数）"
    return f"{claimed} 处，实测一致"


INDEX_FILE = "tools/cross_repo_index.json"
AGE_WARN_COMMITS = 0  # 快照龄告警阈值：ref 落后目标 HEAD **超过** 这么多提交就 WARN。
                      # 0 = 只要落后（ref ≠ HEAD）就出声。改这个数 = 改口径；
                      # WARN 不参与 exit code（避免每轮因快照略旧而整条 CI 红），但必须出声。


def git_out(args: list) -> str:
    """跑一条 git 命令，成功返回 strip 后的 stdout，失败返回空串（快照龄不因此判红）。"""
    p = subprocess.run(["git"] + list(args), capture_output=True, text=True)
    return (p.stdout or "").strip() if p.returncode == 0 else ""


def resolve_clone(repo: str, override):
    """克隆位置（按优先级）：--target-clone → CROSS_REPO_CLONE_ROOT 里的候选 → ROOT.parent/<repo>。"""
    if override is not None:
        return override
    roots = [ROOT.parent] + [pathlib.Path(p) for p in
                             os.environ.get("CROSS_REPO_CLONE_ROOT", "").split(":") if p.strip()]
    for parent in roots:
        if (parent / repo / ".git").exists():
            return parent / repo
    return ROOT.parent / repo


def age_line(repo: str, entry: dict, explicit, clone_override) -> str:
    """单个仓的快照龄一行：ref 与目标 HEAD 一致 → OK；不一致（或算不出落后）→ WARN；无 HEAD → NOTE。"""
    ref = str(entry.get("ref") or "?")
    clone = resolve_clone(repo, clone_override)
    head = explicit or (git_out(["-C", str(clone), "rev-parse", "HEAD"]) if (clone / ".git").exists() else "")
    if not head:
        return ("NOTE snapshot-age  " + repo + "@" + ref[:8] + " 未核快照龄（本机无 "
                + str(clone) + " 克隆；可传 --target-head <sha> --target-clone <path>）")
    if head.startswith(ref) or ref.startswith(head):
        return "OK   snapshot-age  " + repo + "@" + ref[:8] + " 与目标 HEAD " + head[:8] + " 一致"
    raw = git_out(["-C", str(clone), "rev-list", "--count", ref + ".." + head]) if (clone / ".git").exists() else ""
    behind = int(raw) if raw.isdigit() else None
    shown = "未知" if behind is None else str(behind) + " 个提交"
    tag = "WARN" if (behind is None or behind > AGE_WARN_COMMITS) else "OK  "
    return (tag + " snapshot-age  " + repo + "@" + ref[:8] + " 钉于 " + str(entry.get("captured_at", "?"))
            + "，落后目标 HEAD " + head[:8] + " " + shown + "（阈值 >" + str(AGE_WARN_COMMITS)
            + " 只出声、不改 rc；该刷快照了：重跑抓包脚本并另起一次提交）")


def age_arg(name: str):
    """取 `--<name> <value>` 的值（没给返回 None）——check_claims 是脚本，用轻量解析。"""
    argv = sys.argv[1:]
    if name not in argv:
        return None
    pos = argv.index(name)
    return argv[pos + 1] if pos + 1 < len(argv) else None


def age_report() -> list:
    """快照龄（C11）：只出声、不进 results、不改 exit code。返回要打印的行（WARN / NOTE / OK）。"""
    explicit = age_arg("--target-head")
    clone_override = age_arg("--target-clone")
    clone_override = pathlib.Path(clone_override) if clone_override else None
    try:
        repos = load_cross_repo_index()
    except AssertionError as e:
        return ["WARN snapshot-age  快照表读不出：" + str(e) + "（不改 rc）"]
    return [age_line(repo, entry, explicit, clone_override)
            for repo, entry in sorted(repos.items()) if isinstance(entry, dict)]


def required_files():
    need = ["README.md", "PRODUCT_PATCHES.md", "LICENSE", ".gitignore", "Makefile",
            "tools/check_claims.py", INDEX_FILE, ".github/workflows/ci.yml"]
    lost = [n for n in need if not (ROOT / n).exists()]
    assert not lost, f"缺文件：{lost}"
    return f"{len(need)} 个入口文件均在"


def load_cross_repo_index():
    """读跨仓快照（只登记目标仓 packages/ 目录名）；坏了/缺了就判红，不降级成「无从核对」。"""
    path = ROOT / INDEX_FILE
    if not path.is_file():
        raise AssertionError(f"缺 {INDEX_FILE}：README 的 packages/ 锚点靠它才可判，删掉它 = 锚点无从核对")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise AssertionError(f"{INDEX_FILE} 不是合法 JSON：{e}")
    repos = data.get("repos")
    if not isinstance(repos, dict) or not repos:
        raise AssertionError(f"{INDEX_FILE} 里没有 repos 段——空快照等于没核")
    return repos


def cross_repo_anchors():
    """README 的 packages/<名> 锚点逐个对快照核；返回 (状态, 明细)。"""
    text = readme()
    anchors = sorted(set(re.findall(r"(?<![A-Za-z0-9_.\-/])packages/([A-Za-z0-9_.\-]+)", text)))
    if not anchors:
        return "PASS", "README 无 packages/ 跨仓锚点"
    m = re.search(r"代码在\s*`([A-Za-z0-9_.\-]+)`", text)
    if not m:
        return "SKIP", (f"{len(anchors)} 条 packages/ 锚点未核：README 没写「代码在 `<仓>`」，"
                        f"不知该对哪份快照")
    repo = m.group(1)
    entry = load_cross_repo_index().get(repo)
    if not isinstance(entry, dict):
        return "SKIP", f"{len(anchors)} 条锚点指向 {repo}，但 {INDEX_FILE} 无该仓快照（未核对）"
    known = set(entry.get("packages") or [])
    assert known, f"{INDEX_FILE} 的 {repo} 快照是空的——等于没核"
    lost = [a for a in anchors if a not in known]
    ref = str(entry.get("ref") or "?")[:8]
    assert not lost, (f"README 的 packages/ 锚点在 {repo}@{ref} 快照（{entry.get('captured_at', '?')}，"
                      f"{len(known)} 个包）里找不到：{lost}")
    return "PASS", f"{len(anchors)} 条锚点均在 {repo}@{ref} 快照（{len(known)} 个包）里"


preflight()
check("entries-claim", claims_count)
check("patch-count", patch_count)
check("required-files", required_files)

# 跨仓锚点：README 的 packages/<名> 逐个对快照核；无快照可核 → SKIP，而 SKIP 不计通过（见下方 exit）
try:
    _st, _detail = cross_repo_anchors()
except AssertionError as e:
    _st, _detail = "FAIL", str(e)
results.append(("cross-repo-anchors", _st, _detail))

passed = sum(1 for _, st, _ in results if st == "PASS")
failed = sum(1 for _, st, _ in results if st == "FAIL")
skipped = sum(1 for _, st, _ in results if st == "SKIP")
for name, st, detail in results:
    print(f"  {st:4} {name:22} {detail}")
print(f"pass={passed} fail={failed} skip={skipped} of {len(results)} checks")
# 快照龄（C11）：只出声、不进 results、不改 exit code——ref 落后目标 HEAD 就 WARN
for _line in age_report():
    print(_line)
if failed:
    sys.exit(1)
if skipped:
    print(f"FAIL SKIP 不计通过：{skipped} 项未核对（要么补 tools/cross_repo_index.json 快照、"
          f"要么删掉那条无从核对的声称——SKIP 既不是通过也不是已核对）")
    sys.exit(1)
print("OK 全部核对通过（无 FAIL、无 SKIP）")
sys.exit(0)
