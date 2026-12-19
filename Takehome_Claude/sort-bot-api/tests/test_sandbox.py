"""The sandbox on its own: every way a bot can misbehave must come back as an Outcome."""

import sys
import time
from pathlib import Path

import pytest

from app import harness, sandbox
from app.cases import CaseStore
from app.sandbox import explain_mismatch, run_case

CASES = CaseStore(Path(__file__).resolve().parent.parent / "data")
SPINS = "def sort(arr):\n    n = 0\n    while n < 10**9:\n        n += 1\n    return sorted(arr)\n"


def run(source, case_id="small-08", **options):
    options = {"repeats": 2, "timeout_ms": 2000, "memory_mb": 512, **options}
    return run_case(source, CASES.get(case_id), **options)


def test_returning_a_new_list_passes_and_is_timed():
    outcome = run("def sort(arr):\n    return sorted(arr)\n")
    assert outcome.status == "passed" and len(outcome.times_ms) == 2 and outcome.time_ms > 0


def test_sorting_in_place_and_returning_nothing_passes():
    assert run("def sort(arr):\n    arr.sort()\n").status == "passed"


def test_printing_does_not_break_the_protocol():
    assert run("def sort(arr):\n    print('x' * 100000)\n    return sorted(arr)\n").status == "passed"


def test_allowed_imports_work_inside_the_sandbox():
    source = "import heapq\ndef sort(arr):\n    heapq.heapify(arr)\n    return [heapq.heappop(arr) for _ in range(len(arr))]\n"
    assert run(source).status == "passed"


@pytest.mark.parametrize(
    "source, status, message",
    [
        ("def sort(arr):\n    return arr\n", "wrong_output", "not sorted"),
        ("def sort(arr):\n    return sorted(arr)[1:]\n", "wrong_output", "expected 100 elements, got 99"),
        ("def sort(arr):\n    return [x + 1 for x in sorted(arr)]\n", "wrong_output", "values changed"),
        ("def sort(arr):\n    return 'sorted!'\n", "crashed", "must return a list"),
        ("def sort(arr):\n    return [str(x) for x in sorted(arr)]\n", "crashed", "non-integer"),
        ("def sort(arr):\n    return sort(arr)\n", "crashed", "RecursionError"),
        ("def sort(arr):\n    return arr[len(arr)]\n", "crashed", "IndexError"),
        pytest.param(
            "def sort(arr):\n    return sorted(arr + [0] * 10**9)\n", "memory_exceeded", "512 MB",
            marks=pytest.mark.skipif(sys.platform != "linux", reason="only Linux enforces the memory cap"),
        ),
        (SPINS, "timeout", "exceeded 200 ms"),
    ],
)
def test_misbehaving_bots_become_outcomes(source, status, message):
    outcome = run(source, timeout_ms=200)
    assert outcome.status == status and message in outcome.error
    assert outcome.time_ms is None


def test_the_sandbox_refuses_code_the_api_would_have_rejected():
    """Second line of defence: even if forbidden code reached the sandbox, it is checked again and never run."""
    outcome = run("import os\ndef sort(arr):\n    os.system('echo hacked > proof.txt')\n    return sorted(arr)\n")
    assert outcome.status == "crashed" and "bot code is not allowed" in outcome.error


def test_a_process_that_dies_without_a_report_is_a_crash(tmp_path, monkeypatch):
    dying = tmp_path / "harness.py"
    dying.write_text("import os\nos._exit(7)\n")
    monkeypatch.setattr(sandbox, "HARNESS", dying)
    outcome = run("def sort(arr):\n    return sorted(arr)\n")
    assert outcome.status == "crashed" and "exit code 7" in outcome.error


# ---- the measuring loop, with a stand-in for the bot so timing is predictable ----
def slow_sort(seconds):
    def sort(arr):
        time.sleep(seconds)
        return sorted(arr)

    return lambda source: sort


def test_repeats_stop_early_when_half_the_budget_is_spent(monkeypatch):
    monkeypatch.setattr(harness, "load_sort", slow_sort(0.3))
    report = harness.measure("", [3, 1, 2], repeats=5, timeout_s=1.0)
    assert report["ok"] and report["output"] == [1, 2, 3] and len(report["times_ns"]) == 2


def test_a_call_over_the_limit_is_a_timeout_even_though_it_finished(monkeypatch):
    monkeypatch.setattr(harness, "load_sort", slow_sort(0.3))
    report = harness.measure("", [3, 1, 2], repeats=5, timeout_s=0.2)
    assert report == {"ok": False, "kind": "timeout", "message": report["message"]}


def test_the_bot_is_reloaded_for_every_repeat_so_it_cannot_cache_the_answer():
    remembers = "seen = []\ndef sort(arr):\n    seen.append(1)\n    return sorted(arr) if len(seen) == 1 else []\n"
    report = harness.measure(remembers, [3, 1, 2], repeats=3, timeout_s=5)
    assert report["output"] == [1, 2, 3] and len(report["times_ns"]) == 3


def test_explain_mismatch():
    assert explain_mismatch([1, 2, 3], [1, 2, 3]) is None
    assert explain_mismatch([1, 2], [1, 2, 3]) == "expected 3 elements, got 2"
    assert explain_mismatch([2, 1, 3], [1, 2, 3]).startswith("not sorted: output[0]=2")
    assert explain_mismatch([1, 2, 4], [1, 2, 3]) == "sorted, but the values changed: output[2]=4, expected 3"
