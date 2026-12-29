# alert-doctor

My TradingView alert fired. Why was no order placed?

A command line tool for Python 3.10 or later. It uses the standard library only and works with any broker tool or your own script. It sends nothing anywhere unless you pass `--forward`.

- **Did it arrive?** `listen` records every alert that reaches you.
- **Can a machine read it?** `check` reads one message and says what's wrong.
- **Where did it stop?** `explain` reads the log and tells you.

## Install

```sh
pipx install git+https://github.com/Nyria-LLC/tradingview-alert-doctor
```

Or from this folder:

```sh
pipx install .        # adds the alert-doctor command
pipx run . check "buy 1 AAPL"   # or run it without installing
```

`python -m alert_doctor` also works from this folder.

## Examples

Run `python -m alert_doctor check examples/indicator.txt` from this folder.
Each output below comes from running `check` on the linked message.

| Alert | Message | Output |
| --- | --- | --- |
| TradingView strategy | [JSON](examples/tradingview-strategy.json) | [Result](examples/tradingview-strategy.output.txt) |
| TradingView indicator | [Template](examples/indicator.txt) | [Result](examples/indicator.output.txt) |
| Discord call | [Text](examples/discord-call.txt) | [Result](examples/discord-call.output.txt) |
| Option order | [JSON](examples/option-order.json) | [Result](examples/option-order.output.txt) |

## listen

```sh
alert-doctor listen --log alerts.jsonl --forward http://127.0.0.1:9000/order
```

It reads the body, answers 200, then prints and stores one record per alert. `--forward` passes the same body on and records the answer. `--port` defaults to 8787.

Three test posts from the same computer, to a receiver that rejects every POST:

```text
Listening on 127.0.0.1 port 8787. Ctrl+C stops.
Writing each alert to alerts.jsonl
Forwarding to http://127.0.0.1
2026-12-29T11:14:57.299Z  100 bytes  application/json
  from 127.0.0.1 (not a TradingView address)
  0.299 s since timenow
  {"symbol":"BTCUSD","action":"buy","qty":0.05,"timenow":"2026-12-29T11:14:57Z","secret":"***"}
  forward: 501 in 29 ms
2026-12-29T11:14:59.417Z  100 bytes  application/json
  from 127.0.0.1 (not a TradingView address)
  2.418 s since timenow
  {"symbol":"BTCUSD","action":"buy","qty":0.05,"timenow":"2026-12-29T11:14:57Z","secret":"***"}
  forward: 501 in 25 ms
2026-12-29T11:15:00.527Z  48 bytes  text/plain
  from 127.0.0.1 (not a TradingView address)
  {"symbol": "AAPL", "action": "sell", "qty": 10,}
  forward: 501 in 29 ms
```

`{{timenow}}` is precise to the second, so read that delay as give or take a second. `{{time}}` is the bar's time, not the time the alert fired.

## check

Give it the message, a file holding it, or `-` for standard input.

```sh
alert-doctor check '{"symbol": {{ticker}}, "action": "buy"}'
```

```text
format: json
note: {{ticker}}: TradingView fills this in when the alert fires
PROBLEM: not valid JSON: line 1, column 13: unquoted placeholder {{ticker}}; TradingView fills in text, so write "{{ticker}}"
1 problem(s)
```

Exit code 0 means clean, 1 means problems, 2 means it couldn't run. A clean message is readable and names a symbol and an action. A missing size is only a note, since many tools set it themselves. Plain text can be clean, such as `buy 1 AAPL`. Finding these in plain text is a best guess.

## explain

```sh
alert-doctor explain alerts.jsonl
```

```text
arrived (UTC)             from       readable  copy  forward  stopped at
2026-12-29T11:14:57.299Z  127.0.0.1  yes       no    501      refused by the receiver
2026-12-29T11:14:59.417Z  127.0.0.1  yes       yes   501      refused by the receiver
2026-12-29T11:15:00.527Z  127.0.0.1  no        no    501      not readable

Why:
  1. 2026-12-29T11:14:57.299Z: it answered 501
  2. 2026-12-29T11:14:59.417Z: it answered 501
  3. 2026-12-29T11:15:00.527Z: not valid JSON: line 1, column 47: trailing comma before a closing bracket

These came from a local address: a tunnel, a proxy or your own test. I can't tell which were TradingView's.
```

A copy is the same body again within 60 seconds; change that with `--window`. Use `--since 2026-01-31T14:30:00Z` to look only at the time your alert fired.

When nothing arrived, it prints a checklist instead. One part covers "never left TradingView", the other "never arrived". Each line links the TradingView help page behind it.

## Limits

- TradingView only sends to ports **80 and 443**, over IPv4. It needs a **public address**.
- Two free ways to get one:
  - Forward port 80 on your router to port 8787 on this computer and add `--host 0.0.0.0`. This needs a public IPv4 address from your internet provider.
  - Use a free tunnel that gives a public address and points it at port 8787. TradingView says tunnels often cause intermittent errors.
- `listen` speaks plain HTTP. For HTTPS, put a tunnel or proxy in front.
- Behind a tunnel or proxy, the sender address isn't TradingView's.
- It listens on this computer only. For a forwarded router port, add `--host 0.0.0.0`: it then accepts posts from anyone who can reach it, so stop it when you're done.
- Bodies over 256 KB are cut and not forwarded.
- Values of keys containing `key`, `token`, `secret`, `password` or `passphrase` show as `***`. Secrets under other names are stored as sent.
- `--forward` sends the body unchanged, secrets included.
- TradingView facts were read on 2026-12-29 and can change. See `alert_doctor/tradingview.py`.

## Read more

- [How long an alert takes from the chart to the fill](https://nyria.io/guides/alert-to-fill), measured on 35,705 alerts
- [A webhook answered 200 but no order was placed](https://nyria.io/guides/trading-webhook-200-no-order)

Made by the team at [Nyria](https://nyria.io). The tool doesn't need Nyria and never contacts it.

## Tests

```sh
python -m unittest
```

Loopback results from `tests/test_server.py`:

| Request | Observed result |
| --- | --- |
| Two identical alerts sent with an old `timenow` | Two 200 responses and two records, each over a minute late |
| Two chunks containing `buy ` and `AAPL` | 200 and one body containing `buy AAPL` |
| 1 MiB body | 200, original size recorded, first 256 KiB retained |
| 300,000 bytes with forwarding enabled | No delivery to the local target |
| Three of ten bytes sent before a 10-second stall | 200, three bytes recorded as incomplete, no forwarding |
| Invalid chunk separator | 400 |

## Licence

MIT. See [LICENSE](LICENSE).
