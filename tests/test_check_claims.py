#!/usr/bin/env python3
"""tools/check_claims.py 的真跑用例（只用标准库 unittest，本机无 pytest）。

口径：夹具仓在临时目录现造，把被测脚本原样拷进 `<夹具>/tools/` 再从那里跑——
被测仓的 ROOT 是 `__file__` 的上一级，所以拷贝位置就是它核对的「仓库根」。
覆盖三类：正常 → rc=0；缺依赖/缺目标 → 非 0 且人话、无 traceback；一类声明不符 → rc=1 判红。
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "check_claims.py"

README_OK = """# 夹具仓

本仓七个条目（以 `ls -A | grep -v '^\\.git$'` 计，含 `tools/`、`.github/` 两个目录）：本 README、\
`PRODUCT_PATCHES.md`、`LICENSE`、`.gitignore`、`Makefile`、`tools/check_claims.py`、\
`.github/workflows/ci.yml`。这里不放代码。

## 累计补丁

当前 2 处（以 `grep -cE '^## P[0-9]' PRODUCT_PATCHES.md` 为准）。
"""

PATCHES_OK = "## P1 甲\n\n内容。\n\n## P2 乙\n\n内容。\n"


def make_repo(root: Path, readme: str = README_OK, patches: str = PATCHES_OK) -> Path:
    """在 root 现造一个最小仓：入口文件齐、README 与补丁计数自洽。"""
    (root / "tools").mkdir(parents=True, exist_ok=True)
    (root / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    shutil.copy2(TOOL, root / "tools" / "check_claims.py")
    (root / "README.md").write_text(readme, encoding="utf-8")
    (root / "PRODUCT_PATCHES.md").write_text(patches, encoding="utf-8")
    (root / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (root / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    (root / "Makefile").write_text("ci:\n\t@true\n", encoding="utf-8")
    (root / ".github" / "workflows" / "ci.yml").write_text("name: ci\n", encoding="utf-8")
    return root


def run_tool(root: Path, env_patch=None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.update(env_patch or {})
    return subprocess.run([sys.executable, str(root / "tools" / "check_claims.py")],
                          capture_output=True, text=True, env=env, timeout=60)


class CheckClaimsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hq-claims-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_clean_repo_is_green(self):
        """正常仓：四条检查全 PASS、rc=0。"""
        p = run_tool(make_repo(self.tmp / "repo"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("pass=4", p.stdout)
        self.assertIn("fail=0", p.stdout)

    def test_entries_claim_mismatch_is_red(self):
        """README 声称九个条目、实测七个 → 判红，且报出声称值与实测值。"""
        bad = README_OK.replace("本仓七个条目", "本仓九个条目")
        p = run_tool(make_repo(self.tmp / "repo", readme=bad))
        self.assertEqual(p.returncode, 1)
        self.assertIn("entries-claim", p.stdout)
        self.assertIn("声称 9", p.stdout)

    def test_listed_path_missing_is_red(self):
        """README 列了 `docs/gone.md`（不存在）→ 判红。"""
        bad = README_OK.replace("`LICENSE`", "`LICENSE`、`docs/gone.md`")
        p = run_tool(make_repo(self.tmp / "repo", readme=bad))
        self.assertEqual(p.returncode, 1)
        self.assertIn("docs/gone.md", p.stdout)

    def test_patch_count_mismatch_is_red(self):
        """README 说 5 处、PRODUCT_PATCHES 只有 2 个 `## P` 标题 → 判红。"""
        bad = README_OK.replace("当前 2 处", "当前 5 处")
        p = run_tool(make_repo(self.tmp / "repo", readme=bad))
        self.assertEqual(p.returncode, 1)
        self.assertIn("grep 实测 2 处", p.stdout)

    def test_missing_required_file_is_red(self):
        """删掉 LICENSE → required-files 判红。"""
        root = make_repo(self.tmp / "repo")
        (root / "LICENSE").unlink()
        p = run_tool(root)
        self.assertEqual(p.returncode, 1)
        self.assertIn("缺文件", p.stdout)
        self.assertIn("LICENSE", p.stdout)

    def test_missing_readme_is_friendly_exit2(self):
        """缺目标仓根（无 README）：rc=2、给一句人话、不打 traceback。"""
        root = make_repo(self.tmp / "repo")
        (root / "README.md").unlink()
        p = run_tool(root)
        self.assertEqual(p.returncode, 2)
        self.assertIn("缺目标", p.stdout)
        self.assertNotIn("Traceback", p.stderr + p.stdout)

    def test_missing_shell_dependency_is_friendly_exit2(self):
        """PATH 里没有 ls/grep（缺依赖）：rc=2、给一句人话、不打 traceback。"""
        p = run_tool(make_repo(self.tmp / "repo"), env_patch={"PATH": ""})
        self.assertEqual(p.returncode, 2)
        self.assertIn("缺依赖", p.stdout)
        self.assertNotIn("Traceback", p.stderr + p.stdout)

    def test_cross_repo_anchor_is_skip_not_pass(self):
        """README 里有 packages/ 跨仓锚点 → rc=0 但记 SKIP，不计通过。"""
        with_anchor = README_OK.replace("这里不放代码。", "这里不放代码。代码在 `packages/l0-safety-guard`。")
        p = run_tool(make_repo(self.tmp / "repo", readme=with_anchor))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("SKIP", p.stdout)
        self.assertIn("skip=1", p.stdout)


if __name__ == "__main__":
    unittest.main()
