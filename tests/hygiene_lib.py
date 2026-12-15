"""仓内「不该出现的东西」扫描器 —— 给 tests/test_repo_hygiene.py 用的、可测的尺子。

为什么单独抽出来：原来整套判据写在 TestCase 方法里，只能对真仓跑一次，
证明不了「词根被改成永不命中时用例会不会红」。抽成函数以后可以喂合成夹具：
先证明尺子有齿（注入即红），再证明尺子钝了的时候用例自己会 FAILED。
"""

import ast
import re
from pathlib import Path

# 生成物/依赖目录不是「仓的内容」，扫它们只会引入噪声
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules",
             ".mypy_cache", ".pytest_cache"}
# 真二进制（图片字体压缩包）不扫文本
SKIP_SUFFIX = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2",
               ".pdf", ".zip", ".gz", ".tar"}
# 字节码按字节扫：CPython 会把常量字面量折进 .pyc，源码干净不代表字节码干净
BINARY_SUFFIX = {".pyc", ".pyo"}
# 口径（评审 R2 指出的自相矛盾，二选一取「换更强的保证」）：__pycache__ 在 SKIP_DIRS 里 ⇒ 生成目录下的
# .pyc 不扫——那正是解释器为本仓源码刚编出来的字节码，扫它等于让尺子把自己判红。取而代之的保证是
# tracked_bytecode()：**被 git 跟踪的 .pyc/.pyo 必须为 0**。这条比「扫已 commit 的 .pyc」更严，也没有
# 「.pyc 正好躺在 __pycache__ 里就漏掉」的口子（由 test_repo_hygiene 对真仓机械判定）。
BYTECODE_SUFFIX = (".pyc", ".pyo")
# 唯一豁免：出处说明必须点名上游
PROVENANCE_DOCS = {"tools/NOTICE.md"}


def private_tokens(notice_path=None) -> list:
    """从出处说明里读回被保护的上游名（本仓唯一允许点名一次的地方）。

    为什么不在源码里拼字符串：可折叠的拼接会被 reconstructable_hits() 判红，
    所以尺子自己的弹药也只从文件读——读文件折不出常量，不会自伤，也不会自欺。
    """
    path = Path(notice_path) if notice_path else Path(__file__).resolve().parents[1] / "tools" / "NOTICE.md"
    if not path.is_file():
        return []
    # 形如「ABC_小写后缀」的上游目录名；正则里不带那个词根本身，避免尺子扫到自己
    text = path.read_bytes().decode("utf-8", errors="replace")
    return sorted(set(re.findall(r"\b[A-Z]{3}_[a-z][a-z0-9_]{2,}\b", text)))


def _patterns() -> tuple:
    """(编译好的正则, 人话说明, 是否属于出处说明豁免类, 是否参与「拼接还原」折叠检测)。"""
    pats = [
        (re.compile(r"/home/(?!USER\b)[A-Za-z0-9_][A-Za-z0-9_.\-]*"),
         "本机绝对路径 /home/<用户>", False, True),
        (re.compile(r"/Users/[A-Za-z0-9_.\-]+"),
         "本机绝对路径 /Users/<用户>", False, True),
        # 写法类口径（不是私有值）：只做文本扫描，不进折叠检测——否则夹具源码本身会被判红
        (re.compile(r"os\.path\.expand" + r"user\("),
         "os.path.expanduser（换成 %USERPROFILE% 或参数化）", False, False),
    ]
    for token in private_tokens():
        pats.append((re.compile(re.escape(token)),
                     "工作区私有名字（只允许在出处说明里出现一次）", True, True))
    return tuple(pats)


PATTERNS = _patterns()


def tracked_bytecode(paths) -> list:
    """从 `git ls-files` 的路径集合里挑出被跟踪的字节码；空列表 = 干净。"""
    return sorted(str(p) for p in paths
                  if str(p).lower().endswith(BYTECODE_SUFFIX))


def iter_files(root):
    root = Path(root)
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts) or not path.is_file():
            continue
        if path.suffix.lower() in SKIP_SUFFIX:
            continue
        yield path


def _read_text(path: Path) -> str:
    """字节码也当文本读（latin-1 逐字节一一对应，ASCII 词根照样命中）。"""
    if path.suffix.lower() in BINARY_SUFFIX:
        return path.read_bytes().decode("latin-1", errors="replace")
    return path.read_text(encoding="utf-8", errors="replace")


def _fold(node, env):
    """把能在编译期定值的字符串表达式折出来；折不动返回 None（读文件/环境变量/方法调用都折不动）。"""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.Name):
        return env.get(node.id)
    if isinstance(node, ast.Tuple):  # 只用于 `%` 的右值（"%s%s" % (a, b)）
        vals = [_fold(el, env) for el in node.elts]
        return tuple(vals) if all(v is not None for v in vals) else None
    if isinstance(node, ast.BinOp):
        left = _fold(node.left, env)
        if left is None:
            return None
        right = _fold(node.right, env)
        if isinstance(node.op, ast.Add) and right is not None:
            return left + right
        if isinstance(node.op, ast.Mod) and right is not None:
            try:
                return left % right
            except (TypeError, ValueError, KeyError, IndexError):
                return None
        return None
    if isinstance(node, ast.JoinedStr):
        parts = []
        for chunk in node.values:
            inner = _fold(chunk.value if isinstance(chunk, ast.FormattedValue) else chunk, env)
            if inner is None:
                return None
            parts.append(inner)
        return "".join(parts)
    if isinstance(node, ast.Call):
        fn = node.func
        if (isinstance(fn, ast.Attribute) and fn.attr == "join" and len(node.args) == 1
                and isinstance(node.args[0], (ast.List, ast.Tuple, ast.Set))):
            sep = _fold(fn.value, env)
            if sep is None:
                return None
            vals = [_fold(el, env) for el in node.args[0].elts]
            if all(v is not None for v in vals):
                return sep.join(vals)
    return None


def _folded_strings(tree):
    """按作用域折叠字符串常量，逐条产出 (行号, 值)；函数/类体各自进新作用域（继承外层常量）。"""
    out = []

    def visit(stmts, env):
        for st in stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                visit(st.body, dict(env))
                continue
            for node in ast.walk(st):
                val = _fold(node, env)
                if isinstance(val, str) and val:
                    out.append((getattr(node, "lineno", 0), val))
            for node in ast.walk(st):  # 赋值收进作用域，供后续语句折叠用
                if (isinstance(node, ast.Assign) and len(node.targets) == 1
                        and isinstance(node.targets[0], ast.Name)):
                    val = _fold(node.value, env)
                    if val is not None:
                        env[node.targets[0].id] = val

    visit(tree.body, {})
    return out


def reconstructable_hits(root, patterns=None) -> list:
    """AST 扫「运行时可还原」：把 `+` / `"".join` / f-string / `%` 折出来，再拿值类判据过一遍。

    口径：源码里不留可折叠片段。读文件、环境变量、方法调用（replace/format/exec）折不出来，
    所以覆盖不到——这条尺子防的是「手滑把私有值拆成字面量」，不是加密。
    """
    root = Path(root)
    checks = [pat for pat in (PATTERNS if patterns is None else patterns) if pat[3]]
    hits: list = []
    for path in iter_files(root):
        if path.suffix.lower() != ".py":
            continue
        rel = path.relative_to(root).as_posix()
        try:
            tree = ast.parse(_read_text(path))
        except SyntaxError as exc:
            hits.append(f"{rel}: 语法错，拼接还原检测跑不了（fail-closed 判红）：{exc.msg}")
            continue
        for lineno, value in _folded_strings(tree):
            for rx, why, _, _ in checks:
                if rx.search(value):
                    hits.append(f"{rel}:{lineno} 运行时可还原「{why}」")
                    break
    return hits


def scan_hits(root, patterns=None) -> list:
    """返回命中明细（空 = 干净）。patterns 可注入，方便证明尺子有齿/会钝。"""
    root = Path(root)
    hits: list = []
    for path in iter_files(root):
        rel = path.relative_to(root).as_posix()
        text = _read_text(path)
        for rx, why, doc_ok, _fold_ok in (PATTERNS if patterns is None else patterns):
            found = list(rx.finditer(text))
            if not found:
                continue
            if doc_ok and rel in PROVENANCE_DOCS and len(found) == 1:
                continue  # 出处说明点名一次是义务，不是泄露
            if doc_ok and rel in PROVENANCE_DOCS:
                hits.append(f"{rel}: 该词根出现 {len(found)} 次（出处说明只允许 1 次）")
                continue
            for match in found:
                lineno = text.count("\n", 0, match.start()) + 1
                hits.append(f"{rel}:{lineno} 含「{why}」")
    return hits
