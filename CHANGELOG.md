# Changelog

## 0.3.0 (2026-12-29)

- Show JSON corrections with check, including mixed numeric and text placeholders.
- Recognize named plots and flag missing titles and indicator/strategy mismatches.
- Check webhook URLs, sustained trigger rates and receiver content types offline.
- Add --one-line and --json with the existing 0/1/2 exit codes.

## 0.2.0 (2026-12-29)

- Recognize more trade actions, including `open`, `sell_short`, `BTO` and `STC`.
- Report a missing size as a note instead of a problem.
- Keep what already arrived when a sender stalls mid-message.
- Reject a chunked body whose chunks aren't separated correctly.
- Four example messages with the tool's real output.

## 0.1.0 (2026-12-29)

- Record incoming webhook messages with `listen` and optionally forward them.
- Inspect an alert with `check` and review recorded deliveries with `explain`.
