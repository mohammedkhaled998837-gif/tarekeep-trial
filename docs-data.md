# Data, logging and egress

## What the ledger stores

One SQLite file, created `0600`. Inside it:

| Data | Why it is there |
| --- | --- |
| Actors, their roles and active flag | Who may sign a change |
| Parties: code, name, role, active flag, deposit cap | Who the containers move between |
| Container types and their deposit rate history | What a deposit is worth, and from when |
| Containers: serial, type, state, holder, acquisition and retirement dates | Where each serial-tracked container is |
| Movements: kind, type, quantity, both locations, date, reference, note, actor, timestamp | What happened |
| Deposit holdings and their consumptions | What is owed back, at which rate, and what a movement took |
| Pooled balances | How many bulk containers sit at each location |
| Deposit settlements, and the receipt each correction cancels | What deposit money actually moved, and which wrong entry a correction was written for |
| Statements and their lines | What was issued to a party, and what it was built from |
| Count sessions and their lines | What was counted against what was expected |
| Settings and write-off runs | The operator's policy and every run of it |
| Audit events | Who changed what, when, with before and after images |

The tool stores no credentials, no card data, no personal data beyond the party
name an operator types in, and no contact details.

## What is logged

Off by default. `--log-level` turns on one JSON object per line on stderr:

```json
{"command": "movements issue --type KEG50", "duration_ms": 12, "event": "command finished", "level": "info", "logger": "tarekeep", "status": 0, "time": "2026-12-27T09:00:00+0200"}
```

A refusal logs the error code, never the ledger contents:

```json
{"code": "party.limit_exceeded", "event": "command refused", "level": "error", "logger": "tarekeep", "time": "..."}
```

The command line itself is logged, which can include a party code or a serial
number. Nothing else about a record is written to a log file, and stdout is
reserved for the payload a caller asked for.

## What leaves the machine

Nothing. The tool makes no network calls: no telemetry, no crash reporting, no
update check, no licence call. Dependencies are ordinary Python packages
installed from the lockfile, and CI is the only place that fetches anything.

## Backups

`ledger backup` writes a copy through SQLite's snapshot API and reads it back for
integrity before reporting success. The destination must not exist, the file is
created `0600`, and `ledger restore` never writes over a live ledger: it
materialises a verified copy at a new path and the operator swaps files.

## Retention

The ledger is append-only where it matters: audit events, deposit rates,
statements and movement records are never rewritten in place. A record is
superseded rather than edited, and a superseded statement stays readable with a
signed reason. Deleting the file deletes everything; that is the only supported
way to remove data, and it is the operator's decision.
