"""`tools/ci_entry.py` 的实测（不是读代码猜）：机读与文本同源、注入失败两模式同时红、
未知步名 exit 2、原生步不依赖任何外部命令、--list 的步名与 ci 顺序一致。

迭代9 机读契约（三条共用契约：JSON 单对象 / 小写三态 / 非法值→非零）在这里钉死：先把契约写成一条可判定谓词（`contract_violations`），
再给每条契约配一条**变异**用例——把入口拷进临时树里改坏，谓词必须报出问题。
正常入口谓词非空 = 实现跑偏；变异体谓词照样为空 = 这条契约没有执法者。

    契约① status 只能是小写 pass/fail/skip  → 变异：pass 写成 PASS    → 必须非 0 + stderr 报「非法 status」
    契约② --only 未选中项必须记 skip         → 变异：未选中项记成 pass → 谓词必须报「未选中项记成了 pass」
    契约③ --only 的 skip 不导致非 0          → 变异：skip 也计入退出码 → 谓词必须报「rc≠0」

本组用例只跑**单步**（`--only …`）。整跑会把本文件自己再跑一遍（unittest 就在 ci 链里），
那是递归，不是验证；单步已足够覆盖入口的输出层、退出码与「不启 shell」的口径。
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "tools" / "ci_entry.py"
README = ROOT / "README.md"
PY = sys.executable
SUMMARY_TAG = "SUMMARY pass="
CI_STEPS = ["deps-check", "tools-check", "claims", "baseline-check", "test"]
# 契约①的合法取值集合（小写，写死——改这里等于改契约，三仓要一起改）
CONTRACT_STATUSES = {"pass", "fail", "skip"}
# 与入口 UNSELECTED 同一措辞：用它认出「这条 skip 是 --only 没选，不是判不出来」
UNSELECTED = "未选中"


def run_entry(*args: str, env: dict | None = None):
    """跑入口本体，返回 (rc, stdout, stderr)。env 用来注入失败/砍 PATH，不落任何文件。"""
    merged = dict(os.environ)
    if env:
        merged.update(env)
    proc = subprocess.run([PY, str(ENTRY), *args], cwd=str(ROOT), capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          env=merged, timeout=600)
    return proc.returncode, proc.stdout, proc.stderr


def last_line(text: str) -> str:
    """末行（跳过空行）——摘要行的位置契约就是「末行」。"""
    rows = [ln for ln in text.splitlines() if ln.strip()]
    return rows[-1] if rows else ""


def summary_counts(text: str) -> dict | None:
    """从 `SUMMARY pass=… fail=… skip=… of N checks` 那行抠出三个计数；不是摘要行就返回 None。"""
    line = last_line(text)
    if not line.startswith(SUMMARY_TAG):
        return None
    pairs = dict(tok.split("=", 1) for tok in line.split() if "=" in tok)
    return {key: int(pairs[key]) for key in ("pass", "fail", "skip") if key in pairs}


def contract_violations(blob: dict, selected: set[str]) -> list[str]:
    """迭代9 机读契约的可判定谓词：正常入口必须返回空列表；变异体必须返回非空（= 变异被看见）。

    三条契约逐条落地：①取值集合 ②未选中项必须是 skip ③只有 --only 造成的 skip 时 rc 必须为 0。
    """
    problems: list[str] = []
    for row in blob["checks"]:
        name, status = row.get("name"), row.get("status")
        detail = str(row.get("detail", ""))
        if status not in CONTRACT_STATUSES:
            problems.append(f"非法 status：{name}={status!r}")
        elif name in selected and status == "skip" and detail.startswith(UNSELECTED):
            problems.append(f"选中项 {name} 被记成 --only 的 skip")
        elif name not in selected and status != "skip":
            problems.append(f"未选中项 {name} 记成了 {status}")
    if len(selected) < len(CI_STEPS) and blob.get("partial") is not True:
        problems.append(f"--only 只跑 {len(selected)} 步，JSON 却没带 partial=true（现值 {blob.get('partial')!r}）")
    if blob["summary"]["fail"] == 0 and blob["rc"] != 0:
        problems.append("没有 fail 却 rc≠0：--only 的 skip 被算成了红")
    if blob["summary"]["fail"] and blob["rc"] != 1:
        problems.append(f"有 fail 却不是 rc=1（现值 {blob['rc']}）")
    return problems


def mutate_entry(case: unittest.TestCase, replacements: dict[str, str]) -> tuple[Path, Path]:
    """把入口原样拷进临时树做定点变异，返回 (副本, 临时仓根)。

    不动仓内文件，也不在产码里留测试开关；临时树只造一个空的 tools/，
    让入口的仓根自查（tools/ 在不在）能过——用例一律只跑 --only 单步，不需要仓里别的东西。
    """
    holder = tempfile.TemporaryDirectory(prefix="ci-entry-mut-")
    case.addCleanup(holder.cleanup)
    tree = Path(holder.name)
    (tree / "tools").mkdir()
    src = ENTRY.read_text(encoding="utf-8")
    for old, new in replacements.items():
        if src.count(old) != 1:
            raise AssertionError(f"变异锚点在该文件里出现 {src.count(old)} 次（必须恰好 1 次）：{old!r}")
        src = src.replace(old, new)
    copy = tree / "tools" / "ci_entry.py"
    copy.write_text(src, encoding="utf-8")
    return copy, tree


def run_script(script: Path, cwd: Path, *args: str):
    """跑任意一份入口副本（变异体），返回 CompletedProcess。"""
    return subprocess.run([PY, str(script), *args], cwd=str(cwd), capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=600)


class EntryPointTest(unittest.TestCase):
    def test_json_stdout_parses_and_matches_text_summary(self) -> None:
        rc_text, out_text, _ = run_entry("--only", "claims")
        rc_json, out_json, err_json = run_entry("--json", "--only", "claims")
        blob = json.loads(out_json)  # stdout 必须是纯 JSON，不能被摘要行污染
        self.assertEqual(sorted(blob), ["checks", "partial", "rc", "summary"])
        self.assertEqual(blob["rc"], rc_json)
        # --only 不再把别的步删掉：五个步都在，没选中的记 skip（契约②）
        self.assertEqual([row["name"] for row in blob["checks"]], CI_STEPS)
        statuses = {row["name"]: row["status"] for row in blob["checks"]}
        self.assertEqual(statuses["claims"], "pass")
        self.assertEqual(statuses["deps-check"], "skip")
        self.assertTrue(blob["partial"], "用了 --only 就必须带 partial=true")
        self.assertEqual(blob["summary"]["total"], len(CI_STEPS))
        self.assertEqual(blob["summary"]["skip"], len(CI_STEPS) - 1)
        self.assertEqual(rc_text, 0, "skip 只来自 --only 时不得导致非 0（契约③）")
        self.assertEqual(rc_json, 0)
        self.assertEqual(contract_violations(blob, {"claims"}), [])
        text_counts = summary_counts(out_text)
        self.assertIsNotNone(text_counts, "文本模式末行必须是摘要行")
        assert text_counts is not None
        for key in ("pass", "fail", "skip"):
            self.assertEqual(text_counts[key], blob["summary"][key])
        self.assertEqual(err_json, "", "迭代11：--json 成功路径 stderr 必须 0 字节（人话全静音）")

    def test_json_status_values_are_the_lowercase_three(self) -> None:
        """契约①：--json 里每个 status 都只能是 pass/fail/skip（大写 PASS 一律非法）。"""
        rc, out, _ = run_entry("--json", "--only", "deps-check,tools-check")
        self.assertEqual(rc, 0, out)
        blob = json.loads(out)
        self.assertEqual({row["status"] for row in blob["checks"]} - CONTRACT_STATUSES, set())
        self.assertEqual(contract_violations(blob, {"deps-check", "tools-check"}), [])

    def test_injected_failure_turns_both_modes_red(self) -> None:
        broken = {"QUALITY_SELFCHECK": os.path.join(ROOT, "tools", "no-such-tool.py")}
        rc_text, out_text, _ = run_entry("--only", "baseline-check", env=broken)
        rc_json, out_json, _ = run_entry("--json", "--only", "baseline-check", env=broken)
        self.assertNotEqual(rc_text, 0, "注入了不可用的质量工具，文本模式必须红")
        text_counts = summary_counts(out_text)
        self.assertIsNotNone(text_counts, "文本模式末行必须是摘要行")
        assert text_counts is not None
        self.assertGreater(text_counts["fail"], 0)
        blob = json.loads(out_json)
        self.assertNotEqual(blob["rc"], 0, "--json 的 rc 必须非 0")
        self.assertGreater(blob["summary"]["fail"], 0)
        self.assertEqual(blob["rc"], rc_json)

    def test_native_tools_check_needs_no_external_command(self) -> None:
        """PATH 砍空（没有 ls/grep/make）也必须是绿：原生步只走 stdlib，Windows 同理。

        计数里 skip=4 是 --only 的题中之意（另外四步没选中），不影响退出码。
        """
        rc, out, _ = run_entry("--only", "tools-check", env={"PATH": ""})
        self.assertEqual(rc, 0, out)
        self.assertEqual(summary_counts(out), {"pass": 1, "fail": 0, "skip": 4})

    def test_unknown_step_name_exits_2(self) -> None:
        rc, out, err = run_entry("--only", "no-such-step")
        self.assertEqual(rc, 2)
        self.assertIn("未知步名", err, "迭代11：错误一律走 stderr，stdout 留空")
        self.assertEqual(out, "")

    def test_list_names_the_five_ci_steps_in_order(self) -> None:
        rc, out, _ = run_entry("--list")
        self.assertEqual(rc, 0)
        names = [ln for ln in out.splitlines() if ln.strip()]
        self.assertEqual(names, CI_STEPS)
        for name in names:  # 迭代11：一行一个步名、无装饰（步名即 --only 的参数）
            self.assertRegex(name, r"^[a-z0-9_-]+$")
        rc_help, help_out, _ = run_entry("--help")
        self.assertEqual(rc_help, 0)
        for token in ("check_claims.py", "gen_quality_baseline.py", "--only " + ",".join(names)):
            self.assertIn(token, help_out, "步 → 命令 的对照表必须在 --help 里")

    def test_help_and_readme_state_the_same_contract(self) -> None:
        """契约写进 --help 与 README 才算数：只写在代码里，用的人照样按老口径理解。"""
        rc, out, _ = run_entry("--help")
        self.assertEqual(rc, 0)
        help_tokens = ("pass/fail/skip", "partial=true", "只由 fail 决定")
        readme_tokens = ("partial", "非法 status", "只由 fail 决定")
        for token in help_tokens:
            self.assertIn(token, out.replace("\n", " "), f"--help 少了契约措辞：{token}")
        # README 里带反引号/加粗排版（`fail`），比对前先剥掉，否则等于在比格式而不是比内容
        readme = README.read_text(encoding="utf-8").replace("`", "").replace("**", "")
        for token in readme_tokens:
            self.assertIn(token, readme, f"README 少了契约措辞：{token}")


class ContractMutationTest(unittest.TestCase):
    """契约的变异用例：把合法写法改坏，谓词必须报出问题。不报 = 这条契约没有执法者。"""

    def test_mutation_uppercase_status_is_rejected(self) -> None:
        """变异①：把 pass 写成 PASS ⇒ 入口必须非 0，且 stderr 明确报「非法 status」。"""
        rc, out, _ = run_entry("--json", "--only", "deps-check")
        self.assertEqual(rc, 0, out)  # 正对照：未变异的入口是绿的
        entry, tree = mutate_entry(
            self, {'STATUS_PASS, STATUS_FAIL, STATUS_SKIP = VALID_STATUSES':
                   'STATUS_PASS, STATUS_FAIL, STATUS_SKIP = "PASS", "fail", "skip"'})
        proc = run_script(entry, tree, "--json", "--only", "deps-check")
        self.assertNotEqual(proc.returncode, 0, "大写 status 被当合法值放行了")
        self.assertIn("非法 status", proc.stderr, "非 0 但没说清为什么——报错要指名「非法 status」")
        self.assertEqual(proc.stdout.strip(), "", "非法 status 时不该再吐一份看着正常的 JSON")

    def test_mutation_unselected_marked_pass_is_caught(self) -> None:
        """变异②：未选中项记成 pass（等于把没跑的步算通过）⇒ 谓词必须报出来。"""
        rc, out, _ = run_entry("--json", "--only", "deps-check")
        self.assertEqual(rc, 0, out)
        self.assertEqual(contract_violations(json.loads(out), {"deps-check"}), [])  # 正对照：谓词干净
        entry, tree = mutate_entry(
            self, {'"status": STATUS_SKIP, "detail": f"{UNSELECTED}': '"status": STATUS_PASS, "detail": f"{UNSELECTED}'})
        proc = run_script(entry, tree, "--json", "--only", "deps-check")
        problems = contract_violations(json.loads(proc.stdout), {"deps-check"})
        self.assertTrue(any("未选中项" in item and "pass" in item for item in problems),
                        f"未选中项被记成 pass，谓词却没报出来：{problems}")

    def test_mutation_skip_affects_rc_is_caught(self) -> None:
        """变异③：让 --only 的 skip 也计入退出码 ⇒ 谓词必须报「没有 fail 却 rc≠0」。"""
        rc, out, _ = run_entry("--json", "--only", "deps-check")
        self.assertEqual(rc, 0, out)
        self.assertEqual(contract_violations(json.loads(out), {"deps-check"}), [])
        entry, tree = mutate_entry(
            self, {'return 1 if summary["skip"] - unselected > 0 else 0': 'return 1 if summary["skip"] else 0'})
        proc = run_script(entry, tree, "--json", "--only", "deps-check")
        blob = json.loads(proc.stdout)
        self.assertNotEqual(proc.returncode, 0, "变异没生效：--only 的 skip 本该被判成非 0")
        problems = contract_violations(blob, {"deps-check"})
        self.assertTrue(any("rc≠0" in item for item in problems),
                        f"--only 的 skip 被判成红，谓词却没报出来：{problems}")
        self.assertEqual(blob["rc"], proc.returncode, "JSON 里的 rc 与进程退出码不一致")


if __name__ == "__main__":
    unittest.main()
