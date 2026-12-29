"""Hide the values of credential-like keys before anything is shown or stored."""

import json
import re

MASK = "***"

_QUOTE = "\"'\u201c\u201d\u2018\u2019"
# The lookbehind lets a match start only at the head of a name, which keeps the scan linear.
_NAME = re.compile(rf"(?<![\w.-])(?P<name>[\w.-]+)[{_QUOTE}]?\s*[:=]\s*")
_VALUE = re.compile(
    rf"""(?x)
      "(?:\\.|[^"\\\r\n])*"?
    | '(?:\\.|[^'\\\r\n])*'?
    | [\u201c\u2018][^\u201d\u2019\r\n]*[\u201d\u2019]?
    | [^\s,&;{_QUOTE}}}\]]+
    """
)
_SENSITIVE = re.compile(r"(?i)key|token|secret|passw(or)?d|passphrase")


def _mask_pairs(text: str) -> str:
    """For text that is not JSON: hide whatever follows a sensitive name."""
    pieces, done = [], 0
    for found in _NAME.finditer(text):
        if found.end() < done or not _SENSITIVE.search(found["name"]):
            continue
        value = _VALUE.match(text, found.end())
        if not value:
            continue
        old = value[0]
        opener = old[0] if old[0] in _QUOTE else ""
        closer = old[-1] if opener and len(old) > 1 and old[-1] in _QUOTE else ""
        pieces += [text[done : value.start()], opener, MASK, closer]
        done = value.end()
    return "".join(pieces) + text[done:]


def _mask_tree(node: object) -> bool:
    """Mask in place; report whether anything changed."""
    changed = False
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            for name, value in item.items():
                if _SENSITIVE.search(name):
                    item[name] = MASK
                    changed = True
                elif isinstance(value, str):
                    item[name] = _mask_pairs(value)
                    changed |= item[name] != value
                else:
                    stack.append(value)
        elif isinstance(item, list):
            for index, value in enumerate(item):
                if isinstance(value, str):
                    item[index] = _mask_pairs(value)
                    changed |= item[index] != value
                else:
                    stack.append(value)
    return changed


def mask(text: str) -> str:
    """Return text with secret values replaced; valid JSON stays valid."""
    try:
        data = json.loads(text)
        if isinstance(data, (dict, list)):
            if not _mask_tree(data):
                return text
            return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    except (ValueError, RecursionError):
        pass
    return _mask_pairs(text)
