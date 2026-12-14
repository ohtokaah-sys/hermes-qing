#!/usr/bin/env python3
"""tools/gen_quality_baseline.py 的真跑用例（标准库 unittest）。

夹具仓在临时目录现造，把被测脚本拷进 `<夹具>/tools/` 再从那里跑（ROOT 由脚本位置推出）。
覆盖：正常生成 → rc=0 且键为相对路径；漂移 → rc=1 判红；缺基线/缺共享工具 → rc=2 且无 traceback。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "gen_quality_baseline.py"

ALPHA = '''"""夹具甲。"""


def add(a, b):
    return a + b
'''

BETA = '''"""夹具乙。"""

LIMIT = 3


def twice(x):
    return x * 2
'''


def make_repo(root: Path) -> Path:
    """现造一个只含 tools/ 的最小仓（被测脚本只扫 tools/，工具与阈值也一并带上）。"""
    (root / "tools").mkdir(parents=True, exist_ok=True)
    shutil.copy2(TOOL, root / "tools" / "gen_quality_baseline.py")
    shutil.copy2(REPO / "tools" / "quality_selfcheck.py", root / "tools" / "quality_selfcheck.py")
    shutil.copy2(REPO / "tools" / "quality_thresholds.json", root / "tools" / "quality_thresholds.json")
    (root / "tools" / "alpha.py").write_text(ALPHA, encoding="utf-8")
    (root / "tools" / "beta.py").write_text(BETA, encoding="utf-8")
    return root


def run_gen(root: Path, *args, env_patch=None) -> subprocess.CompletedProcess:
    env = {**os.environ, **(env_patch or {})}
    return subprocess.run([sys.executable, str(root / "tools" / "gen_quality_baseline.py"), *args],
                          capture_output=True, text=True, env=env, timeout=120)


class GenQualityBaselineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hq-gen-"))
        self.repo = make_repo(self.tmp / "repo")
        self.out = self.repo / "tools" / "quality_baseline.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_generate_writes_relative_keys(self):
        """首次生成：rc=0，键全是仓内相对路径，totals 等于实测文件数。"""
        p = run_gen(self.repo)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertTrue(self.out.is_file())
        body = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(sorted(body["files"]),
                         ["tools/alpha.py", "tools/beta.py", "tools/gen_quality_baseline.py",
                          "tools/quality_selfcheck.py"])
        self.assertEqual(body["debt_totals"]["files"], 4)
        raw = self.out.read_text(encoding="utf-8")
        self.assertNotIn("/home" + "/", raw)
        self.assertNotIn(str(Path.home()), raw)

    def test_check_clean_is_green(self):
        """生成后立刻 --check：无漂移、rc=0。"""
        self.assertEqual(run_gen(self.repo).returncode, 0)
        p = run_gen(self.repo, "--check")
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("drift=0", p.stdout)

    def test_check_detects_drift_as_red(self):
        """给已有文件加行（变坏）→ --check 判红 rc=1，并指名文件。"""
        self.assertEqual(run_gen(self.repo).returncode, 0)
        with open(self.repo / "tools" / "alpha.py", "a", encoding="utf-8") as fh:
            fh.write("# 注释一行\n# 注释两行\n# 注释三行\n")
        p = run_gen(self.repo, "--check")
        self.assertEqual(p.returncode, 1)
        self.assertIn("DRIFT", p.stdout)
        self.assertIn("tools/alpha.py", p.stdout)

    def test_file_line_criterion_is_live(self):
        """锁住 vendored 判定本身：601 行文件必须被记成 1 处违反。

        判据被改成永不命中（`if data["file_lines"] > MAX_FILE_LINES` → `if False`）时，
        violations 会掉到 0，这条 FAILED——不会「悄悄变绿」。
        顺带验 D1：基线外的 601 行文件 = 漂移，rc=1 且 drift>=1。
        """
        self.assertEqual(run_gen(self.repo).returncode, 0)
        (self.repo / "tools" / "big601.py").write_text(
            "".join(f"V{i} = {i}\n" for i in range(601)), encoding="utf-8")
        p = run_gen(self.repo, "--check")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("DRIFT tools/big601.py", p.stdout)
        self.assertGreaterEqual(int(re.findall(r"drift=(\d+)", p.stdout)[-1]), 1, p.stdout)
        self.assertEqual(run_gen(self.repo).returncode, 0)
        body = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(body["files"]["tools/big601.py"]["file_lines"], 601)
        self.assertGreaterEqual(body["debt_totals"]["violations"], 1,
                                "601 行的文件没被记成违反：file_lines 判据失效了")

    def _tamper(self, bump: int) -> subprocess.CompletedProcess:
        """改基线里的数字（不动任何源码），再 --check。"""
        self.assertEqual(run_gen(self.repo).returncode, 0)
        body = json.loads(self.out.read_text(encoding="utf-8"))
        body["files"]["tools/alpha.py"]["file_lines"] += bump
        body["debt_totals"]["violations"] += bump
        self.out.write_text(json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True),
                            encoding="utf-8")
        return run_gen(self.repo, "--check")

    def test_baseline_raise_is_red(self):
        """把基线数字往上改（把债藏进基线）：必须红——否则「+999 也算没漂移」。"""
        p = self._tamper(999)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("DRIFT tools/alpha.py", p.stdout)
        self.assertIn("DRIFT 总量 violations", p.stdout)

    def test_baseline_lower_is_red(self):
        """往下改 1 也是红：基线是实况快照，不是可以随便放松的下限。"""
        p = self._tamper(-1)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("DRIFT tools/alpha.py", p.stdout)

    def test_check_without_baseline_exit2(self):
        """没有基线就跑 --check：rc=2、给一句人话、不打 traceback。"""
        p = run_gen(self.repo, "--check")
        self.assertEqual(p.returncode, 2)
        self.assertIn("基线文件不存在", p.stdout)
        self.assertNotIn("Traceback", p.stderr + p.stdout)

    def test_missing_shared_tool_exit2(self):
        """共享质量工具不在（缺依赖）：rc=2 人话、且不写空基线冒充绿。"""
        p = run_gen(self.repo, env_patch={"QUALITY_SELFCHECK": str(self.tmp / "absent.py")})
        self.assertEqual(p.returncode, 2)
        self.assertIn("质量工具不可用", p.stdout)
        self.assertNotIn("Traceback", p.stderr + p.stdout)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
