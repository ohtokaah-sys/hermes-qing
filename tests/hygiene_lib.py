"""仓内「不该出现的东西」扫描器 —— 给 tests/test_repo_hygiene.py 用的、可测的尺子。

为什么单独抽出来：原来整套判据写在 TestCase 方法里，只能对真仓跑一次，
证明不了「词根被改成永不命中时用例会不会红」。抽成函数以后可以喂合成夹具：
先证明尺子有齿（注入即红），再证明尺子钝了的时候用例自己会 FAILED。
"""

import re
from pathlib import Path

# 生成物/依赖目录不是「仓的内容」，扫它们只会引入噪声
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules",
             ".mypy_cache", ".pytest_cache"}
# 真二进制（图片字体压缩包）不扫文本
SKIP_SUFFIX = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2",
               ".pdf", ".zip", ".gz", ".tar"}
# 字节码按字节扫：CPython 会把常量字面量折进 .pyc，源码干净不代表字节码干净
BINARY_SUFFIX = {".pyc", ".pyo"}
# 口径（评审 R2 指出的自相矛盾，二选一取「换更强的保证」）：__pycache__ 在 SKIP_DIRS 里 ⇒ 生成目录下的
# .pyc 不扫——那正是解释器为本仓源码刚编出来的字节码，扫它等于让尺子把自己判红。取而代之的保证是
# tracked_bytecode()：**被 git 跟踪的 .pyc/.pyo 必须为 0**。这条比「扫已 commit 的 .pyc」更严，也没有
# 「.pyc 正好躺在 __pycache__ 里就漏掉」的口子（由 test_repo_hygiene 对真仓机械判定）。
BYTECODE_SUFFIX = (".pyc", ".pyo")
# 唯一豁免：出处说明必须点名上游
PROVENANCE_DOCS = {"tools/NOTICE.md"}


def _patterns() -> tuple:
    """(编译好的正则, 人话说明, 是否属于出处说明豁免类)。"""
    stem = "_" + "kaah"  # 运行时拼接：本文件自己也不留这个词根，否则得给自己开豁免
    return (
        (re.compile(r"/home/(?!USER\b)[A-Za-z0-9_][A-Za-z0-9_.\-]*"),
         "本机绝对路径 /home/<用户>", False),
        (re.compile(r"/Users/[A-Za-z0-9_.\-]+"),
         "本机绝对路径 /Users/<用户>", False),
        (re.compile(r"os\.path\.expand" + r"user\("),
         "os.path.expanduser（换成 %USERPROFILE% 或参数化）", False),
        (re.compile("DSH" + stem),
         "工作区私有名字（只允许在出处说明里出现一次）", True),
    )


PATTERNS = _patterns()


def tracked_bytecode(paths) -> list:
    """从 `git ls-files` 的路径集合里挑出被跟踪的字节码；空列表 = 干净。"""
    return sorted(str(p) for p in paths
                  if str(p).lower().endswith(BYTECODE_SUFFIX))


def iter_files(root):
    root = Path(root)
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts) or not path.is_file():
            continue
        if path.suffix.lower() in SKIP_SUFFIX:
            continue
        yield path


def _read_text(path: Path) -> str:
    """字节码也当文本读（latin-1 逐字节一一对应，ASCII 词根照样命中）。"""
    if path.suffix.lower() in BINARY_SUFFIX:
        return path.read_bytes().decode("latin-1", errors="replace")
    return path.read_text(encoding="utf-8", errors="replace")


def scan_hits(root, patterns=None) -> list:
    """返回命中明细（空 = 干净）。patterns 可注入，方便证明尺子有齿/会钝。"""
    root = Path(root)
    hits: list = []
    for path in iter_files(root):
        rel = path.relative_to(root).as_posix()
        text = _read_text(path)
        for rx, why, doc_ok in (PATTERNS if patterns is None else patterns):
            found = list(rx.finditer(text))
            if not found:
                continue
            if doc_ok and rel in PROVENANCE_DOCS and len(found) == 1:
                continue  # 出处说明点名一次是义务，不是泄露
            if doc_ok and rel in PROVENANCE_DOCS:
                hits.append(f"{rel}: 该词根出现 {len(found)} 次（出处说明只允许 1 次）")
                continue
            for match in found:
                lineno = text.count("\n", 0, match.start()) + 1
                hits.append(f"{rel}:{lineno} 含「{why}」")
    return hits
