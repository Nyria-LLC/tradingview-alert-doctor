"""Facts about TradingView, each with the help page it was read from."""

CHECKED = "2026-12-29"

_HELP = "https://www.tradingview.com/support/solutions/"
WEBHOOKS_PAGE = _HELP + "43000529348-how-to-configure-webhook-alerts/"
ERRORS_PAGE = _HELP + "43000776894-what-do-errors-mean-when-sending-webhooks/"
RESEND_PAGE = _HELP + "43000735201-webhook-resubmission/"
PLACEHOLDERS_PAGE = _HELP + "43000531021-how-to-use-a-variable-value-in-alert/"
INTRO_PAGE = _HELP + "43000520149-introduction-to-tradingview-alerts/"
TOO_OFTEN_PAGE = _HELP + "43000690939-alert-was-triggered-too-often-and-stopped/"
SCRIPT_ERROR_PAGE = _HELP + "43000800551-my-alert-stopped-because-of-a-script-error/"
EXPECTED_PAGE = _HELP + "43000800552-why-did-my-alert-trigger-or-not-trigger-when-i-expected/"
FREQUENCY_PAGE = _HELP + "43000474415-differences-between-alert-frequencies/"
STRATEGY_PAGE = _HELP + "43000481368-strategy-alerts/"

# The addresses TradingView sends webhooks from: WEBHOOKS_PAGE, read on CHECKED.
WEBHOOK_ADDRESSES = frozenset({"52.89.214.238", "34.212.75.30", "54.218.53.128", "52.32.178.7"})

# Placeholders listed on PLACEHOLDERS_PAGE. {{plot("Name")}} is handled separately.
NUMERIC_PLACEHOLDERS = frozenset(
    {"close", "open", "high", "low", "volume"}
    | {f"plot_{n}" for n in range(20)}
    | {
        "strategy.position_size",
        "strategy.order.contracts",
        "strategy.order.price",
        "strategy.market_position_size",
        "strategy.prev_market_position_size",
    }
)
TEXT_PLACEHOLDERS = frozenset({
    "ticker",
    "exchange",
    "time",
    "timenow",
    "interval",
    "syminfo.currency",
    "syminfo.basecurrency",
    "strategy.order.action",
    "strategy.order.id",
    "strategy.order.comment",
    "strategy.order.alert_message",
    "strategy.market_position",
    "strategy.prev_market_position",
})

# (what to check, the page that says so)
NEVER_LEFT = (
    ("Is the alert still active? It stops at its expiration date.", INTRO_PAGE),
    ("Did it trigger over 15 times in 3 minutes? TradingView stops it.", TOO_OFTEN_PAGE),
    ("Does it show 'Stopped - Calculation error'? The script failed.", SCRIPT_ERROR_PAGE),
    ("A 'Once only' alert fires one time and no more.", FREQUENCY_PAGE),
    ("A Crossing alert needs price to cross the level, not touch it.", EXPECTED_PAGE),
    ("Strategy alerts only fire for orders executed in realtime.", STRATEGY_PAGE),
)
NEVER_ARRIVED = (
    ("Read the 'Webhook status' column in TradingView's alert log.", WEBHOOKS_PAGE),
    ("Is the webhook URL set on this alert, with no typo?", ERRORS_PAGE),
    ("Outside a notification schedule, the log records it but sends nothing.", EXPECTED_PAGE),
    ("Is 2-factor authentication on? Webhooks need it.", WEBHOOKS_PAGE),
    ("Only ports 80 and 443 work. Other ports are rejected.", WEBHOOKS_PAGE),
    ("The address needs IPv4. IPv6 isn't supported.", WEBHOOKS_PAGE),
    ("localhost and private addresses can't be reached. Use a public one.", ERRORS_PAGE),
    ("Does your firewall allow " + ", ".join(sorted(WEBHOOK_ADDRESSES)) + "?", WEBHOOKS_PAGE),
    ("The answer must be 2xx. A redirect or 4xx counts as failed.", ERRORS_PAGE),
    ("Answer within 3 seconds. A timed-out webhook isn't sent again.", RESEND_PAGE),
)
