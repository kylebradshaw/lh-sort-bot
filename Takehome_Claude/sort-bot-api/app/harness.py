"""Child-process side of the sandbox: runs ONE bot against ONE array.

Executed as a script in a fresh interpreter (`python -I -S harness.py ...`), so
it is self-contained: standard library only, plus policy.py which sits next to it.

    harness.py <bot.py> <report.json> <repeats> <timeout_s> <memory_mb>

The array arrives on stdin as comma-separated integers. The result is written
to <report.json>:

    {"ok": true,  "times_ns": [...], "output": [...]}
    {"ok": false, "kind": "crashed" | "timeout" | "memory_exceeded", "message": "..."}

The parent never trusts this process: it checks `output` against its own answer
key. The report is only believed for timings and error messages.
"""

import gc
import json
import os
import sys
import time

# Isolated mode leaves this script's folder off sys.path. Borrow it just long
# enough to import the policy, so a bot can never import anything from the app.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import policy  # noqa: E402

del sys.path[0]


def limit_resources(timeout_s, memory_mb):
    """Cap CPU time, memory and file size for this process, where the OS supports it.

    Linux enforces all of these. macOS does not enforce the memory cap, and
    Windows has no rlimits at all; there the parent's wall-clock timeout is
    still in force.
    """
    try:
        import resource
    except ImportError:
        return
    cpu = int(timeout_s) + 2
    memory = memory_mb * 1024 * 1024
    limits = [
        ("RLIMIT_CPU", (cpu, cpu + 1)),
        ("RLIMIT_AS", (memory, memory)),
        ("RLIMIT_FSIZE", (64 * 1024 * 1024,) * 2),
        ("RLIMIT_CORE", (0, 0)),
    ]
    for name, limit in limits:
        try:
            resource.setrlimit(getattr(resource, name), limit)
        except (AttributeError, ValueError, OSError):
            pass  # this platform will not accept this limit


def load_sort(source):
    """Execute the bot's module body with only the allowed builtins and return its sort()."""
    namespace = {"__name__": "bot", "__builtins__": policy.restricted_builtins()}
    exec(compile(source, "bot.py", "exec"), namespace)
    sort = namespace.get("sort")
    if not callable(sort):
        raise TypeError("bot must define a function `sort(arr)`")
    return sort


def as_int_list(result, data):
    """Accept a returned list, or None from bots that sort the input in place."""
    if result is None:
        result = data
    if not isinstance(result, (list, tuple)):
        raise TypeError(f"sort() must return a list, got {type(result).__name__}")
    for item in result:
        if type(item) is not int:
            raise TypeError(f"sort() output contains a non-integer: {item!r}")
    return list(result)


def measure(source, base, repeats, timeout_s):
    """Time the bot's sort() on a fresh copy of the input, up to `repeats` times.

    Only the sort() call is on the clock. The bot is loaded afresh for every
    repeat, so it cannot remember the answer from the previous one. Repeating
    stops early once half the time budget is used, so a slow-but-correct bot
    gets one honest measurement instead of a timeout caused by our repetitions.
    """
    clock = time.perf_counter_ns
    budget_ns = timeout_s * 1e9
    times, spent, output = [], 0, None
    while len(times) < repeats:
        sort = load_sort(source)
        data = list(base)
        gc.collect()
        gc.disable()  # same choice as the stdlib `timeit`: no GC pauses inside a measurement
        start = clock()
        result = sort(data)
        elapsed = clock() - start
        gc.enable()
        if elapsed > budget_ns:
            return {"ok": False, "kind": "timeout", "message": f"one sort() call took {elapsed / 1e6:.0f} ms"}
        output = as_int_list(result, data)
        times.append(elapsed)
        spent += elapsed
        if spent > budget_ns / 2:
            break
    return {"ok": True, "times_ns": times, "output": output}


def main():
    bot_path, report_path = sys.argv[1], sys.argv[2]
    repeats, timeout_s, memory_mb = int(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5])
    try:
        base = [int(token) for token in sys.stdin.read().split(",")]
        with open(bot_path, encoding="utf-8") as fh:
            source = fh.read()
        problems = policy.check_source(source)
        if problems:  # never reached through the API, which runs the same check on submit
            raise PermissionError("bot code is not allowed: " + "; ".join(problems))
        limit_resources(timeout_s, memory_mb)
        report = measure(source, base, repeats, timeout_s)
    except MemoryError:
        report = {"ok": False, "kind": "memory_exceeded", "message": f"bot needed more than {memory_mb} MB"}
    except BaseException as exc:  # includes SystemExit and KeyboardInterrupt raised by a bot
        report = {"ok": False, "kind": "crashed", "message": f"{type(exc).__name__}: {exc}"[:500]}
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh)


if __name__ == "__main__":
    main()
