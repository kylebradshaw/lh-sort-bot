"""Child-process side of the sandbox. Runs ONE bot against ONE array.

This file is executed as a script in a fresh interpreter (`python -I -S`), so it
must be self-contained: standard library only, no imports from the app.

    harness.py <bot.py> <input.bin> <output.bin> <report.json> <max_reps> <budget_s> <mode>

mode "time":  call sort() on a fresh copy up to max_reps times (while the soft
              budget lasts) and report each duration.
mode "trace": call sort() once on an instrumented list and report operation
              counts plus an event log a UI can replay.

The parent never trusts this process: it re-checks the output against its own
answer key. The report is only used for timings and error messages.
"""

import gc
import json
import sys
import time
import traceback
from array import array

MAX_EVENTS = 60_000


def load_sort(path):
    with open(path, encoding="utf-8") as fh:
        source = fh.read()
    namespace = {"__name__": "bot", "__file__": "bot.py"}
    exec(compile(source, "bot.py", "exec"), namespace)
    fn = namespace.get("sort")
    if not callable(fn):
        raise TypeError("bot must define a top-level function `sort(arr)`")
    return fn


def as_int_array(result, fallback):
    """Accept a returned sequence, or None for bots that sort in place."""
    if result is None:
        result = fallback
    if isinstance(result, array):
        result = result.tolist()
    if not isinstance(result, (list, tuple)):
        raise TypeError(f"sort() must return a list (or sort in place), got {type(result).__name__}")
    for item in result:
        if isinstance(item, bool) or not isinstance(item, int):
            raise TypeError(f"sort() output contains a non-integer: {item!r}")
    return array("q", [int(x) for x in result])


def peak_memory_kb():
    """Peak resident memory of this process. On Linux, ru_maxrss can include the
    parent's footprint from before exec, so prefer the kernel's per-process mark."""
    try:
        with open("/proc/self/status") as fh:
            for line in fh:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1])
    except OSError:
        pass
    try:
        import resource

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except Exception:  # noqa: BLE001 - not available on Windows
        return None


# ---- trace mode -----------------------------------------------------------
class Counter:
    def __init__(self):
        self.comparisons = self.reads = self.writes = 0
        self.events = []
        self.truncated = False

    def event(self, *ev):
        if len(self.events) < MAX_EVENTS:
            self.events.append(ev)
        else:
            self.truncated = True


def make_instruments(counter):
    class TracedInt(int):
        """An int that counts how often it is compared."""

        __slots__ = ()
        __hash__ = int.__hash__

        def __lt__(self, other):
            counter.comparisons += 1
            return int.__lt__(self, other)

        def __le__(self, other):
            counter.comparisons += 1
            return int.__le__(self, other)

        def __gt__(self, other):
            counter.comparisons += 1
            return int.__gt__(self, other)

        def __ge__(self, other):
            counter.comparisons += 1
            return int.__ge__(self, other)

        def __eq__(self, other):
            counter.comparisons += 1
            return int.__eq__(self, other)

        def __ne__(self, other):
            counter.comparisons += 1
            return int.__ne__(self, other)

    class TracedList(list):
        """A list that logs indexed reads and writes (the 'robot arm' moves)."""

        def __getitem__(self, key):
            if isinstance(key, slice):
                return list.__getitem__(self, key)
            counter.reads += 1
            counter.event(0, key if key >= 0 else key + len(self))
            return list.__getitem__(self, key)

        def __setitem__(self, key, value):
            if isinstance(key, slice):
                start = key.indices(len(self))[0]
                value = list(value)
                list.__setitem__(self, key, value)
                if key.step in (None, 1):
                    for offset, item in enumerate(value):
                        counter.writes += 1
                        counter.event(1, start + offset, int(item))
                return
            counter.writes += 1
            counter.event(1, key if key >= 0 else key + len(self), int(value))
            list.__setitem__(self, key, value)

    return TracedInt, TracedList


def main():
    bot_path, input_path, output_path, report_path, max_reps, budget_s, mode = sys.argv[1:8]
    max_reps, budget_s = int(max_reps), float(budget_s)
    report = {"ok": False}
    clock = time.perf_counter_ns  # bound before any bot code runs
    try:
        base = array("q")
        with open(input_path, "rb") as fh:
            base.frombytes(fh.read())
        base = base.tolist()
        sort = load_sort(bot_path)

        if mode == "trace":
            counter = Counter()
            TracedInt, TracedList = make_instruments(counter)
            data = TracedList(TracedInt(x) for x in base)
            result = sort(data)
            out = as_int_array(result, data)
            report.update(
                comparisons=counter.comparisons,
                reads=counter.reads,
                writes=counter.writes,
                events=counter.events,
                truncated=counter.truncated,
                in_place=result is None or result is data,
            )
        else:
            durations = []
            spent = 0
            out = None
            while len(durations) < max_reps and (not durations or spent < budget_s * 1e9):
                data = list(base)
                gc.collect()
                start = clock()
                result = sort(data)
                elapsed = clock() - start
                durations.append(elapsed)
                spent += elapsed
                out = as_int_array(result, data)
            report["durations_ns"] = durations

        with open(output_path, "wb") as fh:
            out.tofile(fh)
        report["ok"] = True
    except MemoryError:
        report.update(error_type="MemoryError", error="bot exceeded the memory limit")
    except RecursionError as exc:
        report.update(error_type="RecursionError", error=str(exc))
    except BaseException as exc:  # noqa: BLE001 - includes SystemExit from bots
        lines = traceback.format_exception(type(exc), exc, exc.__traceback__)
        bot_frames = [ln for ln in lines if 'File "bot.py"' in ln]
        report.update(
            error_type=type(exc).__name__,
            error=str(exc)[:500],
            where=bot_frames[-1].strip()[:300] if bot_frames else None,
        )
    report["peak_kb"] = peak_memory_kb()
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh)


if __name__ == "__main__":
    main()
