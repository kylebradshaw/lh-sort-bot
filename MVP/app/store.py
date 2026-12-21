"""In-memory storage. One lock guards all state; methods return copies."""

import random
import threading
from datetime import datetime, timezone

from .models import Bot, CaseResult, Evaluation, EvaluationRow, Summary

_FIRST = ("Triage", "Stat", "Vital", "Scrub", "Clinic", "Pulse", "Chart", "Suture", "Consult", "Rounds")
_SECOND = ("Pivot", "Merge", "Heap", "Bubble", "Radix", "Shell", "Bucket", "Quick", "Insert", "Tim")


def random_name(rng: random.Random) -> str:
    return f"{rng.choice(_FIRST)} {rng.choice(_SECOND)}-{rng.randint(1, 99)}"


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Store:
    def __init__(self, rng: random.Random | None = None) -> None:
        self._lock = threading.Lock()
        self._rng = rng or random.Random()
        self._bots: dict[int, Bot] = {}
        self._token_hashes: dict[int, str] = {}
        self._evaluations: dict[int, Evaluation] = {}
        self._evaluation_sources: dict[int, str] = {}  # evaluation id -> the source it ran
        self._next_bot_id = 1
        self._next_evaluation_id = 1

    def create_bot(self, name: str | None, source: str, token_hash: str) -> Bot:
        with self._lock:
            now = _now()
            bot = Bot(
                id=self._next_bot_id,
                name=name or random_name(self._rng),
                source=source,
                version=1,
                created_at=now,
                updated_at=now,
            )
            self._next_bot_id += 1
            self._bots[bot.id] = bot
            self._token_hashes[bot.id] = token_hash
            return bot.model_copy()

    def get_bot(self, bot_id: int) -> Bot | None:
        with self._lock:
            bot = self._bots.get(bot_id)
            return bot.model_copy() if bot else None

    def list_bots(self) -> list[Bot]:
        """Oldest first."""
        with self._lock:
            return [bot.model_copy() for bot in self._bots.values()]

    def token_hash(self, bot_id: int) -> str | None:
        with self._lock:
            return self._token_hashes.get(bot_id)

    def update_bot(self, bot_id: int, name: str | None, source: str) -> Bot | None:
        """Replace the source. The version goes up only when the source changes."""
        with self._lock:
            bot = self._bots.get(bot_id)
            if bot is None:
                return None
            version = bot.version + 1 if source != bot.source else bot.version
            updated = bot.model_copy(
                update={"name": name or bot.name, "source": source, "version": version, "updated_at": _now()}
            )
            self._bots[bot_id] = updated
            return updated.model_copy()

    def delete_bot(self, bot_id: int) -> bool:
        """Delete the bot and every evaluation that belongs to it."""
        with self._lock:
            if self._bots.pop(bot_id, None) is None:
                return False
            self._token_hashes.pop(bot_id, None)
            self._evaluations = {k: v for k, v in self._evaluations.items() if v.bot_id != bot_id}
            self._evaluation_sources = {k: v for k, v in self._evaluation_sources.items() if k in self._evaluations}
            return True

    def add_evaluation(
        self, bot_id: int, bot_version: int, source: str, suites: list[str], summary: Summary, results: list[CaseResult]
    ) -> Evaluation | None:
        """Store a finished evaluation and the source it ran. Returns None if the bot was deleted during the run."""
        with self._lock:
            if bot_id not in self._bots:
                return None
            evaluation = Evaluation(
                id=self._next_evaluation_id,
                bot_id=bot_id,
                bot_version=bot_version,
                suites=suites,
                created_at=_now(),
                summary=summary,
                results=results,
            )
            self._next_evaluation_id += 1
            self._evaluations[evaluation.id] = evaluation
            self._evaluation_sources[evaluation.id] = source
            return evaluation.model_copy()

    def get_evaluation(self, evaluation_id: int) -> Evaluation | None:
        with self._lock:
            evaluation = self._evaluations.get(evaluation_id)
            return evaluation.model_copy() if evaluation else None

    def list_evaluations(self, bot_id: int) -> list[Evaluation] | None:
        """Evaluations for one bot, oldest first, or None if the bot does not exist."""
        with self._lock:
            if bot_id not in self._bots:
                return None
            return [e.model_copy() for e in self._evaluations.values() if e.bot_id == bot_id]

    def evaluation_rows(self, suites: list[str] | None, bot_id: int | None) -> list[EvaluationRow]:
        """Every evaluation without its case results, oldest first. Both filters are optional.

        suites keeps the evaluations that ran exactly those suites, because a score is only
        comparable over the same inputs.
        """
        with self._lock:
            rows = []
            for evaluation in self._evaluations.values():
                if bot_id is not None and evaluation.bot_id != bot_id:
                    continue
                if suites is not None and evaluation.suites != suites:
                    continue
                rows.append(
                    EvaluationRow(
                        id=evaluation.id,
                        bot_id=evaluation.bot_id,
                        bot_name=self._bots[evaluation.bot_id].name,
                        bot_version=evaluation.bot_version,
                        source=self._evaluation_sources[evaluation.id],
                        suites=evaluation.suites,
                        created_at=evaluation.created_at,
                        summary=evaluation.summary,
                    )
                )
            return rows

    def counts(self) -> tuple[int, int]:
        with self._lock:
            return len(self._bots), len(self._evaluations)
