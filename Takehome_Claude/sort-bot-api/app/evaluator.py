"""Executes runs: one bot, a list of cases, one sandboxed process per case.

`execute` is scheduled as a FastAPI background task, so it runs on a worker
thread after the 202 response has been sent. Two locks keep measurements honest:

    _one_run       runs execute one after another, in the order they were queued
    _one_process   only one bot process is ever being timed

That is deliberate: two benchmarks running side by side compete for CPU and
distort each other's timings. The second lock exists for "sort now" requests
(`measure`), which slot in between two cases of a run instead of running beside
one. More throughput means more machines, each with its own serial worker,
never concurrent measurements on one box.
"""

from __future__ import annotations

import logging
import threading

from . import repo
from .cases import Case, CaseStore
from .config import Settings
from .db import Database
from .sandbox import Outcome, run_case

log = logging.getLogger("sortbot.evaluator")


class Evaluator:
    def __init__(self, db: Database, cases: CaseStore, settings: Settings):
        self.db, self.cases, self.settings = db, cases, settings
        self._one_run = threading.Lock()
        self._one_process = threading.Lock()

    def measure(self, source: str, case: Case, *, repeats: int, timeout_ms: int) -> Outcome:
        """Run one bot on one case in the sandbox, while no other bot process is being timed."""
        with self._one_process:
            return run_case(source, case, repeats=repeats, timeout_ms=timeout_ms, memory_mb=self.settings.memory_limit_mb)

    def execute(self, run_id: str, source: str) -> None:
        """Run to completion. `source` is the bot's code as it was when the run was created."""
        with self._one_run:
            try:
                self._execute(run_id, source)
            except Exception as exc:  # our bug or a broken environment, never the bot's fault
                log.exception("run %s failed", run_id)
                repo.set_run_status(self.db, run_id, "failed", only_if=repo.ACTIVE, error=f"internal error: {exc}")

    def _execute(self, run_id: str, source: str) -> None:
        if not repo.set_run_status(self.db, run_id, "running", only_if=("queued",)):
            return  # cancelled, or deleted with its bot, while it waited
        run = repo.get_run(self.db, run_id)
        for case_id in run["case_ids"]:
            current = repo.get_run(self.db, run_id)
            if current is None or current["status"] != "running":
                return  # cancelled between cases
            outcome = self.measure(source, self.cases.get(case_id), repeats=run["repeats"], timeout_ms=run["timeout_ms"])
            repo.add_result(self.db, run_id, case_id, outcome.status, outcome.time_ms, outcome.times_ms, outcome.error)
        repo.set_run_status(self.db, run_id, "completed", only_if=("running",))
