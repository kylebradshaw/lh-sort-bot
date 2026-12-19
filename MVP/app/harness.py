"""Runs one bot on one input. This is the only code that shares a process with bot code.

Usage: python -I harness.py <bot path> <cpu seconds> <memory bytes> <max file bytes> <max processes>
stdin:  one line of comma-separated integers
stdout: "<elapsed ns> <kind> <skipped limits>" on the first line, then the sorted values
        kind is "list", "none" or "other:<type name>"

Standard library only, because -I keeps this file's directory off sys.path.
"""

import importlib.util
import os
import sys
import time

LIMITS = ("RLIMIT_CPU", "RLIMIT_AS", "RLIMIT_FSIZE", "RLIMIT_NPROC")


def set_limits(values: list[int]) -> list[str]:
    """Lower the hard limits. Returns the names of limits this platform refused."""
    skipped = []
    try:
        import resource
    except ImportError:
        return list(LIMITS)
    for name, value in zip(LIMITS, values):
        try:
            kind = getattr(resource, name)
            _, hard = resource.getrlimit(kind)
            if hard != resource.RLIM_INFINITY:
                value = min(value, hard)
            resource.setrlimit(kind, (value, value))
        except (AttributeError, ValueError, OSError):
            skipped.append(name)
    return skipped


def fail(message: str) -> None:
    sys.stderr.write(message + "\n")
    sys.exit(2)


def main() -> None:
    bot_path = sys.argv[1]
    skipped = set_limits([int(arg) for arg in sys.argv[2:6]])

    # Keep a private handle on the real stdout, then point fd 1 at stderr so that
    # print() in bot code cannot corrupt the result.
    result_out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr

    arr = [int(item) for item in sys.stdin.buffer.read().split(b",")]

    spec = importlib.util.spec_from_file_location("bot", bot_path)
    bot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bot)
    sort = getattr(bot, "sort", None)
    if not callable(sort):
        fail("The bot must define a function sort(arr) that returns the sorted list")

    start = time.perf_counter_ns()
    result = sort(arr)
    elapsed = time.perf_counter_ns() - start

    if result is None:
        kind, payload = "none", b""
    elif not isinstance(result, list):
        kind, payload = "other:" + type(result).__name__, b""
    else:
        kind, payload = "list", ",".join(map(str, result)).encode("utf-8", "replace")

    header = f"{elapsed} {kind} {','.join(skipped) or '-'}\n"
    result_out.write(header.encode("utf-8") + payload)
    result_out.close()


if __name__ == "__main__":
    main()
