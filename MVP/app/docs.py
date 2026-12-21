"""API documentation: OpenAPI metadata and the Scalar page.

FastAPI builds the OpenAPI document and serves it at /openapi.json, with Swagger UI at /docs
and ReDoc at /redoc. This module adds the text that document shows, a Scalar page at /scalar
and a robot favicon.
"""

import html
import json

from fastapi import FastAPI, Response
from fastapi.responses import HTMLResponse

from .models import Error

TITLE = "Sort Bot Evaluation API"
VERSION = "0.1.0"
DESCRIPTION = """
Submit Python sort bots and time them against the provided inputs.

**This service runs the code you submit. Use it on your own machine only.**

A bot is Python source that defines `sort(arr)` and returns the sorted list. Create one with
`POST /bots`, keep the `edit_token` from the response, then run it with
`POST /bots/{bot_id}/evaluations`.

The inputs are in suites. `small`, `medium` and `large` are built in. Add your own with `POST /suites`,
then name it in the `suites` of an evaluation and in the `suites` filter of `/evaluations`.

Each input case ends as `ok`, `wrong_output`, `error`, `timeout` or `skipped`. The `score` is the
geometric mean of the bot's time divided by the time of Python's built-in `sorted()`: 1.0 matches
`sorted()`, and lower is better. It is `null` unless every case passed.

To compare bots, open `/evaluations` in a browser: it ranks every evaluation by score, and
`/evaluations?v=2` shows each bot's best score for each suite. API clients get the same list as JSON.

Every response carries an `X-Request-ID` header that matches a line in the server log.
"""

TAGS = [
    {"name": "bots", "description": "Create, read, update and delete sort bots."},
    {"name": "suites", "description": "Create, read and delete your own input suites. The built-in suites are read-only."},
    {"name": "evaluations", "description": "Run a bot against the input suites and read the results."},
    {"name": "service", "description": "Service status."},
]

# Error responses, for the `responses=` argument of a route. FastAPI adds 422 by itself.
NOT_FOUND = {404: {"model": Error, "description": "The bot, suite or evaluation does not exist"}}
OWNER_ONLY = {
    401: {"model": Error, "description": "No bearer token was sent"},
    403: {"model": Error, "description": "The token is not this bot's edit token"},
    **NOT_FOUND,
}
# The two forms of the POST /suites body. The docs pages offer them as two examples, so a test
# request never holds both lines and filename.
SUITE_EXAMPLES = {
    "lines": {
        "summary": "The data in the request",
        "value": {"name": "mine", "lines": ["3,1,2", "10,-4,7,0,7"]},
    },
    "filename": {
        "summary": "A file in the server's data folder",
        "value": {"name": "small-again", "filename": "inputs_small.txt"},
    },
}
SUITE_EXISTS = {409: {"model": Error, "description": "A suite with this name exists"}}
SUITE_OWNER_ONLY = {
    401: {"model": Error, "description": "No bearer token was sent"},
    403: {"model": Error, "description": "The token is not this suite's edit token, or the suite is built in"},
    **NOT_FOUND,
}
EVALUATOR_BUSY = {
    503: {"model": Error, "description": "Another evaluation is running; see the Retry-After header"},
    **NOT_FOUND,
}

EVALUATION_PAGES = {
    200: {
        "description": "JSON for API clients. A browser, which asks for `text/html`, gets a page: see `v`.",
        "content": {"text/html": {}},
    }
}

# The Scalar script is pinned to one version and checked against this hash by the browser,
# because the page shares an origin with an API that runs code.
SCALAR_VERSION = "1.89.0"
SCALAR_SCRIPT = f"https://cdn.jsdelivr.net/npm/@scalar/api-reference@{SCALAR_VERSION}/dist/browser/standalone.js"
SCALAR_INTEGRITY = "sha384-xe2T/vWpnA8/GyHv6E94/qAF/Ajwj9UzVI2Q5fRon0voFzu5RRIIc+3+XDsFp5zB"


# A small robot, drawn here so the docs page loads no other file.
FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <line x1="16" y1="3" x2="16" y2="8" stroke="#334155" stroke-width="2"/>
  <circle cx="16" cy="3" r="2.5" fill="#ef4444"/>
  <rect x="2" y="14" width="4" height="7" rx="1.5" fill="#334155"/>
  <rect x="26" y="14" width="4" height="7" rx="1.5" fill="#334155"/>
  <rect x="5" y="8" width="22" height="19" rx="5" fill="#64748b"/>
  <circle cx="11.5" cy="15.5" r="3.5" fill="#ffffff"/>
  <circle cx="20.5" cy="15.5" r="3.5" fill="#ffffff"/>
  <circle cx="11.5" cy="15.5" r="1.7" fill="#0ea5e9"/>
  <circle cx="20.5" cy="15.5" r="1.7" fill="#0ea5e9"/>
  <rect x="10" y="21.5" width="12" height="2.5" rx="1.25" fill="#e2e8f0"/>
</svg>
"""


def scalar_page(title: str, openapi_url: str) -> str:
    return f"""<!doctype html>
<html>
  <head>
    <title>{html.escape(title)}</title>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <link rel="icon" type="image/svg+xml" href="/favicon.ico" />
  </head>
  <body>
    <div id="app"></div>
    <script src="{SCALAR_SCRIPT}" integrity="{SCALAR_INTEGRITY}" crossorigin="anonymous"></script>
    <script>
      Scalar.createApiReference('#app', {{
        url: {json.dumps(openapi_url)},
        // This is a local API that runs code: no hosted extras, no AI chat, no event capture.
        showDeveloperTools: 'never',
        hideClientButton: true,
        agent: {{ disabled: true }},
        telemetry: false,
      }})
    </script>
  </body>
</html>
"""


def install(app: FastAPI) -> None:
    @app.get("/scalar", include_in_schema=False, response_class=HTMLResponse)
    def scalar():
        return scalar_page(app.title, app.openapi_url)

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return Response(FAVICON_SVG, media_type="image/svg+xml")
