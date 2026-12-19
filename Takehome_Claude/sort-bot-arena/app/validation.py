"""Static checks on submitted bot source. Cheap, and it turns a confusing
runtime failure into an immediate, precise 422."""

from __future__ import annotations

import ast

from .errors import ApiError


def check_source(source: str, max_bytes: int) -> None:
    def fail(message: str) -> ApiError:
        return ApiError(422, "The bot source was rejected.", [{"field": "source", "message": message}])

    if len(source.encode("utf-8", "replace")) > max_bytes:
        raise fail(f"source is larger than {max_bytes} bytes")
    if "\x00" in source:
        raise fail("source contains a NUL byte")
    try:
        tree = ast.parse(source, filename="bot.py")
    except SyntaxError as exc:
        raise fail(f"syntax error on line {exc.lineno}, column {exc.offset}: {exc.msg}") from None
    except (ValueError, RecursionError) as exc:
        raise fail(f"could not parse source: {exc}") from None
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "sort":
            args = node.args
            if not (args.posonlyargs or args.args or args.vararg):
                raise fail("`sort` must accept the array as its first argument")
            return
    raise fail("source must define a top-level function `def sort(arr): ...`")
