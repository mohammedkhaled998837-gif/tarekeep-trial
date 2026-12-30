# Architecture

`tarekeep` is one Python package in four layers. A layer may call the one
below it; nothing calls upward.

```
cli/        parse arguments, call the domain, format the result
domain/     the rules: what may happen, and what it costs
store/      SQLite: schema migrations, transactions, query helpers
spec/       the vocabulary and the record declarations
```

## Layers

- **spec** holds the closed vocabularies (`enums.py`) and the frozen dataclasses
  that cross boundaries (`models.py`). Each record knows how to render itself as
  the JSON object the CLI emits, so the wire shape has one home.
- **store** owns the database handle, the append-only migration chain, the
  transaction boundary and the query helpers. Values are always bound
  parameters; identifiers only ever come from a closed allowlist.
- **domain** owns every rule. It receives an `Actor`, a `Clock` and an open
  connection, and it never prints.
- **cli** parses, calls one domain function, and formats. Renderers format only;
  no derivation lives there.

## Transaction model

The connection runs with `isolation_level=None`, so every write is an explicit
transaction. The outer transaction opens with `BEGIN IMMEDIATE`, which takes the
write lock before the first read of a check-then-write rule: two operators
cannot both see a container as available and both issue it. Nested calls join
the outer transaction through a savepoint, so a command that calls three domain
functions writes once and rolls back once.

## Schema

The chain is validated before anything runs: versions must be unique and
contiguous from one, a database recorded ahead of this build is refused rather
than opened, and each migration's statements are applied in one savepoint with
its registry row.

| Table | Holds |
| --- | --- |
| `sequences` | The next number per identifier prefix |
| `actors` | Who may sign changes, and what role they hold |
| `parties` | Customers, carriers and depots |
| `container_types` | The kinds of container and their counting model |
| `deposit_rates` | Append-only deposit price history per type |
| `containers` | Serial-tracked containers and their state |
| `movements` | One signed transaction per change |
| `movement_containers` | Which containers a movement touched |
| `deposit_holdings` | Open deposit lots: quantity, rate, issue date |
| `holding_consumptions` | Which movement took how much of which lot |
| `pool_balances` | Counts per location for pooled types |
| `statements`, `statement_lines` | Issued statements and the movements behind them |
| `settings` | Operator policy values |
| `aged_loss_runs` | Every write-off run, dry or applied |
| `audit_events` | The signed change log |

## The deposit ledger

An issue opens a holding: a quantity, the rate in force that day, and the date
it left. Returns, transfers, damage and losses consume holdings oldest first and
record how much of which lot they took. That is what makes a refund at the rate
actually charged possible, and it is why a balance is never a single number
someone can quietly adjust.

## Reconciliation

A statement sums the movements in its period and separately checks each
movement against the holding rows behind it: a return of three kegs must have
consumed three, an issue of three must have opened three. A movement written
without touching the deposit ledger is refused with `statement.movement_mismatch`
instead of being folded into a plausible total.

## Time

Domain code never reads the wall clock. It receives a `Clock`; the CLI passes
`SystemClock` or, with `--at`, a `FixedClock`. Movement dates are calendar dates
in the operator's working day; audit timestamps are UTC with seconds precision.
