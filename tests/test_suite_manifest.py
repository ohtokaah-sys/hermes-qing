"""守住「测试文件全集」：`unittest discover -s tests` 实际收集到的测试文件集合，必须恰等于下面写死的清单。

为什么要这道闸：删掉一个测试文件、把用例写进 discover 不命中的文件名（如 `mytest.py`）、
或者留下一个只有注释没有用例的文件——三种情况下 `make ci` 的退出码依旧是 OK，
等于静默掉了一条防线。所以这里不判「有没有红」，判「数得清不清」：
少一个红（防线被删）、多一个也红（先登记再谈），清单本身进 git diff 见人。
"""

import unittest
from pathlib import Path

EXPECTED = frozenset({
    "test_check_claims",
    "test_ci_entry",
    "test_gen_quality_baseline",
    "test_quality_baseline",
    "test_repo_hygiene",
    "test_suite_manifest",
})

TESTS_DIR = Path(__file__).resolve().parent


def collected_modules() -> set:
    """按 discover 的真实行为收集：逐个 TestCase 取 module 名，空文件收集不到 → 自然缺席。"""
    found: set = set()

    def walk(suite) -> None:
        for item in suite:
            if isinstance(item, unittest.TestSuite):
                walk(item)
            else:
                found.add(item.id().split(".")[0])

    walk(unittest.TestLoader().discover(str(TESTS_DIR)))
    return found


class TestSuiteManifest(unittest.TestCase):
    def test_discovered_equals_manifest(self):
        found = collected_modules()
        missing = sorted(EXPECTED - found)
        extra = sorted(found - set(EXPECTED))
        self.assertEqual(
            found, set(EXPECTED),
            f"discover 收集到的测试文件与清单不符 | 清单里有但没收集到：{missing} | "
            f"收集到但清单没登记：{extra}（真新加测试文件就把它写进 EXPECTED）",
        )

    def test_no_unregistered_test_file_on_disk(self):
        on_disk = {p.stem for p in TESTS_DIR.glob("test*.py")}
        self.assertEqual(
            on_disk, set(EXPECTED),
            f"tests/ 下的 test*.py 与清单不符 | 多余（discover 可能收集不到）："
            f"{sorted(on_disk - set(EXPECTED))} | 缺失：{sorted(set(EXPECTED) - on_disk)}",
        )


if __name__ == "__main__":
    unittest.main()
