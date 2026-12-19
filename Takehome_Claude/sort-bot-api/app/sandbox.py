"""Parent-process side of the sandbox: launch, limit, and verify.

`run_case` runs one bot on one test case in a separate Python process and
returns an Outcome. It never raises for anything the bot does: a slow, broken
or hostile bot is a *result* (timeout, crashed, ...), not an exception.

What isolates the bot:
    separate process    a crash, infinite loop or os._exit() cannot hurt the API
    python -I -S        isolated mode, no site-packages: bots are stdlib-only
    empty cwd and env   runs in a throwaway temp directory with no environment
    rlimits             CPU seconds, memory, file size (set by the harness on itself)
    wall-clock timeout  the parent kills the whole process group

What does NOT: this is not a security boundary. The bot can still open sockets
and read world-readable files. In production the same command would run inside
a container or microVM with no network. See docs/DESIGN.md.
"""

from __future__ import annotations

import json
import os
import signal
import statistics
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .cases import Case

HARNESS = Path(__file__).with_name("harness.py")
STARTUP_GRACE_S = 2.0  # interpreter start + input parsing, which are not the bot's fault


@dataclass
class Outcome:
    status: str  # passed | wrong_output | timeout | crashed | memory_exceeded
    time_ms: float | None = None  # median of times_ms; None unless passed
    times_ms: list[float] = field(default_factory=list)
    error: str | None = None
    output: list[int] | None = field(default=None, repr=False)  # what sort() returned, right or wrong


def run_case(source: str, case: Case, *, repeats: int, timeout_ms: int, memory_mb: int) -> Outcome:
    timeout_s = timeout_ms / 1000
    with tempfile.TemporaryDirectory(prefix="sortbot-") as workdir:
        Path(workdir, "bot.py").write_text(source, encoding="utf-8")
        report_path = Path(workdir, "report.json")
        command = [
            sys.executable, "-I", "-S", "-B", str(HARNESS),
            "bot.py", "report.json", str(repeats), str(timeout_s), str(memory_mb),
        ]  # fmt: skip
        process = subprocess.Popen(
            command,
            cwd=workdir,
            env={},
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,  # a bot may print; nobody is listening
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # own process group, so we can kill any children too
        )
        try:
            process.communicate(case.raw.encode("ascii"), timeout=timeout_s + STARTUP_GRACE_S)
        except subprocess.TimeoutExpired:
            _kill(process)
            return Outcome("timeout", error=f"exceeded {timeout_ms} ms")

        if process.returncode == -getattr(signal, "SIGXCPU", 0):
            return Outcome("timeout", error=f"exceeded {timeout_ms} ms of CPU time")
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # The process died without writing a report: os._exit(), a segfault, the OOM killer...
            return Outcome("crashed", error=f"bot process died (exit code {process.returncode})")

    if not report["ok"]:
        return Outcome(report["kind"], error=report["message"])

    problem = explain_mismatch(report["output"], case.expected)
    if problem:
        return Outcome("wrong_output", error=problem, output=report["output"])
    times_ms = [round(ns / 1e6, 4) for ns in report["times_ns"]]
    return Outcome("passed", time_ms=round(statistics.median(times_ms), 4), times_ms=times_ms, output=report["output"])


def explain_mismatch(output: list[int], expected: list[int]) -> str | None:
    """Return None if the output is correct, otherwise say *why* it is wrong."""
    if output == expected:
        return None
    if len(output) != len(expected):
        return f"expected {len(expected)} elements, got {len(output)}"
    for i in range(len(output) - 1):
        if output[i] > output[i + 1]:
            return f"not sorted: output[{i}]={output[i]} is greater than output[{i + 1}]={output[i + 1]}"
    i = next(i for i in range(len(output)) if output[i] != expected[i])
    return f"sorted, but the values changed: output[{i}]={output[i]}, expected {expected[i]}"


def _kill(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, AttributeError):
        process.kill()
    process.communicate()
