"""Say what a machine can and cannot take from one alert message."""

from dataclasses import dataclass, field

from . import fields, jsonerrors
from .masking import mask
from .tradingview import NUMERIC_PLACEHOLDERS, TEXT_PLACEHOLDERS

LIMIT = 256 * 1024


@dataclass
class Report:
    format: str = "text"
    symbol: str | None = None
    action: str | None = None
    size: str | None = None
    fix: str | None = None
    readable: bool = True
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems

    def unreadable(self, problem: str) -> None:
        self.readable = False
        self.problems.append(problem)


def is_binary(data: bytes) -> bool:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        # A body cut at the size limit may end partway through one character.
        if error.reason != "unexpected end of data":
            return True
        text = data[: error.start].decode("utf-8")
    return any(ord(char) < 32 and char not in "\t\r\n\f" for char in text)


def check_bytes(data: bytes, received: bool = False) -> Report:
    if len(data) > LIMIT:
        report = Report()
        report.unreadable("larger than 256 KB; not read")
        return report
    if is_binary(data):
        report = Report(format="binary")
        report.unreadable("not text: these bytes are not a readable alert message")
        return report
    return check_text(data.decode("utf-8", "replace"), received)


def _is_known(name: str) -> bool:
    return name in NUMERIC_PLACEHOLDERS | TEXT_PLACEHOLDERS or bool(jsonerrors.NAMED_PLOT.fullmatch(name))


def _check_placeholders(text: str, received: bool, report: Report) -> None:
    for name in dict.fromkeys(jsonerrors.PLACEHOLDER.findall(text)):
        shown = "{{" + name + "}}"
        if name.startswith("plot") and not _is_known(name):
            report.unreadable(f'{shown}: use a nonempty plot title like {{{{plot("MA")}}}} or plot_0 through plot_19')
        elif not _is_known(name):
            report.unreadable(f"{shown}: a placeholder TradingView doesn't know, so it arrives as typed")
        elif received:
            hint = "; strategy placeholders only fill in strategy alerts" if name.startswith("strategy.") else ""
            report.unreadable(f"{shown}: not filled in{hint}")
        else:
            hint = " (strategy alerts only)" if name.startswith("strategy.") else ""
            report.notes.append(f"{shown}: TradingView fills this in when the alert fires{hint}")


def _check_fields(report: Report) -> None:
    for name, value in (("symbol", report.symbol), ("action", report.action)):
        if value is None:
            report.problems.append(f"names no {name}")
    action = report.action
    if action and "{{" not in action and not fields.is_action(action):
        report.problems.append(f'action "{action}" is not one most tools read, such as buy, sell, open, close or exit')
    size = report.size
    if size is None:
        report.notes.append("names no size; fine if your tool sets the size itself")
    if size and "{{" not in size:
        try:
            number = float(size.removesuffix("%"))
        except ValueError:
            report.problems.append(f'size "{size}" is not a number')
        else:
            if number == 0:
                report.problems.append("size is 0")


def check_text(text: str, received: bool = False) -> Report:
    """Check a message; received=True means TradingView has already sent it."""
    report = Report()
    if text.startswith("\ufeff"):
        if received:
            report.problems.append("starts with a byte order mark; many JSON readers reject it")
        else:
            report.notes.append("ignored a byte order mark at the start; editors add it to files")
        text = text[1:]
    if not text.strip():
        report.unreadable("the message is empty")
        return report
    if len(text.encode("utf-8", "replace")) > LIMIT:
        report.unreadable("larger than 256 KB; not read")
        return report

    # Positions come from the text as written. Anything a report line quotes comes
    # from the masked copy, so no line can repeat a secret.
    safe = mask(text)
    _check_placeholders(safe, received, report)
    data: object = None
    if jsonerrors.looks_like_json(text):
        report.format = "json"
        try:
            jsonerrors.parse(text)
        except jsonerrors.JSONFailure as failure:
            try:
                if received:
                    raise failure
                jsonerrors.parse(jsonerrors.quote_numbers(text, positions=True))
            except jsonerrors.JSONFailure as error:
                report.unreadable(f"not valid JSON: {error}")
                if not received and safe == text:
                    candidate = jsonerrors.repair(text)
                    if candidate != text and mask(candidate) == candidate:
                        try:
                            jsonerrors.parse(jsonerrors.quote_numbers(candidate))
                        except jsonerrors.JSONFailure:
                            pass
                        else:
                            report.fix = candidate
                return report
            data = jsonerrors.parse(jsonerrors.quote_numbers(safe))
            report.notes.append("valid JSON once TradingView fills in the numbers")
        else:
            data = jsonerrors.parse(safe)
            report.notes.append("valid JSON; TradingView sends it as application/json")
    else:
        try:
            jsonerrors.parse(text)
        except jsonerrors.JSONFailure:
            report.notes.append("plain text, not JSON; TradingView sends it as text/plain")
        else:
            report.format = "json"
            data = jsonerrors.parse(safe)

    found = fields.from_json(data) if report.format == "json" else fields.from_text(safe)
    report.symbol, report.action, report.size = found
    _check_fields(report)
    return report
