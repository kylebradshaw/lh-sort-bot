"""The pages a browser gets from GET /evaluations. Plain HTML built on the server: no script, no other file.

v=1 ranks the evaluations by score. v=2 shows each bot's best score for each suite.
To add a page, write evaluations_v3 here and pick it in the route in main.py.
"""

import html
from urllib.parse import urlencode

from .config import SUITE_NAMES
from .models import EvaluationRow

STYLE = """
body { font-family: system-ui, sans-serif; margin: 2rem; color: #1e293b; }
h1 { font-size: 1.4rem; margin-bottom: 0.25rem; }
h2 { font-size: 1.1rem; margin-top: 2rem; }
p, nav { color: #475569; }
nav a { margin-right: 0.75rem; }
nav a.current { font-weight: bold; color: #1e293b; text-decoration: none; }
table { border-collapse: collapse; margin-top: 0.5rem; }
th, td { border: 1px solid #cbd5e1; padding: 0.35rem 0.7rem; text-align: left; }
th { background: #f1f5f9; }
td.number { text-align: right; font-variant-numeric: tabular-nums; }
tr.best td, td.best { background: #dcfce7; }
td.failed { background: #fee2e2; }
.with-source { position: relative; }
.with-source .source { display: none; position: absolute; left: 0; top: 100%; z-index: 1; margin: 0;
  padding: 0.6rem 0.8rem; background: #0f172a; color: #e2e8f0; border-radius: 6px; font-size: 0.8rem;
  text-align: left; white-space: pre; max-width: 48rem; max-height: 24rem; overflow: auto; }
.with-source:hover .source { display: block; }
"""


def link(label: str, v: int, suites: list[str] | None, bot_id: int | None, current: bool = False) -> str:
    """A link to /evaluations with these filters."""
    params = {"v": v}
    if suites:
        params["suites"] = ",".join(suites)
    if bot_id is not None:
        params["bot_id"] = bot_id
    css = ' class="current"' if current else ""
    return f'<a{css} href="/evaluations?{urlencode(params)}">{html.escape(label)}</a>'


def page(title: str, v: int, suites: list[str] | None, bot_id: int | None, suite_names: list[str], body: str) -> str:
    """The shared frame: title, the links that change the view and the filters, then the body.

    suite_names is every suite in the store: the built-in ones, then the users' suites.
    """
    views = link("Ranking (v=1)", 1, suites, bot_id, v == 1) + link("Bot by suite (v=2)", 2, suites, bot_id, v == 2)
    filters = link("all suites", v, None, bot_id, suites is None)
    for choice in [[name] for name in suite_names] + [list(SUITE_NAMES)]:
        filters += link(",".join(choice), v, choice, bot_id, suites == choice)
    if bot_id is not None:
        filters += link(f"bot {bot_id} only: show every bot", v, suites, None)
    return f"""<!doctype html>
<html>
  <head>
    <title>{html.escape(title)}</title>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <link rel="icon" type="image/svg+xml" href="/favicon.ico" />
    <style>{STYLE}</style>
  </head>
  <body>
    <h1>{html.escape(title)}</h1>
    <p>Score is the bot's time divided by the time of Python's sorted(): 1.0 matches sorted(), lower is better.
    An evaluation has a score only when every case passed. Hover over a bot to see the source that ran.</p>
    <nav>View: {views}</nav>
    <nav>Suites: {filters}</nav>
    {body}
  </body>
</html>
"""


def with_source(anchor: str, row: EvaluationRow) -> str:
    """Wrap a link so that hovering over it shows the source this evaluation ran. CSS only, no script."""
    label = f"# {row.bot_name}, version {row.bot_version}, as run in evaluation {row.id}\n"
    return f'<span class="with-source">{anchor}<pre class="source">{html.escape(label + row.source)}</pre></span>'


def by_score(row: EvaluationRow) -> tuple:
    """Sort key: evaluations with a score first, best (lowest) score first; then the ones without."""
    if row.summary.score is None:
        return (1, 0.0, row.id)
    return (0, row.summary.score, row.id)


def not_ok(row: EvaluationRow) -> str:
    """The failing statuses of one evaluation, such as '7 timeout, 11 skipped'."""
    parts = []
    for status, count in row.summary.by_status.items():
        if status != "ok" and count:
            parts.append(f"{count} {status}")
    return ", ".join(parts)


def evaluations_v1(rows: list[EvaluationRow], suites: list[str] | None, bot_id: int | None, suite_names: list[str]) -> str:
    """Ranking: one table for each set of suites, best score first."""
    groups: dict[tuple, list[EvaluationRow]] = {}
    for row in rows:
        groups.setdefault(tuple(row.suites), []).append(row)

    body = ""
    for group_suites, group in groups.items():
        body += f"<h2>Suites: {html.escape(', '.join(group_suites))}</h2>"
        body += (
            "<table><tr><th>Rank</th><th>Bot</th><th>Version</th><th>Evaluation</th><th>Score</th>"
            "<th>Time (ms)</th><th>Passed</th><th>Not ok</th><th>Run at (UTC)</th></tr>"
        )
        rank = 0
        for row in sorted(group, key=by_score):
            summary = row.summary
            if summary.score is None:
                rank_text, score_text, time_text, css = "-", "none", "-", ""
            else:
                rank += 1
                rank_text, score_text, time_text = str(rank), f"{summary.score:.3f}", f"{summary.total_time_ms:.3f}"
                css = ' class="best"' if rank == 1 else ""
            bot = with_source(link(f"{row.bot_name} (bot {row.bot_id})", 1, suites, row.bot_id), row)
            body += (
                f"<tr{css}><td class='number'>{rank_text}</td><td>{bot}</td><td class='number'>{row.bot_version}</td>"
                f"<td class='number'><a href='/evaluations/{row.id}'>{row.id}</a></td>"
                f"<td class='number'>{score_text}</td><td class='number'>{time_text}</td>"
                f"<td class='number'>{summary.passed} of {summary.cases}</td><td>{not_ok(row)}</td>"
                f"<td>{row.created_at:%Y-%m-%d %H:%M:%S}</td></tr>"
            )
        body += "</table>"
    if not rows:
        body = "<p>No evaluations match. Run ./seed.sh, or POST /bots/{id}/evaluations.</p>"
    return page("Evaluations: ranking", 1, suites, bot_id, suite_names, body)


def evaluations_v2(rows: list[EvaluationRow], suites: list[str] | None, bot_id: int | None, suite_names: list[str]) -> str:
    """Bot by suite: one row for each bot, one column for each suite, the bot's best score in each cell."""
    latest: dict[int, EvaluationRow] = {}  # bot id -> its newest evaluation in the list
    best: dict[tuple[int, str], EvaluationRow] = {}  # (bot id, suite) -> the evaluation with the best suite score
    failed: set[tuple[int, str]] = set()  # (bot id, suite) that was run but never passed every case
    for row in rows:
        latest[row.bot_id] = row
        for suite, suite_summary in row.summary.by_suite.items():
            key = (row.bot_id, suite)
            if suite_summary.score is None:
                failed.add(key)
            elif key not in best or suite_summary.score < best[key].summary.by_suite[suite].score:
                best[key] = row

    lowest: dict[str, float] = {}  # suite -> the best score of any bot
    for (_, suite), row in best.items():
        score = row.summary.by_suite[suite].score
        if suite not in lowest or score < lowest[suite]:
            lowest[suite] = score

    body = "<table><tr><th>Bot</th>" + "".join(f"<th>{html.escape(suite)}</th>" for suite in suite_names) + "</tr>"
    for one_bot_id, newest in latest.items():
        bot = link(f"{newest.bot_name} (bot {one_bot_id})", 1, suites, one_bot_id)
        body += f"<tr><td>{with_source(bot, newest)}</td>"
        for suite in suite_names:
            key = (one_bot_id, suite)
            if key in best:
                row = best[key]
                score = row.summary.by_suite[suite].score
                css = "number best" if score == lowest[suite] else "number"
                evaluation = with_source(f"<a href='/evaluations/{row.id}'>(evaluation {row.id})</a>", row)
                body += f"<td class='{css}'>{score:.3f} {evaluation}</td>"
            elif key in failed:
                body += "<td class='failed'>not all cases passed</td>"
            else:
                body += "<td>not run</td>"
        body += "</tr>"
    body += (
        "</table><p>Each cell is the bot's best score on that suite. Green is the best bot in the column. "
        "Hover over an evaluation to see the source it ran.</p>"
    )
    if not rows:
        body = "<p>No evaluations match. Run ./seed.sh, or POST /bots/{id}/evaluations.</p>"
    return page("Evaluations: bot by suite", 2, suites, bot_id, suite_names, body)
