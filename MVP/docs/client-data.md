# Load client data as a suite

A client can bring their own test data and use it as a suite, in the same way as `small`, `medium` and `large`. The client gives data only: a text file of integers. Nobody changes the code. [`add_suite.sh`](../add_suite.sh) reads the file and sends its lines to `POST /suites` with one `curl` request.

## What the client gives

The client gives one text file, which goes in the [`client_data/`](../client_data) folder. [`client_data/inputs_uniq.txt`](../client_data/inputs_uniq.txt) is an example. The file must obey these rules:

- Each line is one case: integers with commas between them, such as `8,6,7,5,3,0,9`. A line has no spaces.
- An integer can be negative and has at most 18 digits. A value can occur more than once in a line.
- The script skips blank lines. They do not count in the line numbers.
- One file has at most 100 lines and 3,000,000 integers.

The server checks every line before it stores the suite. If one line is bad, the server stores nothing.

The suite name is the name that you use later to select the data. It has lowercase letters, digits, `_` and `-`, and at most 40 characters. It cannot be the name of a suite that exists, such as `small`.

## Load the data

1. Put the file in `client_data/`, for example `client_data/inputs_client_a.txt`.
2. Start the server with `./start.sh` if it is not running.
3. In the `MVP` folder, run the script with the suite name and the file.

```bash
./add_suite.sh client_a client_data/inputs_client_a.txt
```

With no arguments, the script loads the suite `uniq` from `client_data/inputs_uniq.txt`. For a server on another port, put `PORT=9000` before the command.

The script prints the number of cases and the edit token:

```text
Created the suite "client_a" with 3 cases from client_data/inputs_client_a.txt
Edit token, shown once and needed to delete the suite:
  <the token>
Use it: POST /bots/{id}/evaluations with {"suites": ["client_a"]}, then open http://127.0.0.1:8000/evaluations?suites=client_a
```

Keep the edit token. The server shows it one time only, and you need it to delete the suite.

## What the script sends

The script does not upload the file. `jq` reads the file and makes this request body, with one string for each line that is not blank:

```json
{"name": "client_a", "lines": ["8,6,7,5,3,0,9", "-4,12,0,-4,3", "2,1"]}
```

Then `curl` sends the body to `POST /suites`. This command sends the same request without the script:

```bash
jq -Rn --arg name client_a '{name: $name, lines: [inputs | select(length > 0)]}' client_data/inputs_client_a.txt \
  | curl -s -X POST localhost:8000/suites -H 'Content-Type: application/json' -d @-
```

The request holds the data itself, in `lines`. `POST /suites` can also take a `filename`, but that form reads a file from the server's `data/` folder, and client data does not go there. The README section [Suites](../README.md#suites) shows both forms.

## Check the data

`GET /suites/{name}` gives the lines that the server keeps:

```bash
curl -s localhost:8000/suites/client_a | jq -c 'del(.created_at)'
```

```json
{"name":"client_a","filename":null,"builtin":false,"cases":3,"lines":["8,6,7,5,3,0,9","-4,12,0,-4,3","2,1"]}
```

`filename` is `null` because the data came in the request and not from the server's `data/` folder.

## Evaluate a bot on the data

Put the suite name in the body of an evaluation, alone or with other suites:

```bash
curl -s -X POST localhost:8000/bots/1/evaluations \
  -H 'Content-Type: application/json' -d '{"suites": ["uniq"]}' | jq -c '.summary | {cases, passed, score}'
```

```json
{"cases":11,"passed":11,"score":6.703}
```

Each case result has the `suite` name and a `line`. The `line` is the position of the case in the file, with blank lines not counted.

An evaluation with no body runs `small`, `medium` and `large` only. To run a client suite, you must name it.

## See the results

- `GET /evaluations?suites=uniq` gives, as JSON, the evaluations that ran that suite and no other suite.
- In a browser, `http://127.0.0.1:8000/evaluations?suites=uniq` shows the ranking for that suite. The **Suites** links at the top of the page include one link for each client suite.
- `http://127.0.0.1:8000/evaluations?v=2` has one column for each suite. The client suites come after `large`.

```bash
curl -s 'localhost:8000/evaluations?suites=uniq' | jq -c '.[] | [.id, .bot_name, .suites, .summary.passed, .summary.score]'
```

```json
[1,"builtin",["uniq"],11,6.703]
```

This bot calls `sorted()`, but its score is 6.7 and not 1.0. Each line of `inputs_uniq.txt` has five to seven integers, which sort in much less than a microsecond, so small timing differences become large ratios. The part "Known limits of the measurement" in README section 4 gives the details. Scores are easier to compare on lines with thousands of integers.

## Load the data again after a restart

The server keeps the suite in memory only. The script does not write to the server's disk. When the server stops or reloads, all client suites are gone, together with the bots and the evaluations. The file in `client_data/` stays, so run the script again:

```bash
./add_suite.sh client_a client_data/inputs_client_a.txt
```

If the suite exists, the script prints `The suite "client_a" exists; nothing was changed.` and stops with exit code 0. So it is safe to run the script again.

## Change the data

You cannot change a suite. Delete it, then load the changed file again. The delete needs the suite's edit token:

```bash
curl -s -X DELETE localhost:8000/suites/client_a -H "Authorization: Bearer $SUITE_TOKEN"
./add_suite.sh client_a client_data/inputs_client_a.txt
```

The delete also removes each evaluation that ran the suite, because those scores are for the old data. If you do not have the token, the only other way is a server restart. A restart also removes all bots, suites and evaluations, so you must run `./seed.sh` and load each client file again.

## When it does not work

| The script prints | Cause | What to do |
| --- | --- | --- |
| `File not found: client_data/inputs_nope.txt` | The file name is wrong, or the script ran from another folder | Run it in the `MVP` folder, with the path from that folder |
| `No answer from http://127.0.0.1:8000. Start the server first with ./start.sh.` | The server is not running, or it uses another port | Start it with `./start.sh`, or set `PORT` |
| `The suite "client_a" exists; nothing was changed.` | A suite with that name is loaded. `small`, `medium` and `large` are always loaded | Use another name, or delete the suite first to load new data |
| Status 422 and `line 2 is not integers separated by commas, such as 3,1,2` | That line has a space, a letter or another character that is not allowed | Correct the line. The number counts only the lines that are not blank |
| Status 422 and `String should match pattern '^[a-z0-9][a-z0-9_-]*$'` | The name has a capital letter, a space or another character that is not allowed | Use lowercase letters, digits, `_` and `-` |
| Status 422 and `a suite has at most 100 lines` or `a suite has at most 3000000 integers` | The file is too large | Divide the data into two or more files, and load each one as a suite |

## Where the data goes

This is the path from the file to an evaluation, with the code that does each step:

1. `add_suite.sh` reads the file with `jq` and sends the name and the lines with `curl`.
2. `create_suite` in [`app/main.py`](../app/main.py) checks the lines with `check_lines` from [`app/models.py`](../app/models.py).
3. `build_cases` in [`app/suite.py`](../app/suite.py) makes one `Case` for each line: the line, the sorted answer and the time of `sorted()` on it.
4. `Store.add_suite` in [`app/store.py`](../app/store.py) keeps the cases in memory, under the suite name.
5. `GET /suites/{name}` makes the `lines` again from the stored cases. An evaluation runs the bot on the same cases.
