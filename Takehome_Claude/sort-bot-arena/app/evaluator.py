"""The evaluation worker.

Runs are executed by ONE background thread, strictly one bot process at a time.
That is a deliberate choice, not a shortcut: two benchmarks running side by side
compete for CPU cache and cores and corrupt each other's timings. Throughput is
bought by adding machines (each with its own serial worker), never by running
measurements concurrently on one box.
"""

from __future__ import annotations

import logging
import queue
import statistics
import threading

from . import store
from .cases import CaseStore
from .config import Settings
from .db import Database
from .sandbox.runner import run_bot

log = logging.getLogger("sortbot.evaluator")


class Evaluator:
    def __init__(self, db: Database, cases: CaseStore, settings: Settings):
        self.db, self.cases, self.settings = db, cases, settings
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._cancelled: set[str] = set()
        self._done: dict[str, threading.Event] = {}
        self._thread = threading.Thread(target=self._loop, name="evaluator", daemon=True)

    # ---- lifecycle ------------------------------------------------------
    def start(self) -> None:
        # Recover from a restart: nothing is silently lost or left "running" forever.
        for row in self.db.query("SELECT id FROM runs WHERE status = 'running'"):
            store.set_run_status(self.db, row["id"], "failed", error="server restarted during the run")
        for row in self.db.query("SELECT id FROM runs WHERE status = 'queued' ORDER BY created_at"):
            self.submit(row["id"])
        self._thread.start()

    def stop(self) -> None:
        self._queue.put(None)

    # ---- API-facing -----------------------------------------------------
    def submit(self, run_id: str) -> None:
        self._done[run_id] = threading.Event()
        self._queue.put(run_id)

    def wait(self, run_id: str, seconds: float) -> None:
        event = self._done.get(run_id)
        if event:
            event.wait(seconds)

    def cancel(self, run_id: str) -> None:
        """Queued runs are cancelled immediately; a running one stops after its current case."""
        self._cancelled.add(run_id)
        if store.set_run_status(self.db, run_id, "cancelled", only_if=("queued",)):
            self._finish(run_id)

    # ---- worker ---------------------------------------------------------
    def _finish(self, run_id: str) -> None:
        self._cancelled.discard(run_id)
        event = self._done.pop(run_id, None)
        if event:
            event.set()

    def _loop(self) -> None:
        while (run_id := self._queue.get()) is not None:
            try:
                self._execute(run_id)
            except Exception as exc:  # noqa: BLE001 - the worker must survive anything
                log.exception("run %s failed", run_id)
                store.set_run_status(self.db, run_id, "failed", error=f"internal error: {exc}")
            finally:
                self._finish(run_id)

    def _execute(self, run_id: str) -> None:
        if not store.set_run_status(self.db, run_id, "running", only_if=("queued",)):
            return  # cancelled or deleted while waiting
        run = store.get_run(self.db, run_id, with_results=False)
        source = store.revision_source(self.db, run["bot_id"], run["bot_revision"])
        for case_id in run["case_ids"]:
            if run_id in self._cancelled:
                store.set_run_status(self.db, run_id, "cancelled", only_if=("running",))
                return
            if self.cases.get(case_id) is None:
                store.add_result(self.db, run_id, case_id, {"status": "error", "detail": "test case was deleted"})
                continue
            outcome = run_bot(
                source,
                self.cases.path(case_id),
                self.cases.sorted_path(case_id),
                timeout_s=run["timeout_s"],
                memory_mb=self.settings.memory_limit_mb,
                repetitions=run["repetitions"],
            )
            durations = outcome.durations_ns
            store.add_result(
                self.db, run_id, case_id,
                {
                    "status": outcome.status,
                    "best_ns": min(durations) if durations and outcome.status == "passed" else None,
                    "median_ns": int(statistics.median(durations)) if durations and outcome.status == "passed" else None,
                    "repetitions": len(durations),
                    "wall_ms": outcome.wall_ms,
                    "peak_kb": outcome.peak_kb,
                    "detail": outcome.detail,
                },
            )  # fmt: skip
        store.set_run_status(self.db, run_id, "completed", only_if=("running",))
