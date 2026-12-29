"""Turn a JSON parse failure into a position and a likely cause."""

import json
import re

from .tradingview import NUMERIC_PLACEHOLDERS, TEXT_PLACEHOLDERS

# Bounded so that a long run of braces or spaces cannot make the scan quadratic.
PLACEHOLDER = re.compile(r"\{\{([^{}]{1,120})\}\}")
_STRING = re.compile(r'"(?:\\.|[^"\\])*"?', re.DOTALL)
_STRING_OR_PLACEHOLDER = re.compile(rf"{_STRING.pattern}|{PLACEHOLDER.pattern}", re.DOTALL)


class JSONFailure(ValueError):
    """Why a message is not JSON."""


def _reject_constant(name: str) -> None:
    raise JSONFailure(f"{name} is not a JSON value; an indicator plot with no value can produce it")


def looks_like_json(text: str) -> bool:
    start = text.lstrip()
    if start.startswith("{{"):
        return False
    return start.startswith(("{", "[")) or bool(re.match(r'["\u201c][\w.]+["\u201d]\s*:', start))


NAMED_PLOT = re.compile(r'plot\("\s*[^\s"][^"\r\n]*"\)')


def quote_numbers(text: str, *, positions: bool = False) -> str:
    """Keep numeric slots for field extraction or preserve offsets for errors."""
    def hide_quotes(found: re.Match[str]) -> str:
        return found[0].replace('"', '_') if NAMED_PLOT.fullmatch(found[1]) else found[0]

    def quote(found: re.Match[str]) -> str:
        original = text[found.start():found.end()]
        if original.startswith('"'):
            if positions:
                return found[0]
            return PLACEHOLDER.sub(escape_plot, original)
        name = original[2:-2]
        if name in NUMERIC_PLACEHOLDERS or NAMED_PLOT.fullmatch(name):
            return '""'.ljust(len(original)) if positions else json.dumps(original)
        return original

    def escape_plot(found: re.Match[str]) -> str:
        return found[0].replace('"', r'\"') if NAMED_PLOT.fullmatch(found[1]) else found[0]

    # Keep offsets into the original while scanning strings containing plot titles.
    return _STRING_OR_PLACEHOLDER.sub(quote, PLACEHOLDER.sub(hide_quotes, text))


def repair(text: str) -> str:
    """Only edit delimiters outside strings and literal line breaks inside them."""
    def replace(found: re.Match[str]) -> str:
        token = found[0]
        if token.startswith('"'):
            return token.replace("\r", r"\r").replace("\n", r"\n")
        if token.startswith(","):
            return ""
        if token.startswith(("\u201c", "\u2018")):
            return '"' + token[1:-1] + '"'
        if token[2:-2] in TEXT_PLACEHOLDERS:
            return '"' + token + '"'
        return token

    return re.sub(_STRING_OR_PLACEHOLDER.pattern + r'|\u201c[^\u201c\u201d]*\u201d|\u2018[^\u2018\u2019]*\u2019|,(?=\s*[}\]])',
                  replace, text, flags=re.DOTALL)


def parse(text: str) -> object:
    try:
        return json.loads(text, parse_constant=_reject_constant)
    except RecursionError:
        raise JSONFailure("nested too deeply to read") from None
    except json.JSONDecodeError as error:
        cause, at = _cause(text, error)
        line = text.count("\n", 0, at) + 1
        column = at - text.rfind("\n", 0, at)
        raise JSONFailure(f"line {line}, column {column}: {cause}") from None
    except JSONFailure:
        raise
    except ValueError:
        raise JSONFailure("holds a number too long to read") from None


def _cause(text: str, error: json.JSONDecodeError) -> tuple[str, int]:
    """The likely cause and the position it is at."""
    at = error.pos
    here = text[at : at + 1]
    before = text[:at].rstrip()
    after = text[at:].lstrip()
    outside = _STRING.sub('""', text)

    if "Invalid control character" in error.msg and here in "\r\n":
        return "line break inside a quoted string; keep each string on one line or write \\n", at
    if any(mark in outside for mark in "\u201c\u201d\u2018\u2019"):
        return "curly quotes; JSON needs straight quotes \" (phones and word processors swap them)", at
    # Python versions differ on whether the comma or the bracket after it is the error.
    trailing = "trailing comma before a closing bracket"
    if before.endswith(",") and after[:1] in ("}", "]"):
        return trailing, len(before) - 1
    if here == "," and text[at + 1 :].lstrip()[:1] in ("}", "]"):
        return trailing, at
    unquoted = PLACEHOLDER.match(text, at - 1) if at else None
    if unquoted and unquoted[1] in TEXT_PLACEHOLDERS:
        name = unquoted[0]
        return f'unquoted placeholder {name}; TradingView fills in text, so write "{name}"', unquoted.start()
    if "'" in outside:
        return "single quotes; JSON needs double quotes \"", at
    return error.msg[0].lower() + error.msg[1:], at
