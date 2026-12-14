#!/usr/bin/env python3
"""仓卫生用例：公开仓里不许有任何"本机才有"的痕迹。

为什么有这条：上一版 gen_quality_baseline.py / test_quality_baseline.py 把依赖指向本机组内目录，
本机有那个文件所以 `make ci` 绿，CI（另一台机）没有 → 红。绿只在本机成立 = 假绿。
这里用机械扫描把这类回归钉死：命中即红，并指名文件与行号。

判据只打真路径：形如 /home/<用户名>/ 的绝对路径、另一类家目录前缀、组内目录名、依 $HOME 展开的写入。
文档里的 `/home/USER/` 这类脱敏占位符不算命中（那是台账记录，不是依赖）。
"""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv"}
SKIP_SUFFIX = {".pyc", ".pyo", ".png", ".jpg", ".ico", ".gz", ".zip"}

# 词根在运行时拼接：CPython 会把常量字面量折叠进 .pyc，那样"干净的仓"里也会留下待查的字面量
_join = "".join
# 溯源文件必须能写清"这份副本从哪来"，那是文档不是运行依赖；只豁免这一个文件、只豁免这一条
PROVENANCE_DOCS = {"tools/NOTICE.md"}
PATTERNS = [
    (re.compile(r"/home/(?!USER\b)[A-Za-z0-9_][A-Za-z0-9_.\-]*/"), "本机绝对路径（/home/<用户名>/）", False),
    (re.compile(r"/Users/[A-Za-z0-9_.\-]+/"), "另一类家目录绝对路径", False),
    (re.compile(re.escape(_join(["DSH", "_kaah"]))), "本机组内目录名", True),
    (re.compile(re.escape(_join(["expand", "user("]))), "依赖 $HOME 的路径展开", False),
]


def iter_files():
    for path in REPO.rglob("*"):
        if not path.is_file() or path.suffix in SKIP_SUFFIX:
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(REPO).parts):
            continue
        yield path


class RepoHygieneTest(unittest.TestCase):
    def test_no_host_specific_paths(self):
        """全仓无本机路径/家目录依赖；命中则报 文件:行号 + 原因。"""
        hits = []
        for path in iter_files():
            rel = path.relative_to(REPO).as_posix()
            text = path.read_text(encoding="utf-8", errors="replace")
            for lineno, line in enumerate(text.splitlines(), 1):
                for pattern, why, doc_ok in PATTERNS:
                    if doc_ok and rel in PROVENANCE_DOCS:
                        continue
                    if pattern.search(line):
                        hits.append(f"{rel}:{lineno} 含「{why}」")
        self.assertEqual(hits, [], "发现本机依赖痕迹：\n" + "\n".join(hits))

    def test_tools_are_self_contained(self):
        """tools/ 里引用的工具与阈值都在仓内（不存在指向仓外的默认路径）。"""
        for name in ("quality_selfcheck.py", "quality_thresholds.json",
                     "gen_quality_baseline.py", "check_claims.py"):
            self.assertTrue((REPO / "tools" / name).is_file(), f"缺 tools/{name}")


if __name__ == "__main__":
    unittest.main()
