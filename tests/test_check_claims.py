#!/usr/bin/env python3
"""tools/check_claims.py 的真跑用例（只用标准库 unittest，本机无 pytest）。

口径：夹具仓在临时目录现造，把被测脚本原样拷进 `<夹具>/tools/` 再从那里跑——
被测仓的 ROOT 是 `__file__` 的上一级，所以拷贝位置就是它核对的「仓库根」。
覆盖：正常 → rc=0；缺依赖/缺目标 → 非 0 且人话、无 traceback；声明不符 → rc=1 判红；
跨仓锚点 → 对 tools/cross_repo_index.json 快照判，**SKIP 不计通过**（skip>0 也是 rc=1）。
"""
import json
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

本仓七个条目（非 git 工作区，按目录条目计，排除 `.git`/`.venv` 等噪声；含 `tools/`、`.github/` 两个目录）：本 README、\
`PRODUCT_PATCHES.md`、`LICENSE`、`.gitignore`、`Makefile`、`tools/check_claims.py`、\
`.github/workflows/ci.yml`。这里不放代码。

## 累计补丁

当前 2 处（以 `grep -cE '^## P[0-9]' PRODUCT_PATCHES.md` 为准）。
"""

PATCHES_OK = "## P1 甲\n\n内容。\n\n## P2 乙\n\n内容。\n"

# 夹具跨仓快照：只登记两个包，够核「在快照里」与「不在快照里」两路
INDEX_OK = {
    "schema": "cross-repo-index/v1",
    "repos": {
        "qing-plugins": {
            "captured_at": "2026-12-15",
            "ref": "0000000000000000000000000000000000000000",
            "packages": ["destructive-gate", "l0-safety-guard"],
        }
    },
}

# 带跨仓锚点的 README：锚点写在「这里不放代码」之后，不进 claims_count 的路径枚举
README_ANCHOR = README_OK.replace("这里不放代码。",
                                  "这里不放代码。代码在 `qing-plugins`：`packages/l0-safety-guard`。")


def make_repo(root: Path, readme: str = README_OK, patches: str = PATCHES_OK,
              index=None) -> Path:
    """在 root 现造一个最小仓：入口文件齐、README 与补丁计数自洽、跨仓快照在场。"""
    (root / "tools").mkdir(parents=True, exist_ok=True)
    (root / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    shutil.copy2(TOOL, root / "tools" / "check_claims.py")
    (root / "README.md").write_text(readme, encoding="utf-8")
    (root / "PRODUCT_PATCHES.md").write_text(patches, encoding="utf-8")
    (root / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (root / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    (root / "Makefile").write_text("ci:\n\t@true\n", encoding="utf-8")
    (root / ".github" / "workflows" / "ci.yml").write_text("name: ci\n", encoding="utf-8")
    (root / "tools" / "cross_repo_index.json").write_text(
        json.dumps(INDEX_OK if index is None else index, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return root


def run_tool(root: Path, env_patch=None, args=()) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.update(env_patch or {})
    return subprocess.run([sys.executable, str(root / "tools" / "check_claims.py"), *args],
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

    def test_non_git_workspace_degrades_without_exit2(self):
        """无 git 清单的目录（tar 包/临时目录）：不崩、按目录条目计并出声，rc 仍按核对结果给。"""
        root = make_repo(self.tmp / "repo")
        p = run_tool(root, env_patch={"GIT_CEILING_DIRECTORIES": str(self.tmp)})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("非 git 工作区", p.stdout)
        self.assertIn("pass=4 fail=0", p.stdout)
        self.assertNotIn("Traceback", p.stderr + p.stdout)

    def test_repo_nested_in_other_git_repo_counts_own_entries(self):
        """夹具落在别的仓的子目录里：`git ls-files` 会 rc=0 却一条不列——不许把「没核到」当成 0 个条目。"""
        if shutil.which("git") is None:
            self.skipTest("本机无 git，无从造嵌套场景")
        outer = self.tmp / "outer"
        outer.mkdir()
        subprocess.run(["git", "-C", str(outer), "init", "-q"], check=True)
        p = run_tool(make_repo(outer / "repo"))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("非 git 工作区", p.stdout)
        self.assertIn("pass=4 fail=0", p.stdout)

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
        self.assertIn("实测 2 处", p.stdout)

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

    def test_cross_repo_anchor_in_snapshot_is_green(self):
        """README 的 packages/ 锚点在快照里 → PASS、skip=0、rc=0（锚点从「无从核对」变成「可判」）。"""
        p = run_tool(make_repo(self.tmp / "repo", readme=README_ANCHOR))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("pass=4 fail=0 skip=0", p.stdout)
        self.assertIn("快照", p.stdout)

    def test_cross_repo_anchor_unknown_package_is_red(self):
        """锚点在快照里找不到（凭空出现一个包）→ 判红并点名哪个锚点。"""
        bad = README_ANCHOR.replace("packages/l0-safety-guard", "packages/invented-gate")
        p = run_tool(make_repo(self.tmp / "repo", readme=bad))
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("invented-gate", p.stdout)
        self.assertIn("找不到", p.stdout)

    def test_cross_repo_anchor_without_snapshot_is_red_not_skip_pass(self):
        """有锚点、快照里没有该仓 → SKIP，而 SKIP 不计通过：rc=1（这条就是 H1 的红线）。"""
        empty = {"schema": "cross-repo-index/v1", "repos": {"other-repo": {"packages": ["x"]}}}
        p = run_tool(make_repo(self.tmp / "repo", readme=README_ANCHOR, index=empty))
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("skip=1", p.stdout)
        self.assertIn("SKIP 不计通过", p.stdout)

    def test_cross_repo_anchor_without_declared_repo_is_red(self):
        """有锚点、README 没写「代码在 `<仓>`」→ SKIP、rc=1（宁可红，不假装核过）。"""
        bad = README_OK.replace("这里不放代码。", "这里不放代码。锚点 `packages/l0-safety-guard`。")
        p = run_tool(make_repo(self.tmp / "repo", readme=bad))
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("SKIP 不计通过", p.stdout)

    def test_snapshot_age_warns_without_changing_rc(self):
        """快照龄（C11）：ref ≠ 目标 HEAD 时 WARN 出声，但 rc 仍 0——提醒不判红。"""
        p = run_tool(make_repo(self.tmp / "repo"), args=("--target-head", "1" * 40))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("WARN snapshot-age", p.stdout)
        self.assertIn("pass=4", p.stdout)

    def test_snapshot_age_quiet_when_ref_matches(self):
        """ref 与目标 HEAD 一致时不 WARN（否则每轮都误吵）。"""
        p = run_tool(make_repo(self.tmp / "repo"), args=("--target-head", "0" * 40))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("WARN snapshot-age", p.stdout)
        self.assertIn("OK   snapshot-age", p.stdout)


if __name__ == "__main__":
    unittest.main()
