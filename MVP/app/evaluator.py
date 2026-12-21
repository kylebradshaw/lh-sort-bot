"""Runs a bot against the cases of the chosen suites, one subprocess per case, one evaluation at a time."""

import logging
import math
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from .config import Settings
from .harness import LIMITS
from .models import STATUSES, CaseResult, Evaluation, SuiteSummary, Summary
from .observability import log_event
from .store import Store
from .suite import Case

HARNESS = Path(__file__).with_name("harness.py")


class EvaluatorBusy(Exception):
    pass


def geometric_mean(ratios: list[float | None]) -> float | None:
    """Geometric mean of the ratios, or None if the list is empty or any ratio is missing."""
    if not ratios or any(ratio is None for ratio in ratios):
        return None
    return round(math.exp(sum(math.log(ratio) for ratio in ratios) / len(ratios)), 3)


def _total_ms(results: list[CaseResult]) -> float | None:
    if not results or any(r.status != "ok" for r in results):
        return None
    return round(sum(r.time_ms for r in results), 3)


def summarize(suites: list[str], results: list[CaseResult]) -> Summary:
    """Times and scores are None unless every case they cover passed."""
    by_suite = {}
    for suite in suites:
        cases = [r for r in results if r.suite == suite]
        by_suite[suite] = SuiteSummary(
            cases=len(cases),
            passed=sum(r.status == "ok" for r in cases),
            time_ms=_total_ms(cases),
            score=geometric_mean([r.ratio for r in cases]),
        )
    return Summary(
        suites=suites,
        cases=len(results),
        passed=sum(r.status == "ok" for r in results),
        by_status={status: sum(r.status == status for r in results) for status in STATUSES},
        total_time_ms=_total_ms(results),
        score=geometric_mean([r.ratio for r in results]),
        by_suite=by_suite,
    )


def _mismatch_reason(got: bytes, expected: bytes) -> str:
    got_items, expected_items = got.split(b",") if got else [], expected.split(b",")
    if len(got_items) != len(expected_items):
        return f"expected {len(expected_items)} elements, got {len(got_items)}"
    for index, (g, e) in enumerate(zip(got_items, expected_items)):
        if g != e:
            shown = g[:20].decode("utf-8", "replace")
            return f"first difference at index {index}: expected {e.decode()}, got {shown}"
    return "output differs from the expected result"


class Evaluator:
    def __init__(self, settings: Settings, store: Store) -> None:
        self.settings = settings
        self.store = store
        self.lock = threading.Lock()
        self._warned_limits: set[str] = set()

    def run(self, bot_id: int, suites: list[str]) -> Evaluation | None:
        """Evaluate a bot. Returns None if the bot or a suite does not exist, or was deleted during the run."""
        bot = self.store.get_bot(bot_id)  # a snapshot: a later PUT cannot change what is measured
        cases = self.store.suite_cases(suites)  # also a snapshot
        if bot is None or cases is None:
            return None
        if not self.lock.acquire(blocking=False):
            raise EvaluatorBusy()
        try:
            started = time.monotonic()
            log_event("evaluation_start", bot_id=bot.id, bot_version=bot.version, suites=",".join(suites))
            results = self._run_cases(bot.source, cases)
            summary = summarize(suites, results)
            log_event(
                "evaluation_end",
                bot_id=bot.id,
                bot_version=bot.version,
                cases=summary.cases,
                passed=summary.passed,
                score=summary.score,
                wrong_output=summary.by_status["wrong_output"],
                error=summary.by_status["error"],
                timeout=summary.by_status["timeout"],
                skipped=summary.by_status["skipped"],
                duration_ms=round((time.monotonic() - started) * 1000, 1),
            )
        finally:
            self.lock.release()
        return self.store.add_evaluation(bot.id, bot.version, bot.source, suites, cases, summary, results)

    def _run_cases(self, source: str, cases: list[Case]) -> list[CaseResult]:
        deadline = time.monotonic() + self.settings.budget_s
        results = []
        with tempfile.TemporaryDirectory(prefix="sortbot-") as tmp:
            workdir = Path(tmp)
            bot_path = workdir / "bot.py"
            bot_path.write_bytes(source.encode("utf-8"))
            for case in cases:
                if time.monotonic() >= deadline:
                    result = self._result(case, "skipped", detail="evaluation time budget was used up")
                else:
                    result = self._run_case(case, bot_path, workdir)
                if result.status != "ok":
                    log_event("case_failed", level=logging.WARNING, suite=case.suite, line=case.line, status=result.status)
                results.append(result)
        return results

    def _run_case(self, case: Case, bot_path: Path, workdir: Path) -> CaseResult:
        settings = self.settings
        command = [
            sys.executable,
            "-I",
            str(HARNESS),
            str(bot_path),
            str(math.ceil(settings.case_timeout_s) + 1),
            str(settings.memory_limit_mb * 1024 * 1024),
            str(settings.max_output_bytes),
            "0",  # no new processes: the bot cannot fork or start a program
        ]
        out_path, err_path = workdir / "stdout", workdir / "stderr"
        timed_out = False
        start = time.perf_counter()
        with open(out_path, "wb") as out, open(err_path, "wb") as err:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=err,
                cwd=workdir,
                env={"PATH": os.defpath},
                start_new_session=True,
            )
            try:
                process.communicate(case.raw, timeout=settings.case_timeout_s)
            except subprocess.TimeoutExpired:
                timed_out = True
            finally:
                self._kill_group(process.pid)
                process.wait()
        wall_ms = round((time.perf_counter() - start) * 1000, 3)

        if timed_out:
            return self._result(case, "timeout", wall_ms=wall_ms, detail=f"no result after {settings.case_timeout_s} s")
        if process.returncode != 0:
            detail = self._stderr_tail(err_path) or f"the bot process ended with code {process.returncode}"
            return self._result(case, "error", wall_ms=wall_ms, detail=detail)

        # The bot shares a process with the harness and can write this header itself, so it is
        # not trusted: only known limit names reach the log, and the type name is cut short.
        header, _, payload = out_path.read_bytes().partition(b"\n")
        try:
            elapsed_text, kind, skipped = header.decode("ascii").split(" ")
            elapsed_ns = max(int(elapsed_text), 1)
        except ValueError:
            return self._result(case, "error", wall_ms=wall_ms, detail="the harness output could not be read")
        self._warn_skipped_limits(skipped)
        time_ms = round(elapsed_ns / 1e6, 6)

        if kind == "none":
            reason = "sort() returned None; return the sorted list"
        elif kind != "list":
            reason = f"sort() returned {kind.removeprefix('other:')[:40]}; return a list"
        elif payload != case.expected:
            reason = _mismatch_reason(payload, case.expected)
        else:
            ratio = round(elapsed_ns / case.baseline_ns, 3)
            return self._result(case, "ok", time_ms=time_ms, wall_ms=wall_ms, ratio=max(ratio, 0.001))
        return self._result(case, "wrong_output", time_ms=time_ms, wall_ms=wall_ms, detail=reason)

    @staticmethod
    def _result(case: Case, status: str, time_ms=None, wall_ms=None, ratio=None, detail: str = "") -> CaseResult:
        return CaseResult(
            suite=case.suite,
            line=case.line,
            size=case.size,
            status=status,
            time_ms=time_ms,
            wall_ms=wall_ms,
            ratio=ratio,
            detail=detail,
        )

    @staticmethod
    def _kill_group(pgid: int) -> None:
        """Kill the bot's process group, so children it started do not outlive the case."""
        try:
            os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def _stderr_tail(self, err_path: Path) -> str:
        chars = self.settings.stderr_tail_chars
        with open(err_path, "rb") as err:
            err.seek(0, os.SEEK_END)
            err.seek(max(err.tell() - chars * 4, 0))
            return err.read().decode("utf-8", "replace")[-chars:].strip()

    def _warn_skipped_limits(self, skipped: str) -> None:
        for name in skipped.split(","):
            if name in LIMITS and name not in self._warned_limits:
                self._warned_limits.add(name)
                log_event("limit_not_enforced", level=logging.WARNING, limit=name, platform=sys.platform)
