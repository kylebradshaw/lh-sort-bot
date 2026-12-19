"""What a bot is allowed to be: a sorting subset of Python.

Bot source is checked against four allowlists before it is ever executed:

    syntax      functions, loops, conditions, arithmetic, lists, comprehensions...
    imports     a handful of algorithm modules (random, heapq, bisect, ...)
    builtins    len, range, min, max, sorted, ...   (no open, eval, getattr, ...)
    attributes  append, pop, heappush, randint, ... (never a name starting with _)

Anything not listed is rejected, with the line number. Because these are
allowlists, a new Python feature or an escape trick nobody thought of is
rejected by default instead of allowed by default.

The same check runs twice: in the API when a bot is submitted (a friendly 422),
and in the sandbox process just before the code runs (nothing unchecked ever
executes). This module is standard-library only so the sandbox can import it.
"""

import ast

ALLOWED_IMPORTS = ("bisect", "collections", "heapq", "itertools", "math", "random")

ALLOWED_BUILTINS = (
    "abs", "all", "any", "bool", "dict", "divmod", "enumerate", "filter", "float", "int",
    "isinstance", "iter", "len", "list", "map", "max", "min", "next", "pow", "print", "range",
    "reversed", "round", "set", "slice", "sorted", "str", "sum", "tuple", "zip",
)  # fmt: skip

ALLOWED_ATTRIBUTES = frozenset(
    # list, dict, set, int
    "append extend pop insert remove reverse sort copy clear index count "
    "get items keys values setdefault update add discard bit_length "
    # collections
    "deque Counter defaultdict popleft appendleft extendleft rotate elements most_common "
    # heapq and bisect
    "heappush heappop heapify heapreplace heappushpop merge nsmallest nlargest "
    "bisect bisect_left bisect_right insort insort_left insort_right "
    # itertools
    "chain from_iterable islice accumulate repeat groupby zip_longest "
    # math and random
    "log log2 floor ceil sqrt isqrt inf "
    "random randint randrange choice shuffle sample seed".split()
)

_ALLOWED_NODES = (
    ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.Lambda,
    ast.Assign, ast.AugAssign, ast.AnnAssign, ast.NamedExpr, ast.Delete, ast.Nonlocal,
    ast.For, ast.While, ast.If, ast.IfExp, ast.Break, ast.Continue, ast.Pass, ast.Expr,
    ast.BoolOp, ast.BinOp, ast.UnaryOp, ast.Compare, ast.Call, ast.keyword, ast.Starred,
    ast.Name, ast.Constant, ast.Attribute, ast.Subscript, ast.Slice,
    ast.List, ast.Tuple, ast.Set, ast.Dict,
    ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.comprehension,
    ast.Import, ast.ImportFrom, ast.alias,
    ast.expr_context, ast.boolop, ast.operator, ast.unaryop, ast.cmpop,
)  # fmt: skip

_FRIENDLY = {
    "ClassDef": "classes", "Try": "try/except", "TryStar": "try/except", "ExceptHandler": "try/except",
    "Raise": "raise", "With": "with blocks", "Global": "global", "Assert": "assert",
    "Yield": "generators (yield)", "YieldFrom": "generators (yield)",
    "JoinedStr": "f-strings", "FormattedValue": "f-strings",
    "AsyncFunctionDef": "async code", "Await": "async code", "Match": "match statements",
}  # fmt: skip
_MAX_PROBLEMS = 10


def check_source(source):
    """Return a list of problems, each a string like "line 3: ...". Empty means the bot is allowed."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f"line {exc.lineno}: not valid Python: {exc.msg}"]
    except (ValueError, RecursionError) as exc:  # null bytes, absurd nesting
        return [f"not valid Python: {exc}"]

    problems = []  # (line, message)

    def reject(node, what):
        problems.append((getattr(node, "lineno", 0), what))

    defined = _names_defined_in(tree)
    allowed_imports = ", ".join(ALLOWED_IMPORTS)
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            kind = type(node).__name__
            reject(node, f"{_FRIENDLY.get(kind, kind)} are not allowed in a bot")
        elif isinstance(node, ast.FunctionDef):
            if node.decorator_list:
                reject(node, "decorators are not allowed in a bot")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in ALLOWED_IMPORTS:
                    reject(node, f"import of `{alias.name}` is not allowed (allowed: {allowed_imports})")
        elif isinstance(node, ast.ImportFrom):
            if node.level or node.module not in ALLOWED_IMPORTS:
                reject(node, f"import from `{'.' * node.level}{node.module or ''}` is not allowed (allowed: {allowed_imports})")
            else:
                for alias in node.names:
                    if alias.name not in ALLOWED_ATTRIBUTES:
                        reject(node, f"`{alias.name}` may not be imported from `{node.module}`")
        elif isinstance(node, ast.Attribute):
            if node.attr not in ALLOWED_ATTRIBUTES:
                reject(node, f"attribute `.{node.attr}` is not allowed")
            elif not isinstance(node.ctx, ast.Load):
                # No `random.randint = ...`: a bot cannot plant state on shared objects.
                reject(node, f"assigning to or deleting `.{node.attr}` is not allowed")
        elif isinstance(node, ast.Name):
            if node.id not in defined and node.id not in ALLOWED_BUILTINS:
                reject(node, f"`{node.id}` is not defined in the bot and is not an allowed builtin")
        elif isinstance(node, ast.Constant):
            if not isinstance(node.value, (int, float, str, bool, type(None))):
                reject(node, f"{type(node.value).__name__} literals are not allowed")

    for name in sorted(defined):
        if name.startswith("_") and name != "_":
            reject(None, f"names may not start with an underscore: `{name}`")

    sorts = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "sort"]
    if not sorts:
        reject(None, "the bot must define a top-level function `def sort(arr)`")
    elif not sorts[-1].args.args and not sorts[-1].args.vararg:
        reject(sorts[-1], "`sort` must accept the array as its first argument")

    unique = sorted(set(problems))
    messages = [f"line {line}: {what}" if line else what for line, what in unique]
    if len(messages) > _MAX_PROBLEMS:
        messages = messages[:_MAX_PROBLEMS] + [f"... and {len(unique) - _MAX_PROBLEMS} more"]
    return messages


def _names_defined_in(tree):
    """Every name the bot itself binds: functions, parameters, assignments, loop variables, imports."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            names.add(node.name)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(alias.asname or alias.name for alias in node.names)
    return names


def restricted_builtins():
    """The only builtins a bot sees at run time, plus an import hook limited to ALLOWED_IMPORTS."""
    import builtins

    def limited_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level or name not in ALLOWED_IMPORTS:
            raise ImportError(f"import of `{name}` is not allowed")
        return builtins.__import__(name, globals, locals, fromlist, level)

    allowed = {name: getattr(builtins, name) for name in ALLOWED_BUILTINS}
    allowed["__import__"] = limited_import
    return allowed
