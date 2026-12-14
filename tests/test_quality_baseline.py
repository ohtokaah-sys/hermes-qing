#!/usr/bin/env python3
"""tools/quality_baseline.json 的一致性用例（标准库 unittest）。

它守两件 B5 自己守不住的事：
1) 键必须是**仓内相对路径**——共享工具 quality_selfcheck 按绝对路径查基线，相对键在它那里匹配不上，
   所以逐文件「只降不升」只能在这里按相对键真比对（run --check）。
2) 基线里不许出现本机绝对路径（家目录前缀带进公开仓 = 隐私闸 P1 判红）。
"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASELINE = REPO / "tools" / "quality_baseline.json"
GEN = REPO / "tools" / "gen_quality_baseline.py"
SHARED = Path(os.path.expanduser("~/DSH_kaah/xq_monitor/xd_audit/quality_selfcheck.py"))


def load_body() -> dict:
    return json.loads(BASELINE.read_text(encoding="utf-8"))


class BaselineTest(unittest.TestCase):
    def setUp(self):
        if not BASELINE.is_file():
            self.skipTest(f"缺 {BASELINE.name}，跑 make baseline 生成")
        self.body = load_body()

    def test_keys_are_repo_relative(self):
        """每条键 = 仓内相对路径，且对应文件真实存在。"""
        files = self.body.get("files") or {}
        self.assertTrue(files, "基线为空")
        for rel in files:
            self.assertFalse(rel.startswith("/"), f"绝对路径键：{rel}")
            self.assertNotIn("..", Path(rel).parts)
            self.assertTrue((REPO / rel).is_file(), f"键指向的文件不存在：{rel}")

    def test_totals_match_measured_files(self):
        """debt_totals.files 必须等于实测键数（数字来自测量，不是手敲）。"""
        files = self.body.get("files") or {}
        self.assertEqual(self.body["debt_totals"]["files"], len(files))

    def test_no_local_absolute_path_in_file(self):
        """基线正文不得含本机绝对路径前缀。"""
        raw = BASELINE.read_text(encoding="utf-8")
        self.assertNotIn(str(Path.home()), raw)
        self.assertNotIn("/home/", raw)

    def test_roots_are_tools_only(self):
        """测量范围就是 tools/（tests/ 由 B5 硬阈值兜底）。"""
        self.assertEqual(self.body.get("roots"), ["tools"])

    @unittest.skipUnless(SHARED.is_file(), "共享质量工具不在本机，跳过漂移比对")
    def test_committed_baseline_has_no_drift(self):
        """已提交基线对当前代码无漂移（改了 tools/ 却没重测 → 这里红）。"""
        p = subprocess.run([sys.executable, str(GEN), "--check"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("drift=0", p.stdout)


if __name__ == "__main__":
    unittest.main()
