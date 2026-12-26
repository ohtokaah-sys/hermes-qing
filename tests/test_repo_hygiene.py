#!/usr/bin/env python3
"""仓卫生用例：公开仓里不许有任何"本机才有"的痕迹。

为什么有这条：上一版 gen_quality_baseline.py / test_quality_baseline.py 把依赖指向本机组内目录，
本机有那个文件所以 `make ci` 绿，CI（另一台机）没有 → 红。绿只在本机成立 = 假绿。
这里用机械扫描把这类回归钉死：命中即红，并指名文件与行号。

判据只打真路径：形如 /home/<用户名> 的绝对路径（**结尾带不带斜杠都算**）、另一类家目录前缀、
组内目录名、依 $HOME 展开的写入。文档里的 `/home/USER/` 这类脱敏占位符不算命中。

两条尺子，一条都不许钝：
- 文本扫描：命中即红（.pyc 按字节扫，__pycache__ 按设计跳过）；
- 折叠扫描（reconstructable_hits）：**字面量拆开再拼**（`+` / `"".join` / f-string / `%`）
  运行时能还原私有值也算红——源码干净而运行时拼得出来，等于没做脱敏。

扫描本身在 tests/hygiene_lib.py（可喂合成夹具，才能证明尺子有齿、钝了自己会红）；
本文件负责四件事：真仓必须干净（含折叠=0）、夹具注入必须红、正对照必须绿、弹药必须在场。
"""

import os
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

# 夹具样本路径一律用**固定合成路径**，不取运行时 $HOME：
# 早先这里是 `str(Path.home())`——干净 HOME（不在家目录根下，例如用 mktemp 造的 HOME）时
# 样本不再命中判据，三个用例当场假红（E1）。夹具依赖运行环境 = 测试不 hermetic。
# 也不能写成完整字面量、更不能拼字符串：前者被本仓文本扫描判红，后者被折叠扫描判红。
# 所以按段用 pathlib 拼：源码里不出现完整前缀，运行时才还原成样本路径。
HOME_LINUX = str(Path("/") / "home" / "probe")
HOME_MAC = str(Path("/") / "Users" / "probe")
_TOKENS = hz.private_tokens()
PRIVATE = _TOKENS[0] if _TOKENS else "<NOTICE 里没读到上游名>"


def write(root: Path, rel: str, text: str) -> None:
    """写夹具文件：父目录不存在就建，统一 utf-8。"""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def pieces(value: str, size: int = 2) -> list:
    """把值切成短于整词的碎片：每片单独看不构成私有值，只有折起来才还原得出来。"""
    return [value[i:i + size] for i in range(0, len(value), size)]


def as_tuple_literal(items) -> str:
    return "(" + ", ".join('"' + x + '"' for x in items) + ("," if len(items) == 1 else "") + ")"


def isolated_home() -> tempfile.TemporaryDirectory:
    """造一个家目录之外的临时 $HOME（退出即回收）。

    为什么不用运行时 $HOME 当夹具：本机 HOME 下任何真文件都会变成隐式夹具——干净 HOME 下用例当场假红（E1），
    反过来本机绿也不代表别处绿。造不出隔离 HOME 就明说（SkipTest），不许退回真 HOME 凑绿。
    """
    for base in ("/tmp", "/var/tmp"):
        if os.path.isdir(base) and os.access(base, os.W_OK):
            return tempfile.TemporaryDirectory(prefix="probe-home-", dir=base)
    raise unittest.SkipTest("没有可用的 /tmp 或 /var/tmp：造不出家目录之外的 HOME，本用例此刻没牙")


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

    def test_no_reconstructable_private_root(self):
        """真仓折叠扫描必须 0 命中：字面量拆开再拼 = 源码干净、运行时还原，等于没脱敏。"""
        hits = hz.reconstructable_hits(REPO)
        self.assertEqual(hits, [], "运行时可还原的私有值：\n" + "\n".join(hits))

    def test_tools_are_self_contained(self):
        """tools/ 里引用的工具与阈值都在仓内（不存在指向仓外的默认路径）。"""
        for name in ("quality_selfcheck.py", "quality_thresholds.json", "cross_repo_index.json",
                     "gen_quality_baseline.py", "check_claims.py"):
            self.assertTrue((REPO / "tools" / name).is_file(), f"缺 tools/{name}")

    # ---- 尺子自检：注入必须红，正对照必须绿 -------------------------------------

    def test_ruler_is_not_blind(self):
        """各类样本各注入一份，每一类都必须命中；词根被改成永不命中 → 本用例 FAILED。"""
        write(self.root, "a.md", f"跑法：cd {HOME_LINUX}\n")
        write(self.root, "b.py", "P = os.path.expand" + "user('~/x')\n")
        write(self.root, "c.md", f"来源 {PRIVATE}/xq_monitor\n")
        (self.root / "e.pyc").write_bytes(b"\x00" + HOME_MAC.encode() + b"/x\x00")
        got = " ".join(hz.scan_hits(self.root))
        for _, why, _doc_ok, _fold_ok in hz.PATTERNS:
            self.assertIn(why, got, f"这一类样本没被命中：{why}（尺子钝了）")

    def test_private_name_comes_from_codepoint_constant(self):
        """弹药在场（迭代8-R2b-hq）：被保护名来自 hygiene_lib 的码点常量，恰 1 个、非占位。

        另：tools/NOTICE.md 不再点名（旧契约要求"出处说明点名一次"；新契约把唯一定义处移到
        码点常量，NOTICE 只写中性占位）——用真仓扫一遍钉住。
        """
        self.assertEqual(len(_TOKENS), 1, f"码点常量解出的被保护名：{_TOKENS}")
        self.assertNotIn("<", PRIVATE, "PRIVATE 没取到值，下面的用例会「永远绿」")
        notice = (REPO / "tools" / "NOTICE.md").read_text(encoding="utf-8")
        self.assertNotIn(PRIVATE, notice, "NOTICE 又点名了被保护字（新契约：出处行只写中性占位）")

    def test_bare_home_path_without_trailing_slash_is_red(self):
        """裸写 `/home/<用户>`（结尾没斜杠）也必须红——上一版只认带斜杠的写法，裸写就漏。"""
        write(self.root, "docs/run.md", f"cd {HOME_LINUX}\n")
        hits = hz.scan_hits(self.root)
        self.assertEqual(len(hits), 1, hits)
        self.assertIn("docs/run.md:1", hits[0])

    def test_pyc_is_scanned(self):
        """.pyc 按字节扫（常量可能被折进字节码）——只限不在 SKIP_DIRS 生成目录里的 .pyc；
        __pycache__ 下的字节码不扫，改由 test_no_tracked_bytecode 守「tracked .pyc 必须 0」。"""
        (self.root / "tools").mkdir()
        (self.root / "tools" / "stale.pyc").write_bytes(b"\x00\x01" + HOME_LINUX.encode() + b"\x00")
        hits = hz.scan_hits(self.root)
        self.assertTrue(hits, "仓里的 .pyc 没被扫")
        self.assertIn("tools/stale.pyc", hits[0])

    def test_pycache_dir_is_skipped_by_design(self):
        """生成目录里的 .pyc 不扫：那是解释器为本仓源码刚编出来的缓存，扫它等于让尺子判自己红。
        钉住这个口径，免得有人把 __pycache__ 从 SKIP_DIRS 里删掉后以为更严、实际更吵。"""
        (self.root / "tools" / "__pycache__").mkdir(parents=True)
        target = self.root / "tools" / "__pycache__" / "stale.cpython-312.pyc"
        target.write_bytes(b"\x00" + HOME_LINUX.encode() + b"\x00")
        self.assertEqual(hz.scan_hits(self.root), [])

    # ---- 折叠扫描：四种拼接形态各喂一份，折得出来就必须红 ------------------------

    def test_reconstructable_ruler_is_not_blind(self):
        """`+` / `"".join` / f-string / `%` 四种拆法各一份，每一份都必须被抓到。

        碎片按 2 字符切：任何一片单独都不构成私有值（文本扫描看不见），只有折叠才还原得出来——
        所以命中只可能来自折叠扫描，命中不了就说明尺子钝了。
        """
        bits = pieces(PRIVATE)
        tup = as_tuple_literal(bits)
        fstring_body = "".join("{" + '"' + x + '"' + "}" for x in bits)
        write(self.root, "join_case.py", "A = \"\".join(" + tup + ")\n")
        write(self.root, "plus_case.py", "A = " + " + ".join('"' + x + '"' for x in bits) + "\n")
        write(self.root, "fstring_case.py", 'A = f"' + fstring_body + '"\n')
        write(self.root, "percent_case.py",
              'A = "' + "".join(["%s"] * len(bits)) + '" % ' + tup + "\n")
        got = " ".join(hz.reconstructable_hits(self.root))
        for name in ("join_case.py", "plus_case.py", "fstring_case.py", "percent_case.py"):
            self.assertIn(name, got, f"{name} 的拼接还原没被折叠扫描抓到（尺子钝了）\n命中：{got}")

    def test_runtime_read_is_not_reconstructable(self):
        """正对照：从文件读、从环境变量取、方法调用（replace）都折不出常量 ⇒ 不算还原。"""
        write(self.root, "reader.py", "TOK = open('tools/NOTICE.md').read().replace('a', 'b')\n")
        write(self.root, "env.py", "H = os.environ.get('HOME', '')\n")
        self.assertEqual(hz.reconstructable_hits(self.root), [])

    def test_placeholder_folding_stays_green(self):
        """占位符折叠出来还是占位符（/home/USER/...）⇒ 不误红。"""
        write(self.root, "doc.py", 'A = "/home/" + "USER/project"\n')
        self.assertEqual(hz.reconstructable_hits(self.root), [])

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

    # ---- 出处不再豁免（迭代8-R2b-hq 新契约）：任何文件点名被保护字即红 ----------------

    def test_notice_single_mention_is_red_now(self):
        """新契约：唯一出处已移到码点常量 → tools/NOTICE.md 点名一次也判红（旧豁免已取消）。"""
        write(self.root, "tools/NOTICE.md", f"上游：{PRIVATE}/xq_monitor\n")
        hits = hz.scan_hits(self.root)
        self.assertEqual(len(hits), 1, hits)
        self.assertIn("tools/NOTICE.md", hits[0])

    def test_notice_second_mention_is_red(self):
        """两次出现 = 两条命中（不再有「只允许一次」的豁免分支）。"""
        write(self.root, "tools/NOTICE.md", f"上游：{PRIVATE}/xq_monitor\n再次：{PRIVATE}\n")
        hits = hz.scan_hits(self.root)
        self.assertEqual(len(hits), 2, hits)

    def test_provenance_name_outside_notice_is_red(self):
        """README 里写出来就是泄露（口径同旧版）。"""
        write(self.root, "README.md", f"来源 {PRIVATE}/xq_monitor\n")
        hits = hz.scan_hits(self.root)
        self.assertEqual(len(hits), 1, hits)
        self.assertIn("README.md", hits[0])


CLEAN_HOME_ENV = "QING_CLEAN_HOME_DEPTH"
# 干净 HOME 下最该被跑的就是夹具四例（上一版正是这四例里三条假红）。
FIXTURE_CASES = (
    "RepoHygieneTest.test_ruler_is_not_blind",
    "RepoHygieneTest.test_bare_home_path_without_trailing_slash_is_red",
    "RepoHygieneTest.test_pyc_is_scanned",
    "RepoHygieneTest.test_pycache_dir_is_skipped_by_design",
)


class CleanHomeTest(unittest.TestCase):
    """干净 HOME（不在家目录根下）下整套 CI 必须绿——E1 的机械执法者。"""

    def test_ci_entry_is_green_under_clean_home(self):
        """HOME 不在家目录根下时 tools/ci_entry.py（= `make ci` 跑的那一行）必须 RC=0。

        递归防护：子进程里本用例改跑「夹具四例」而不是再整跑一遍——顶层这一跑已经覆盖五步全量，
        子进程再起整跑只会无限套娃、不添一分证据。
        """
        with isolated_home() as home:
            env = dict(os.environ, HOME=home)
            env[CLEAN_HOME_ENV] = "1"
            if os.environ.get(CLEAN_HOME_ENV):
                cmd = [sys.executable, str(Path(__file__).resolve()), *FIXTURE_CASES]
            else:
                cmd = [sys.executable, str(REPO / "tools" / "ci_entry.py")]
            proc = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True, env=env, timeout=600)
        self.assertEqual(
            proc.returncode, 0,
            f"HOME={home} 下跑 {' '.join(cmd[1:])} 非 0（干净 HOME 下测试不 hermetic）：\n"
            f"--- stdout ---\n{proc.stdout[-3000:]}\n--- stderr ---\n{proc.stderr[-2000:]}")


if __name__ == "__main__":
    unittest.main()
