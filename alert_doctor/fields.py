"""Pick the symbol, action and size out of a message."""

import re
from collections.abc import Iterator
from typing import NamedTuple

SYMBOL_KEYS = ("symbol", "ticker", "sym", "instrument", "pair", "tickerid")
ACTION_KEYS = ("action", "side", "order_action", "signal", "direction", "cmd")
SIZE_KEYS = ("qty", "quantity", "size", "contracts", "amount", "shares", "lots", "lot", "units", "notional")
ACTIONS = frozenset({
    "buy", "sell", "long", "short", "open", "enter", "entry", "close", "exit", "flat", "flatten", "cover",
    "buy_to_open", "sell_to_open", "buy_to_close", "sell_to_close", "sell_short", "buy_to_cover",
    "bto", "sto", "stc",
})
# BTC is Bitcoin almost everywhere. It reads as buy to close only in option
# shorthand, where another symbol and a number follow: "BTC SPY 4/01 460p".
_BUY_TO_CLOSE = re.compile(r"^\s*BTC(?=\s+[A-Z]{1,6}\s+\d)")

_ACTION_WORD = re.compile(rf"(?i)(?<![\w.]){'(' + '|'.join(sorted(ACTIONS)) + ')'}(?![\w.])")
_NUMBER = r"\d+(?:\.\d+)?%?"


class Fields(NamedTuple):
    symbol: str | None = None
    action: str | None = None
    size: str | None = None


def walk(data: object) -> Iterator[tuple[str, object]]:
    """Every (key, value) of every object in a JSON document, outermost first."""
    queue = [data]
    for node in queue:
        if isinstance(node, dict):
            for name, value in node.items():
                yield name, value
                queue.append(value)
        elif isinstance(node, list):
            queue.extend(node)


def from_json(data: object) -> Fields:
    pairs = list(walk(data))

    def first(names: tuple[str, ...]) -> str | None:
        for wanted in names:
            for name, value in pairs:
                if name.lower() == wanted and isinstance(value, (str, int, float)) and str(value).strip():
                    return str(value).strip()
        return None

    return Fields(first(SYMBOL_KEYS), first(ACTION_KEYS), first(SIZE_KEYS))


def _labelled(text: str, names: tuple[str, ...]) -> str | None:
    found = re.search(rf"(?i)\b(?:{'|'.join(names)})\b\s*[:=]\s*([^\s,;&]+)", text)
    return found[1] if found else None


def is_action(word: str) -> bool:
    return re.sub(r"[\s-]+", "_", word.strip().lower()) in ACTIONS or word.strip() == "BTC"


def from_text(text: str) -> Fields:
    shorthand = _BUY_TO_CLOSE.match(text)
    if shorthand:
        text = text[shorthand.end():]
    action_match = _ACTION_WORD.search(text)
    action = "BTC" if shorthand else _labelled(text, ACTION_KEYS) or (action_match[1] if action_match else None)

    symbol = _labelled(text, SYMBOL_KEYS)
    if not symbol:
        for pattern in (r"\{\{ticker\}\}", r"\b[A-Z_]{2,}:[A-Z0-9][A-Z0-9._!]*", r"\b[A-Z][A-Z0-9._!]{1,14}\b"):
            candidates = (m[0] for m in re.finditer(pattern, text))
            symbol = next((c for c in candidates if c.lower() not in ACTIONS), None)
            if symbol:
                break

    size = _labelled(text, SIZE_KEYS)
    if not size:
        units = "|".join(SIZE_KEYS)
        found = re.search(rf"(?i)(?<![\w.])({_NUMBER})\s*(?:{units})\b", text) or re.search(
            rf"(?i)\b(?:{'|'.join(ACTIONS)})\s+({_NUMBER})(?![\w.])", text
        )
        size = found[1] if found else None
    return Fields(symbol, action, size)
