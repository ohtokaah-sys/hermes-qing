#!/usr/bin/env python3
"""仓卫生用例：公开仓里不许有任何"本机才有"的痕迹。

为什么有这条：上一版 gen_quality_baseline.py / test_quality_baseline.py 把依赖指向本机组内目录，
本机有那个文件所以 `make ci` 绿，CI（另一台机）没有 → 红。绿只在本机成立 = 假绿。
这里用机械扫描把这类回归钉死：命中即红，并指名文件与行号。

判据只打真路径：形如 /home/<用户名> 的绝对路径（**结尾带不带斜杠都算**）、另一类家目录前缀、
组内目录名、依 $HOME 展开的写入。文档里的 `/home/USER/` 这类脱敏占位符不算命中。

扫描本身在 tests/hygiene_lib.py（可喂合成夹具，才能证明尺子有齿、钝了自己会红）；
本文件负责三件事：真仓必须干净、夹具注入必须红、正对照必须绿。
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_TESTS_DIR = str(Path(__file__).resolve().parent)
if _TESTS_DIR not in sys.path:  # append 而非 insert(0)：不给同名模块劫持的机会
    sys.path.append(_TESTS_DIR)

import hygiene_lib as hz  # noqa: E402

REPO = Path(__file__).resolve().parents[1]

# 全部在运行时拼接：本文件自己也不留可被扫中的字面量。
# 用 join 而不是 "a" + "b"：CPython 会把常量拼接折叠成完整字面量编进 .pyc，
# 源码干净而字节码有残留（评审 Y2/Y3 那条）。join 是调用，不折叠。
HOME_PATH = "/".join(("", "home", "ohtok"))
PRIVATE = "".join(("DSH", "_kaah"))


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class RepoHygieneTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_no_host_specific_paths(self):
        """真仓必须干净；命中则报 文件:行号 + 原因。"""
        hits = hz.scan_hits(REPO)
        self.assertEqual(hits, [], "发现本机依赖痕迹：\n" + "\n".join(hits))

    def test_tools_are_self_contained(self):
        """tools/ 里引用的工具与阈值都在仓内（不存在指向仓外的默认路径）。"""
        for name in ("quality_selfcheck.py", "quality_thresholds.json",
                     "gen_quality_baseline.py", "check_claims.py"):
            self.assertTrue((REPO / "tools" / name).is_file(), f"缺 tools/{name}")

    # ---- 尺子自检：注入必须红，正对照必须绿 -------------------------------------

    def test_ruler_is_not_blind(self):
        """四类样本各注入一份，每一类都必须命中；词根被改成永不命中 → 本用例 FAILED。"""
        write(self.root, "a.md", f"跑法：cd {HOME_PATH}\n")
        write(self.root, "b.py", "P = os.path.expand" + "user('~/x')\n")
        write(self.root, "c.md", f"来源 {PRIVATE}/xq_monitor\n")
        (self.root / "e.pyc").write_bytes(b"/Users/" + b"someone" + b"/x")
        got = " ".join(hz.scan_hits(self.root))
        for _, why, _ in hz.PATTERNS:
            self.assertIn(why, got, f"这一类样本没被命中：{why}（尺子钝了）")

    def test_bare_home_path_without_trailing_slash_is_red(self):
        """裸写 `/home/<用户>`（结尾没斜杠）也必须红——上一版只认带斜杠的写法，裸写就漏。"""
        write(self.root, "docs/run.md", f"cd {HOME_PATH}\n")
        hits = hz.scan_hits(self.root)
        self.assertEqual(len(hits), 1, hits)
        self.assertIn("docs/run.md:1", hits[0])

    def test_pyc_is_scanned(self):
        """.pyc 按字节扫（常量可能被折进字节码）——只限不在 SKIP_DIRS 生成目录里的 .pyc；
        __pycache__ 下的字节码不扫，改由 test_no_tracked_bytecode 守「tracked .pyc 必须 0」。"""
        (self.root / "tools").mkdir()
        (self.root / "tools" / "stale.pyc").write_bytes(b"\x00\x01" + HOME_PATH.encode() + b"\x00")
        hits = hz.scan_hits(self.root)
        self.assertTrue(hits, "仓里的 .pyc 没被扫")
        self.assertIn("tools/stale.pyc", hits[0])

    def test_pycache_dir_is_skipped_by_design(self):
        """生成目录里的 .pyc 不扫：那是解释器为本仓源码刚编出来的缓存，扫它等于让尺子判自己红。
        钉住这个口径，免得有人把 __pycache__ 从 SKIP_DIRS 里删掉后以为更严、实际更吵。"""
        (self.root / "tools" / "__pycache__").mkdir(parents=True)
        target = self.root / "tools" / "__pycache__" / "stale.cpython-312.pyc"
        target.write_bytes(b"\x00" + HOME_PATH.encode() + b"\x00")
        self.assertEqual(hz.scan_hits(self.root), [])

    # ---- 字节码进仓 = 红（口径比「扫 .pyc」更严：连 __pycache__ 里的也算） ----------

    def test_no_tracked_bytecode(self):
        """被 git 跟踪的 .pyc/.pyo 必须为 0：字节码进仓就绕过了所有按文本的口径检查。"""
        proc = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z"],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        tracked = [p for p in proc.stdout.split("\0") if p]
        self.assertGreater(len(tracked), 0, "git ls-files 空 ⇒ 这条断言此刻没覆盖任何文件")
        self.assertEqual(hz.tracked_bytecode(tracked), [], "仓里跟进了字节码")

    def test_tracked_bytecode_ruler_is_not_blind(self):
        """同一把尺子喂进 .pyc/.pyo 必须命中——否则上面的「0」可能只是它永远不命中。"""
        self.assertEqual(
            hz.tracked_bytecode(["tools/a.py", "tools/b.PYC", "__pycache__/c.pyo"]),
            ["__pycache__/c.pyo", "tools/b.PYC"])

    def test_pycache_is_gitignored(self):
        """.gitignore 必须覆盖 __pycache__/ 与 *.pyc：本地字节码残留不出仓的前提。"""
        for probe in ("tests/__pycache__/probe.cpython-312.pyc", "stale.pyc"):
            proc = subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q", "--no-index", probe],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, f"{probe} 未被 .gitignore 覆盖")

    def test_home_placeholder_stays_green(self):
        """脱敏占位符 `/home/USER/...` 是台账写法，不该误红。"""
        write(self.root, "README.md", "cd /home/USER/project && make ci\n")
        self.assertEqual(hz.scan_hits(self.root), [])

    # ---- 溯源豁免只认一处 ---------------------------------------------------

    def test_provenance_single_mention_is_exempt(self):
        """出处说明点名上游一次：这是义务，不是泄露。"""
        write(self.root, "tools/NOTICE.md", f"上游：{PRIVATE}/xq_monitor\n")
        self.assertEqual(hz.scan_hits(self.root), [])

    def test_provenance_second_mention_is_red(self):
        """同一个词根在出处说明里出现第二次：豁免失效（豁免是给一句话的，不是给一个文件的）。"""
        write(self.root, "tools/NOTICE.md", f"上游：{PRIVATE}/xq_monitor\n再次：{PRIVATE}\n")
        hits = hz.scan_hits(self.root)
        self.assertEqual(len(hits), 1, hits)
        self.assertIn("2 次", hits[0])

    def test_provenance_name_outside_notice_is_red(self):
        """豁免只对 tools/NOTICE.md 生效；README 里写出来就是泄露。"""
        write(self.root, "README.md", f"来源 {PRIVATE}/xq_monitor\n")
        hits = hz.scan_hits(self.root)
        self.assertEqual(len(hits), 1, hits)
        self.assertIn("README.md", hits[0])


if __name__ == "__main__":
    unittest.main()
