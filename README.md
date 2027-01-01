# tarekeep

Deposit and returnable-container pool accounting for depots, distributors and
their customers.

Beer kegs, dairy crates, bakery trays, gas cylinders and pallets all leave a
depot carrying a deposit and come back weeks later. `tarekeep` keeps that pool
straight: which containers are out, with whom, at what deposit rate, how long
they have been gone, and what the operator owes back when they return.

## What it answers

- How many of each container type are on site, issued, in transit, quarantined,
  lost or scrapped?
- What deposit liability does each customer hold, valued at the rate that was in
  force when the container left, not today's rate?
- Which holdings are old enough to be charged as a loss under the write-off
  window?
- What did this customer's balance do over the statement period?

## Install

```bash
uv sync --locked
uv run tarekeep --version
```

Or build and install the wheel:

```bash
uv build
python -m venv .venv && .venv/bin/pip install dist/*.whl
```

## Run it in a container

```bash
docker build -t tarekeep .
docker run --rm -v "$PWD/data:/data" tarekeep --db /data/pool.sqlite db status
```

The image runs as a non-root user, keeps the ledger on a mounted volume, and
health-checks itself with `db healthcheck`, so a container whose ledger drifts is
restarted instead of answering wrongly. `docker-compose.yml` wraps the same image
with a named volume, so a command needs no mount to remember:

```bash
docker compose run --rm tarekeep db status
```

## Develop

The devcontainer (`.devcontainer/`) has Python 3.12 and uv, and installs the
locked toolchain on creation:

```bash
uv sync --frozen
uv run pytest
```

Editors read `.editorconfig`, so indentation matches the formatter before anyone
runs it.

## First run

The ledger is a single SQLite file. Point at one with `--db` (or `TAREKEEP_DB`);
the default is `./tarekeep.sqlite`, created private on first use.

```bash
tarekeep --db pool.sqlite actors add Counter --role supervisor
tarekeep --db pool.sqlite --actor Counter parties add ACME "Acme North Depot"
tarekeep --db pool.sqlite --actor Counter types add KEG50 "Fifty litre keg" \
  --deposit 30.00 --from 2026-01-01
tarekeep --db pool.sqlite --actor Counter containers register K-1001 --type KEG50
tarekeep --db pool.sqlite --actor Counter movements issue --type KEG50 \
  --party ACME --serial K-1001 --on 2026-01-05
tarekeep --db pool.sqlite reports exposure
tarekeep --db pool.sqlite reports liability --as-of 2026-01-31
```

`reports revaluation KEG50 --rate 35.00` prices what is out at a rate nobody was
charged yet, which is the number to look at before a price change.

`reports exposure` answers what the deposit owes today. `reports liability`
answers the same question for a day in the past, which is a different number:
a keg returned in February does not reduce what was owed on the thirty-first
of January. Both read the same lots and the same rate history, so the two
never disagree about a day they share.

## Collect a deposit and pay it back

Continue in the example ledger above. A second customer takes ten pooled kegs at
30.00 each. Four go missing and six come back. The loss transfers 120.00 to the
depot on 27 November. The six returns release 180.00 for payment.

```bash
tarekeep --db pool.sqlite --actor Counter parties add BETA "Beta Depot"
tarekeep --db pool.sqlite --actor Counter types add KEG "Steel keg" --tracking pooled --deposit 30.00 --from 2026-01-01
tarekeep --db pool.sqlite --actor Counter movements intake --type KEG --quantity 10 --on 2026-11-01
tarekeep --db pool.sqlite --actor Counter movements issue --party BETA --type KEG --quantity 10 --on 2026-11-25 --reference D1
tarekeep --db pool.sqlite --actor Counter parties settle BETA --collected --amount 300.00 --reference R1 --on 2026-11-25
tarekeep --db pool.sqlite --actor Counter movements loss --party BETA --type KEG --quantity 4 --on 2026-11-27
tarekeep --db pool.sqlite --actor Counter movements return --party BETA --type KEG --quantity 6 --on 2026-11-28
tarekeep --db pool.sqlite reports reconciliation --party BETA --as-of 2026-11-28
tarekeep --db pool.sqlite --actor Counter parties pay-out --on 2026-11-29 --dry-run
tarekeep --db pool.sqlite --actor Counter parties pay-out --on 2026-11-29
```

A payout run covers every eligible customer. Check the preview before paying.
For BETA, 300.00 collected less 120.00 forfeited and 180.00 refunded leaves
0.00 held. If a loss happens before collection, a negative balance shows what
the customer still owes. Record the payment with `parties settle --collected`.

- For a found keg, use `movements reverse` with the loss ID and a reason.
  Reversing a loss in a closed month defaults to today. This restores the
  whole loss at its original rates. Record the actual return with `movements return`.
- To put the quantity of a pooled issue right, use `movements correct-quantity` with
  the movement ID, `--quantity` for the correct total and `--reason`. The posting
  defaults to the issue date, or today after closing. The lot keeps its original age.
  Once part of it has come back, only the difference is booked. A decrease uses
  prior additions first, then the original lot and the next open lots in age order.
  An increase first undoes an earlier decrease, at the same prices.
  If the customer has too few left, check the return named in the refusal.
- Use `movements damage` to put yard stock into quarantine. Only the quantity
  waiting on the day can be released or scrapped. Release restores yard stock.
  Scrap removes it from quarantine and reduces the total owned.
- An issue protects other customers' open promises. A supervisor can record
  an exception with `--over-promise "replacement due"`. Use `--reservation`
  on the issue or `reservations fulfil ID --movement MOV` afterwards. A short
  issue needs a note. Use `reservations fulfil ID --by-hand --note "used own stock"`
  to close a promise without issuing stock. These closures are listed separately.
  Cancelling the issue opens the promise again. After its last day it expires instead.
- To correct a future price, use `types withdraw-rate KEG --from 2027-03-01 --reason "decimal point"`
  or `parties withdraw-rate BETA KEG --from 2027-03-01 --reason "decimal point"`.
  Then enter the right price. Only unused future prices can be withdrawn. Each
  type must retain a price. For a price already in force, set a new one on a later day.
- An import that reports bad rows writes nothing. Correct the lines listed and
  import the whole file again.
- For money on the wrong account, use `parties reverse-settlement` with the
  receipt ID and `--reason`, then record it against the correct account.
  Use `--allow-duplicate` only for genuinely separate payments or dockets.
  A manual advance against stock still out requires a written `--note`.
- If a docket changed the balance during a count, a second signer can use
  `counts cancel` with the closed count ID and `--reason`, then start a fresh count.
  `parties show` lists the commands to clear the account in order. After confirming
  the returns and payments, use `statements close` with the open statement ID
  and `--reason` to clear it without creating a receipt.

## Data model

Six things carry the ledger, and everything else is derived from them.

| Table | What it holds |
| --- | --- |
| `actors` | Who may sign a change, and at what role |
| `parties` | Customers, carriers and other depots, with an optional deposit cap |
| `container_types` | Types and dated deposit prices. An unused future price can be withdrawn with a signed reason |
| `containers` | Serial-tracked units and their state |
| `movements` | The append-only log: intake, issue, return, transfer, loss, damage, release, scrap, adjust |
| `deposit_holdings` | One lot per issue, consumed oldest-first by returns, carrying the rate it was issued at |

Statements, ageing, exposure and pool balances are read from those; nothing is
stored twice. A correction is a new movement that names the one it corrects, so
the history of a mistake stays visible instead of being edited away.

## Troubleshooting

| Symptom | What it means |
| --- | --- |
| `error store.locked` | Another process holds the write lock. Retry; the lock is held only for the length of one transaction |
| `error store.migration_failed` | The file was written by a newer version. Upgrade the tool rather than editing the ledger |
| `db healthcheck` says the schema is behind | Run `db migrate`; it applies only the missing versions |
| `error period.closed` | The date falls in a month that was closed. Reopen it with `periods reopen` and a reason, or post to the open month |
| `error movement.serial_unsupported` | The type is tracked by serial, so new stock arrives through `containers register` or `ledger import-containers`, not `movements intake` |
| `error party.limit_exceeded` | The issue would pass the party's deposit cap. Record a return, or raise the cap deliberately with `parties limit` |
| `db verify` reports a finding | Something wrote outside the tool. The finding names the table and row; take a `ledger backup` before touching it |

## Commands

| Command | What it does |
| --- | --- |
| `db status` / `db migrate` / `db verify` / `db healthcheck` | Where the ledger is, what it holds, whether its own invariants still hold, and whether the installation is usable right now |
| `actors add \| list \| show \| rename \| activate \| deactivate` | Who may sign changes |
| `parties add \| list \| show \| rename \| limit \| rate \| withdraw-rate \| rates \| settle \| settlements \| reverse-settlement \| pay-out \| reverse-pay-out \| activate \| deactivate` | Customers, carriers and depots, their deposit cap, the deposit agreed with one party for one container type, and the deposit money actually taken and handed back |
| `types add \| list \| show \| rate \| withdraw-rate \| rates \| rename \| retire \| restore` | Container types and their deposit price history |
| `containers register \| list \| show \| history` | Individual containers, by serial, and every movement one of them took part in |
| `movements intake \| issue [--reservation] \| return \| transfer \| loss \| damage \| release \| scrap \| reverse \| correct-quantity \| list \| show` | What happened to the pool, the trace behind one entry, and the reversal of a wrong one |
| `counts open \| record \| import \| close \| cancel \| post \| list \| show` | Physical counts of pooled stock and the variances they turn up |
| `reservations add \| list \| show \| fulfil \| cancel \| expire \| capacity` | Promises of pooled stock for a pickup day, the capacity they leave free, and the lapse that gives it back |
| `periods close \| reopen \| list \| show \| review \| changes` | The months already reported, the reopen that lets one be corrected, a month's readiness checklist, and what landed after the figures went out |
| `statements generate \| generate-all \| close \| supersede [--dispute] \| dispute \| disputes \| resolve \| stale \| show \| list \| render \| render-all \| export` | Period statements per party, one at a time or for everyone, a printable HTML page for the customer, a CSV of their lines, and the customer's claim that one is wrong with the decision on it |
| `reports overview \| exposure [--party] [--type] [--by party|type] [--out] \| reconciliation [--party] [--only-differences] [--refunds-due] [--out] \| headroom \| ageing [--by bucket|party|type] \| pool \| losses \| quarantine \| summary \| promises \| settlements \| day \| activity \| aged-loss \| settings \| set` | One screen of the whole ledger, exposure, the cash held against the deposit owed with the gap between them, deposit headroom, ageing, pool position, where containers were lost, what is waiting for inspection, one period end to end, which promises were kept, deposit money in and out, every correction with the receipt it cancels, the day book, traffic over a period, the write-off run |
| `ledger backup \| verify \| restore \| metrics \| export \| export-party \| export-movements \| import-parties \| import-types \| import-containers \| import-movements` | Verified copies of the ledger, the pool's numbers as Prometheus text, the whole ledger as JSON, a party's data as JSON, the movement journal as CSV, and the bulk imports that open a new ledger |

An unattended installation can also set `TAREEKEEP_SENTRY_DSN` to send an
unexpected crash to an error tracker (`pip install 'tarekeep[telemetry]'` first);
without it nothing leaves the machine.

Two settings can come from the environment instead of a flag, which is what a
container needs: `TAREKEEP_DB` for the ledger file and `TAREKEEP_LOG_LEVEL` for
the log lines. `.env.example` lists both.

Every command accepts `--json` for the machine payload, `--actor` to sign a
write, `--db` to choose the ledger, `--at` to read the clock at a fixed instant
(useful for replaying a day and for tests), and `--log-level` for the JSON
log lines written to stderr (warning by default; stdout stays clean for the payload).

## Exit statuses

| Status | Meaning |
| --- | --- |
| `0` | The question was answered |
| `1` | The answer is negative or partial: a rule refused the request |
| `2` | The input or the environment could not be used |

Failures print `error <code>: <message>` on stderr, and the same body as JSON on
stdout when `--json` is in force. Codes are stable strings such as
`rule.violated`, `input.invalid_amount`, `container.not_held`,
`statement.overlap`.

## How the money works

- Money is integer cents everywhere. Text is parsed exactly, and a fraction of a
  cent is refused rather than rounded.
- A deposit is a price over time. Each issue records the rate in force that day.
- Returns consume the customer's oldest holdings first, so every container is
  refunded at the rate it was actually charged.
- A transfer hands the sender's oldest lots to the receiver at their original
  rates and dates. The debt moves with the stock and the cash stays on the sender's
  account, so the sender can reclaim the deposit once the receiver holds the stock
  and owes the deposit.
- A loss forfeits the deposit; damage brings the container back and refunds it
  while it waits in quarantine.
- Statements are built from the ledger and checked against the holdings behind
  every movement before they are issued.
- A wrongly entered issue, return, transfer or loss is reversed
  by a signed movement that names the original, and only while nothing else has
  touched the containers or lots involved.
- A party can carry a deposit cap; an issue or a surplus count that would take it
  over the cap is refused instead of quietly exceeding it.
- A cycle count freezes what was found, and posting it turns each variance into
  a movement: a shortfall at a customer forfeits the deposit, a surplus opens a
  holding at the applicable rate. If a loss is still open, reverse it first and
  record any smaller loss. Cancel the stale count and count again.
  The person who counted cannot
  also post the difference.

## Documentation

- [docs-runbook.md](docs-runbook.md): what to run daily, weekly, monthly
- [docs-commands.md](docs-commands.md): every command the parser accepts, with its help line
- [ARCHITECTURE.md](ARCHITECTURE.md): layers, schema, transaction model
- [docs-data.md](docs-data.md): what is stored, what is logged, what leaves the machine
- [SECURITY.md](SECURITY.md): what the audit trail does and does not prove
- [CONTRIBUTING.md](CONTRIBUTING.md): the checks a change has to pass
- [CHANGELOG.md](CHANGELOG.md): what exists right now

## Licence

MIT. See [LICENSE](LICENSE).
