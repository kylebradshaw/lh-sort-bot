"""In-memory storage. One lock guards all state; methods return copies."""

import random
import threading
from datetime import datetime, timezone

from .models import Bot, CaseResult, Evaluation, EvaluationRow, Suite, SuiteInfo, Summary
from .suite import Case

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
        self._suites: dict[str, SuiteInfo] = {}  # built-in suites first, then the users' suites, oldest first
        self._suite_cases: dict[str, list[Case]] = {}
        self._suite_token_hashes: dict[str, str] = {}  # the users' suites only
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

    def add_suite(
        self, name: str, cases: list[Case], token_hash: str | None = None, filename: str | None = None
    ) -> SuiteInfo | None:
        """Store a suite and its cases. Returns None if the name is taken.

        A built-in suite has no token hash, so nobody can delete it. filename is the file in the
        data folder that the cases came from, or None when the lines came in the request.
        """
        with self._lock:
            if name in self._suites:
                return None
            suite = SuiteInfo(
                name=name, filename=filename, builtin=token_hash is None, cases=len(cases), created_at=_now()
            )
            self._suites[name] = suite
            self._suite_cases[name] = cases
            if token_hash is not None:
                self._suite_token_hashes[name] = token_hash
            return suite.model_copy()

    def list_suites(self) -> list[SuiteInfo]:
        """Built-in suites first, then the users' suites, oldest first. Without the lines."""
        with self._lock:
            return [suite.model_copy() for suite in self._suites.values()]

    def suite_token_hash(self, name: str) -> str | None:
        with self._lock:
            return self._suite_token_hashes.get(name)

    def suite_names(self) -> list[str]:
        """Every suite name, in the order that every response and page uses."""
        with self._lock:
            return list(self._suites)

    def get_suite(self, name: str) -> Suite | None:
        with self._lock:
            suite = self._suites.get(name)
            if suite is None:
                return None
            lines = [case.raw.decode("ascii") for case in self._suite_cases[name]]
            return Suite(**suite.model_dump(), lines=lines)

    def suite_cases(self, names: list[str]) -> list[Case] | None:
        """The cases of these suites, in this order, or None if one of the suites does not exist."""
        with self._lock:
            return self._cases_of(names)

    def _cases_of(self, names: list[str]) -> list[Case] | None:
        """The body of suite_cases. The caller holds the lock."""
        cases = []
        for name in names:
            if name not in self._suite_cases:
                return None
            cases.extend(self._suite_cases[name])
        return cases

    def delete_suite(self, name: str, token_hash: str) -> bool:
        """Delete a user's suite and every evaluation that ran it. A built-in suite is never deleted.

        token_hash is the hash that the caller's token matched. A name can be used again, so the
        suite is deleted only if it still has that hash: it is the suite the caller owns.
        """
        with self._lock:
            if name not in self._suites or self._suite_token_hashes.get(name) != token_hash:
                return False
            del self._suites[name]
            del self._suite_cases[name]
            self._suite_token_hashes.pop(name, None)
            self._evaluations = {k: v for k, v in self._evaluations.items() if name not in v.suites}
            self._evaluation_sources = {k: v for k, v in self._evaluation_sources.items() if k in self._evaluations}
            return True

    def add_evaluation(
        self,
        bot_id: int,
        bot_version: int,
        source: str,
        suites: list[str],
        cases: list[Case],
        summary: Summary,
        results: list[CaseResult],
    ) -> Evaluation | None:
        """Store a finished evaluation and the source it ran. cases is what the run used.

        Returns None if the bot was deleted during the run, or if a suite was deleted. A suite that
        was deleted and made again with the same name has other cases, so that result is dropped too.
        """
        with self._lock:
            if bot_id not in self._bots:
                return None
            if self._cases_of(suites) != cases:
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
