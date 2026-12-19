"""Parent-process side of the sandbox: launch, limit, and *verify*.

Isolation here is defence in depth for a take-home, not a security boundary:

    separate process    a crash, infinite loop or os._exit() cannot hurt the API
    python -I -S        no site-packages, no user site, no env-var injection
    scrubbed env, cwd   runs in an empty temp dir with an empty environment
    rlimits (POSIX)     CPU seconds, address space, file size, open files
    wall-clock timeout  kills the whole process group

What it does NOT stop: network access and reading world-readable files. In
production this exact interface (files in, files out) would run inside a
container or microVM with no network; see docs/DESIGN.md.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

HARNESS = Path(__file__).with_name("harness.py")


@dataclass
class Outcome:
    status: str  # passed | wrong_output | timeout | error | crashed
    durations_ns: list[int] = field(default_factory=list)
    wall_ms: int = 0
    peak_kb: int | None = None
    detail: str | None = None
    report: dict = field(default_factory=dict)


def _limits(cpu_s: int, memory_mb: int):
    def apply() -> None:  # runs in the child between fork and exec
        import resource

        os.setsid()
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 1))
        mem = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
        resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024 * 1024, 64 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    return apply


def explain_mismatch(got: bytes, expected: bytes) -> str:
    """Say *why* an output is wrong; far more useful to a bot author than 'fail'."""
    from array import array

    a, e = array("q"), array("q")
    a.frombytes(got[: len(got) - len(got) % 8])
    e.frombytes(expected)
    if len(a) != len(e):
        return f"expected {len(e)} elements, got {len(a)}"
    for i in range(len(a) - 1):
        if a[i] > a[i + 1]:
            return f"not sorted: output[{i}]={a[i]} > output[{i + 1}]={a[i + 1]}"
    for i in range(len(a)):
        if a[i] != e[i]:
            return f"sorted, but not a permutation of the input: output[{i}]={a[i]}, expected {e[i]}"
    return "output differs from the expected result"


def run_bot(
    source: str,
    input_path: Path,
    expected_path: Path,
    *,
    timeout_s: float,
    memory_mb: int,
    repetitions: int = 3,
    mode: str = "time",
) -> Outcome:
    with tempfile.TemporaryDirectory(prefix="sortbot-") as tmp:
        work = Path(tmp)
        (work / "bot.py").write_text(source, encoding="utf-8")
        out_path, report_path = work / "output.bin", work / "report.json"
        cmd = [
            sys.executable, "-I", "-S", "-B", str(HARNESS),
            "bot.py", str(input_path), str(out_path), str(report_path),
            str(repetitions), str(min(1.0, timeout_s / 4)), mode,
        ]  # fmt: skip
        posix = os.name == "posix"
        started = time.perf_counter()
        proc = subprocess.Popen(
            cmd,
            cwd=work,
            env={},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            preexec_fn=_limits(int(timeout_s) + 2, memory_mb) if posix else None,
        )
        timed_out = False
        try:
            _, stderr = proc.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            if posix:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            proc.kill()
            _, stderr = proc.communicate()
        wall_ms = int((time.perf_counter() - started) * 1000)

        if timed_out or (posix and proc.returncode == -signal.SIGXCPU):
            return Outcome("timeout", wall_ms=wall_ms, detail=f"exceeded the {timeout_s:g}s limit")

        try:
            report = json.loads(report_path.read_text())
        except (OSError, ValueError):
            tail = stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
            how = f"signal {-proc.returncode}" if proc.returncode < 0 else f"exit code {proc.returncode}"
            return Outcome("crashed", wall_ms=wall_ms, detail=f"bot process died ({how}) {tail[0]}".strip()[:500])

        peak = report.get("peak_kb")
        if not report.get("ok"):
            where = f" [{report['where']}]" if report.get("where") else ""
            return Outcome(
                "error", wall_ms=wall_ms, peak_kb=peak,
                detail=f"{report.get('error_type')}: {report.get('error')}{where}", report=report,
            )  # fmt: skip

        got, expected = out_path.read_bytes(), expected_path.read_bytes()
        if got != expected:
            return Outcome("wrong_output", wall_ms=wall_ms, peak_kb=peak, detail=explain_mismatch(got, expected), report=report)
        return Outcome("passed", report.get("durations_ns", []), wall_ms, peak, report=report)
