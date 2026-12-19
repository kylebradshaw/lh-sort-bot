"""The code policy: sorting algorithms are allowed, everything else is rejected before it runs."""

from pathlib import Path

import pytest

from app import policy

BUILTIN_BOTS = sorted((Path(__file__).resolve().parent.parent / "app" / "builtin_bots").glob("*.py"))

ALLOWED = {
    "type hints and helpers": (
        "def swap(arr: list[int], i: int, j: int) -> None:\n    arr[i], arr[j] = arr[j], arr[i]\n"
        "def sort(arr: list[int]) -> list[int]:\n"
        "    for i in range(len(arr)):\n"
        "        for j in range(len(arr) - 1 - i):\n"
        "            if arr[j] > arr[j + 1]:\n                swap(arr, j, j + 1)\n"
        "    return arr\n"
    ),
    "heapq": "import heapq\ndef sort(arr):\n    heapq.heapify(arr)\n    return [heapq.heappop(arr) for _ in range(len(arr))]\n",
    "from-import and bisect": "from bisect import insort\ndef sort(arr):\n    out = []\n    for x in arr:\n        insort(out, x)\n    return out\n",
    "deque, lambda, key": "from collections import deque\ndef sort(arr):\n    q = deque(arr)\n    q.rotate(1)\n    return sorted(q, key=lambda x: x)\n",
    "counter": "from collections import Counter\ndef sort(arr):\n    c = Counter(arr)\n    return [v for v in sorted(c) for _ in range(c[v])]\n",
    "nested function, nonlocal, walrus": (
        "def sort(arr):\n    calls = 0\n    def bump():\n        nonlocal calls\n        calls += 1\n"
        "    while (n := len(arr)) < 0:\n        bump()\n    return sorted(arr)\n"
    ),
}

REJECTED = {
    # what an attacker would try, and the reason we expect to see
    "import os": ("import os\ndef sort(arr):\n    os.system('id')\n    return arr\n", "import of `os` is not allowed"),
    "import under an alias": ("import subprocess as random\ndef sort(arr):\n    return arr\n", "import of `subprocess`"),
    "submodule import": ("import collections.abc\ndef sort(arr):\n    return arr\n", "import of `collections.abc`"),
    "relative import": ("from . import secrets\ndef sort(arr):\n    return arr\n", "import from `.` is not allowed"),
    "star import": ("from random import *\ndef sort(arr):\n    return arr\n", "`*` may not be imported"),
    "private module member": ("import random\ndef sort(arr):\n    random._os.system('id')\n    return arr\n", "attribute `._os`"),
    "private from-import": ("from random import _os\ndef sort(arr):\n    return arr\n", "`_os` may not be imported"),
    "open": ("def sort(arr):\n    open('/etc/passwd')\n    return arr\n", "`open` is not defined"),
    "eval": ("def sort(arr):\n    return eval('sorted(arr)')\n", "`eval` is not defined"),
    "exec": ("def sort(arr):\n    exec('import os')\n    return arr\n", "`exec` is not defined"),
    "__import__": ("def sort(arr):\n    __import__('os')\n    return arr\n", "`__import__` is not defined"),
    "getattr": ("def sort(arr):\n    return getattr(arr, '__class__')\n", "`getattr` is not defined"),
    "__builtins__": ("def sort(arr):\n    return __builtins__['open']\n", "`__builtins__` is not defined"),
    "class hierarchy walk": ("def sort(arr):\n    return arr.__class__.__mro__[1].__subclasses__()\n", "attribute `.__class__`"),
    "function globals": ("def sort(arr):\n    return sort.__globals__\n", "attribute `.__globals__`"),
    "generator frame walk": ("def sort(arr):\n    g = (g.gi_frame.f_back.f_globals for _ in [1])\n    return next(g)\n", "attribute `.gi_frame`"),
    "format-string attribute access": ("def sort(arr):\n    return '{0.__class__}'.format(arr)\n", "attribute `.format`"),
    "f-string": ("def sort(arr):\n    return f'{arr.__class__}'\n", "f-strings are not allowed"),
    "class definition": ("class Evil:\n    pass\ndef sort(arr):\n    return arr\n", "classes are not allowed"),
    "try/except": ("def sort(arr):\n    try:\n        pass\n    except Exception as e:\n        pass\n    return arr\n", "try/except are not allowed"),
    "with": ("def sort(arr):\n    with arr:\n        pass\n", "with blocks are not allowed"),
    "decorator": ("@print\ndef sort(arr):\n    return arr\n", "decorators are not allowed"),
    "underscore name": ("def sort(arr):\n    __import__ = 1\n    return arr\n", "names may not start with an underscore"),
    "patching a shared module": ("import random\ndef sort(arr):\n    random.seed = arr\n    return arr\n", "assigning to or deleting `.seed`"),
    "bytes literal": ("def sort(arr):\n    x = b'\\x00'\n    return arr\n", "bytes literals are not allowed"),
    "no sort function": ("def helper(arr):\n    return arr\n", "must define a top-level function"),
    "sort without a parameter": ("def sort():\n    return []\n", "must accept the array"),
    "syntax error": ("def sort(arr:\n", "not valid Python"),
}


@pytest.mark.parametrize("path", BUILTIN_BOTS, ids=lambda path: path.stem)
def test_every_builtin_bot_is_allowed(path):
    assert policy.check_source(path.read_text()) == []


@pytest.mark.parametrize("source", ALLOWED.values(), ids=ALLOWED.keys())
def test_ordinary_sorting_code_is_allowed(source):
    assert policy.check_source(source) == []


@pytest.mark.parametrize("source, reason", REJECTED.values(), ids=REJECTED.keys())
def test_everything_else_is_rejected_with_a_reason(source, reason):
    problems = policy.check_source(source)
    assert any(reason in problem for problem in problems), problems


def test_problems_carry_line_numbers_in_order():
    problems = policy.check_source("import os\nimport sys\ndef sort(arr):\n    return arr\n")
    assert [problem.split(":")[0] for problem in problems] == ["line 1", "line 2"]


def test_runtime_builtins_are_restricted_too():
    """Belt and braces: even code that slipped past the static check has nothing dangerous to call."""
    namespace = {"__builtins__": policy.restricted_builtins()}
    exec("import heapq\nresult = sorted([3, 1, 2])", namespace)
    assert namespace["result"] == [1, 2, 3]
    with pytest.raises(NameError):
        exec("open('/etc/passwd')", {"__builtins__": policy.restricted_builtins()})
    with pytest.raises(ImportError):
        exec("import os", {"__builtins__": policy.restricted_builtins()})
    with pytest.raises(NameError):  # no __build_class__, so classes cannot be created at all
        exec("class A:\n    pass", {"__builtins__": policy.restricted_builtins()})
