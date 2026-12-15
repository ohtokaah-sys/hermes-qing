#!/usr/bin/env python3
"""tools/quality_baseline.json 的一致性用例（标准库 unittest，零仓外依赖）。

它守三件 B5 自己守不住的事：
1) 键必须是**仓内相对路径**——质量工具的 compare() 按绝对路径查基线，相对键在它那里匹配不上，
   所以逐文件条目只能在这里按相对键比对（run --check），而且是**严格相等**：指标涨、降、键增删
   都算漂移、一律红（旧文案写成单向放宽，与实现的比对方式不符，已按现状改写）。
2) 基线里不许出现本机绝对路径（家目录前缀带进公开仓 = 隐私闸 P1 判红）。
3) 阈值文件的 sha256 必须是钉住的那个值——改阈值=改口径，必须有人当场看见红并说明理由。
本文件与 tools/ 的 vendored 副本一起工作，CI 上没有本机任何目录也照样跑。
"""
import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASELINE = REPO / "tools" / "quality_baseline.json"
GEN = REPO / "tools" / "gen_quality_baseline.py"
SHARED = REPO / "tools" / "quality_selfcheck.py"      # 仓内 vendored 副本，不依赖本机路径
THRESHOLDS = REPO / "tools" / "quality_thresholds.json"
# 放宽判据=改口径：这行变了，必须在同一个 commit 里说明凭什么（见 tools/NOTICE.md）
EXPECTED_THRESHOLDS_SHA256 = "bb4aad4603c3abb70d67aef61798c68144a5d672f2dd696eae55de98ba79e335"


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
        self.assertNotIn("/home" + "/", raw)

    def test_roots_are_tools_only(self):
        """测量范围就是 tools/（tests/ 由 B5 硬阈值兜底）。"""
        self.assertEqual(self.body.get("roots"), ["tools"])

    def test_vendored_tool_and_thresholds_in_repo(self):
        """工具与阈值都在仓内：clone 出来就能跑，不需要本机任何目录。"""
        self.assertTrue(SHARED.is_file(), f"缺仓内质量工具 {SHARED.name}")
        self.assertTrue(THRESHOLDS.is_file(), f"缺仓内阈值 {THRESHOLDS.name}")

    def test_thresholds_sha256_is_pinned(self):
        """阈值文件的 sha256 必须等于钉住值（改了=改口径，必须显式过这一关）。"""
        digest = hashlib.sha256(THRESHOLDS.read_bytes()).hexdigest()
        self.assertEqual(digest, EXPECTED_THRESHOLDS_SHA256)

    def test_baseline_records_same_thresholds_sha(self):
        """基线 meta 里记的阈值 sha 与仓内阈值文件一致（口径自证）。"""
        self.assertEqual(self.body["meta"]["thresholds_sha256"], EXPECTED_THRESHOLDS_SHA256)

    def test_committed_baseline_has_no_drift(self):
        """已提交基线对当前代码无漂移（改了 tools/ 却没重测 → 这里红）。"""
        p = subprocess.run([sys.executable, str(GEN), "--check"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("drift=0", p.stdout)


if __name__ == "__main__":
    unittest.main()
