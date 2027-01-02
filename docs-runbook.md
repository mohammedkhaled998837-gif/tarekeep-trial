# Runbook

How an operator keeps the pool straight week to week. Every command here is
documented in the README; this page is about when to run which one.

## When stock comes back damaged

- `movements damage --type CRATE --quantity 3 --party ACME` takes damaged pooled stock
  out of service: the party stops paying the deposit on it, so the statement shows the
  refund, and the count stays out of the pool until somebody looks at it.
- `movements release --type CRATE --quantity 2` puts the repaired crates back on the
  site; `movements scrap --type CRATE --quantity 1` destroys them.
- `reports quarantine` shows both sides: serialised containers with the day they went
  in, and pooled stock still waiting, which is damage less what was released or
  scrapped.

## When the deposit money moves

- `parties settle PARTY --amount 50.00 --collected` when the customer pays a deposit
  at the counter, and `--refunded` when it is handed back. A refund beyond what is
  held is refused: that is either a missing collection or a refund to the wrong party.
- `parties settlements PARTY` shows the movements and, under them, the three numbers
  that matter: what is held, what is still owed back, and the difference. A party
  whose difference is negative is owed more deposit than the operator is holding.
- `parties show PARTY` carries the same cash position beside the holding.
- `reports settlements --from --to` is the month's cash: collected, refunded, net,
  per party. It reconciles the deposit liability the statements report with the money
  that actually moved.

## At the end of the month, on promises

- `reports promises --by-day` shows the same promises by pickup day, which is how a
  staffing question is asked.
- `reports promises --from --to` reads the promises whose pickup day fell in the
  period: how many were kept, broken, dropped and still open, per party, with the
  kept share of the ones that are settled. A broken promise is capacity that was
  held for somebody who never came, which is the number to take to the customer.
- Open promises are left out of the kept share on purpose: a promise whose day has
  not come is neither kept nor broken, and counting it as broken would make every
  fresh month look bad.

## When a customer says a statement is wrong

- `statements dispute STM --reason "..."` records the claim against that statement.
  One dispute stands per statement at a time; a second claim while one is open is
  the same conversation.
- Check the dockets first: `containers history SERIAL`, `movements list --party`,
  and `reports day` for what was entered late. Most claims are a return that was
  never written down.
- `statements resolve DSP --rejected --note "..."` when the statement holds, or
  `--upheld` when the customer is right. Upholding does not rewrite the figures: it
  records the decision and tells you the statement still needs replacing.
- `statements supersede STM --dispute DSP` produces the corrected statement, which
  is what actually reaches the customer, and carries the claim and the decision into
  the reason rather than asking for it to be typed again. The dispute records which
  statement answered it, so the follow-up list empties by itself. `--reason` is for a
  correction nobody claimed.
- `statements disputes --status open` is the queue, and `reports overview` counts it
  with the rest of what wants a person.

## When a customer negotiates a price

- `parties rate PARTY TYPE --deposit 6.50 --from 2026-12-01` records what that one
  customer pays for that one crate from that day. The type's own rate stays the
  default for everyone else.
- `parties rates PARTY` is the history: what was agreed, from when, and why. It is
  append-only, so a new deal is a new line dated today, never an edit of an old one.
- `parties show PARTY` names the price the customer pays for each crate it holds,
  and whether that price is an agreed one or the list price, so a renewal
  conversation starts from the same number the invoices do.
- Everything charged after the agreement's date uses it: the deposit the issue
  opens, the value the statement reports, and the liability the exposure report
  adds up. Nothing has to be re-priced after the fact.

## Before promising stock

- `reservations capacity` says, per crate type, what is on site, what is already
  promised and what is genuinely free. Take a new order from the free column, not
  from the on-site column: the difference is somebody else's promise.
- `reservations add PARTY TYPE --quantity N --pickup DAY` writes the promise down.
  It is refused when the free pool cannot carry it, and the refusal names the
  number that would have fitted.
- `reservations list` before the trucks arrive: soonest pickup first, with the
  days left. A promise whose day has passed is either collected
  (`reservations fulfil`) or dropped (`reservations cancel --reason`).
- When the truck actually loads, `movements issue --reservation REF` closes the
  promise in the same entry. If the party, type or count differ from what was
  promised the issue is refused and nothing is written, which is the moment to
  correct the promise rather than to argue with it later.
- `reservations expire` at the end of the week writes down the promises nobody
  kept. Capacity is withheld only while a promise stands, so this is housekeeping
  that keeps the free column honest rather than a rule the pool depends on.

## Daily

- `reports overview` first: it says what the pool holds and, at the bottom, what
  wants a person today — an open count, a late change, a stale statement, a
  holding past the write-off window. Each line names the command that answers it.

- Record movements as they happen. A docket entered the same day is a docket
  someone can still check; a docket entered from memory a month later is a guess.
- `reports handover --on 2026-12-27` at a shift change: the day's traffic, its corrections,
  the caps set aside, the refunds paid and what is still owed back, on one page.
- `reports day` at a handover now names the corrections the shift made, which is the part
  of a day's work that is easiest to leave unmentioned.
- `reports day` at the end of a shift: what was entered today and what was dated
  today are two different lists, and the gap between them is the docket someone
  typed late. It carries the deposit cash the same way - collected less refunded,
  entered against dated - so the till and the docket list are one page.
- `containers history SERIAL` when a customer disputes a charge: it shows every
  movement that container was part of, with the docket reference and who signed.
- `movements transfer ... --over-cap "carrier pickup"` when a hand-over has to go past the
  receiver's cap: the same reason-on-the-record rule as an issue.
- `reports trail --actor "Nadia Fouad" --since 2026-03-01` — what one person signed in a
  month, which is the first question of any review.
- `reports reversals --by-actor` — who corrects the most, which is what a supervisor looks
  at before deciding where the training goes.
- `reports reversals --from 2026-12-01` — every movement that was corrected this month, with
  the docket it corrects, who signed it and why.
- `reports overrides --by-actor` — who sets the caps aside, counted, before a credit review.
- `reports overrides --from 2026-12-01` when the owner asks what was let past the caps
  this month: who signed it, for which customer, and why.
- `movements issue ... --over-cap "owner approved"` when the cap has to give: the reason
  and the signer are written on the movement, so the decision is auditable instead of the
  cap being broken by hand.
- `movements list --min-qty 40` finds the large handovers; pair it with `--party` when
  the question is about one depot.
- `movements list --over-cap` lists only the issues that were let past a cap, which is the
  list to take into a credit review.
- `types rates CRATE --out rates.csv` and `parties limits ACME --out caps.csv` hand the two
  histories to whoever asks for them without anyone retyping a price.
- `movements list --corrected` shows only the corrections, which is the list a supervisor
  reads before signing off a shift.
- `movements list --actor NAME --kind issue` reviews one person's entries of one
  kind, which is the check a supervisor does before signing off a shift.
- `movements list --limit 50` at the end of the day catches the entry that was
  signed by the wrong actor or booked on the wrong date.

## Weekly

- `reports exposure --as-of 2026-11-30` is the same figure a closed month reported, read on
  the day it closed rather than today.
- `reports exposure --by type` answers the other half of the question: how much
  deposit is tied up in kegs against crates, which is what decides what to buy.
- `parties show CODE` says what is refundable, when the cap in force started and why, which
  is the answer to "why did you refuse me in March".
- `parties account CODE --from DATE --to DATE` now says what is refundable and which runs
  paid the customer in the period, which is the answer to "you still owe me".
- `parties show CODE` for one customer: containers held, deposit value, cap and
  the room left before the next issue is refused.
- `reports exposure` — the deposit liability by customer; add `--out FILE.csv`
  when the accountant wants the same numbers in a spreadsheet. A balance that jumped
  usually means a return was never recorded.
- `reports quarantine` — what is sitting in quarantine and since when. A crate
  that has waited six weeks is either scrap or a release nobody recorded, and
  both cost money.
- A back-dated issue is checked against the cap in force on its own day, so entering a
  docket late is refused or allowed for the reason it would have been at the time.
- `types rate KEG50 --deposit 35.00 --note "supplier increase"` — the note travels with
  the price, so a customer asking why last year's kegs cost more gets an answer from the
  ledger rather than from someone's memory.
- `parties limit CODE --deposit-limit 500.00 --note "annual review"` — the note is what
  `parties limits` shows when a customer asks why an issue was refused in March.
- `reports payouts` says whether each run was reversed, which is the difference between
  "we paid it" and "we paid it and took it back".
- `parties reverse-pay-out RUN --reason "wrong month"` when a run went out on a bad list:
  every refund in it is corrected, and the cash position goes back to where it started.
- `reports payouts --since 2026-12-01` when the accountant asks whether the December run
  went out: the runs, what each paid, and the total.
- `parties pay-out --min 50.00 --note "December run"` after reading the payout list:
  it writes one refund per party and one row that says the run went out. `--dry-run`
  first, and `parties pay-outs` afterwards for the record.
- `reports payables` — the same money aged: who has been waiting longest, in the buckets
  the deposit ageing report uses, so a six-month-old refund is visible as one.
- `reports refunds --party ACME`, and the same flag on `payables`, `overrides` and
  `reversals`, answers the whole money conversation about one customer.
- `reports refunds --min 50.00` before a payout run: who is owed money back, how much,
  and the day their oldest unreturned payment came in. Money held for months is a
  customer who will ring, and the date is the part a balance cannot tell you.
- `reports overview` first thing: it now carries the refundable balance and the day's
  corrections, so the two questions a counter asks are on the same screen.
- `reports reconciliation --as-of 2026-11-30` reconciles a month that has already closed:
  cash and stock read on the same day, so the gap means what it says.
- `reports cash --months 3` at a month end: cash held against deposit owed, per month,
  which is the gap someone has to explain. A gap that opens in one month is a return
  whose refund never went out, or a deposit taken before the stock left.
- `reports headroom --over` — the parties already past their cap, with the day the cap
  started, which is the line to ring about before the next issue.
- `reports headroom --as-of DATE` — the cap each party had that day, not the one it has
  now. It is the answer to "why was that issue refused?" after a cap has been raised.
- `reports revaluation KEG50 --rate 35.00` before announcing a price: the book stays
  at the rate each lot went out at, so this prices the same quantity at the new rate
  and shows what the holding would be worth. It writes nothing.
- `reports liability --as-of DATE` — what the deposit owed on that day, per party
  and type. Exposure is today's number; this is the one an auditor asks for when
  the question is about a closed period, and it will not match today if anything
  came back since.
- `reports losses --from DATE` — where containers were lost, damaged or scrapped
  in the period, by party and type, valued at the rate each lot carried. That is
  the list to take to a customer whose yard keeps swallowing kegs.
- `reports ageing --by party` — the same buckets per customer, which is who to
  ring first. `--by type` answers it for the stock instead.
- `reports ageing` — anything drifting into the older buckets is a conversation
  with that customer before it becomes a write-off.
- `reports activity --since DATE` — what actually moved this week, by day and by
  actor. A quiet week with a busy customer is the same signal as a jump in
  exposure, seen earlier.

## Monthly

- `statements generate --party CODE --from ... --to ...` for every trading party.
  Statements refuse to overlap, so a period can only be issued once.
- `statements list --party CODE` to confirm what was issued.
- `periods close --from ... --to ... --note "..."` once the month's figures have
  gone out. A movement dated inside a closed month is refused, so a correction
  cannot land behind numbers someone already reconciled.
- A deposit rate change dated inside a closed month is refused too, so a rate
  correction belongs to the open month.
- `db verify` checks that every statement adds up to its own lines, that no
  movement sits inside a closed period, that every movement still has the audit
  event that recorded it, that each lot is its issue less what its movements took,
  that the pool balances still equal the movements behind them, and that no party was
  handed back more deposit than it paid in; a finding there means something wrote
  around the tool.
- `periods review --from ... --to ...` before closing: movements, statements
  issued, count sessions still open, and late changes in one screen. It answers
  "ready to close" with `no` while a statement is missing or a count is open.
- `periods changes` before the next close: every movement dated inside a period
  but recorded after it was closed. That is the list to hand to whoever received
  the statement, and it is empty when nothing slipped in.
- Correcting a movement whose month is already closed: `movements reverse ID
  --reason "..." --on DATE` books the reversal in the open month. Reopen the old
  month only when the reported figures themselves were wrong.
- `periods reopen ID --reason "..."` when a closed month really must change. The
  reopen is recorded with who did it and why, and the month is closed again
  afterwards.
- `statements show ID` ends with `current no` when a movement landed in its
  period after it was generated. That is the supersede case, and the line names
  how many movements and when the last one was recorded.
- `reports reconciliation [--only-differences] [--out FILE.csv]` puts the cash the
  settlements record against the deposit the lots say is owed, per party, with the
  difference: the number a month-end starts from, in one page instead of one party
  at a time.
- `reports summary --from ... --to ...` reads the month end to end: opening and
  closing balance, what moved, statements issued, losses, and anything that landed
  after a close. It is the page to sign before the period is closed.
- `reports activity --since ... --until ...` reads a period's traffic and its deposit
  cash together: movements by day, actor and kind, then collected, refunded and net,
  per party.
- `statements render-all --from ... --to ... --out FILE.html` renders the whole
  run in one document: an index of who owes what, then a page per party, one
  statement per printed sheet.
- `statements render ID --out FILE.html` produces the page to send the customer:
  one self-contained file, no external stylesheet or script, so it opens in a
  browser, an email preview and a print dialog the same way.
- `statements stale` lists every issued statement a later movement has made out
  of date, which is the work list after a month was reopened.
- If a statement is wrong, `statements supersede ID --reason "..."`: the original
  stays on record as superseded and the replacement carries the current ledger.
- `parties merge DUPLICATE KEEP --dry-run`, then `--confirm`, when one customer was
  entered twice. The statements of both stay valid, each for the stock its own record
  had; the first correction afterwards replaces them with one page for the customer.

## Quarterly (or per the operator's terms)

- `reports aged-loss --as-of DATE` to preview what the write-off window would
  charge. The preview writes nothing.
- `reports aged-loss --as-of DATE --apply` once the preview is accepted. A second
  run on the same day finds nothing, because the lots are already consumed.
- `reports set aged_loss.days 90` changes the window; it applies to the next run.

## Monitoring an unattended installation

- `db healthcheck` exits `0` only when the ledger opens, sits at the current
  schema and passes its own audit. The image's `HEALTHCHECK` runs it, so a
  container that drifts is restarted rather than left serving wrong answers.
  The same command is what a cron job or an uptime check should call.
- `TAREEKEEP_SENTRY_DSN` (or `SENTRY_DSN`) sends an unexpected crash to an error
  tracker, with the command line and the package version and nothing from the
  ledger. It needs the optional extra: `pip install 'tarekeep[telemetry]'`. Set
  it for unattended runs, where a traceback would otherwise land in a mailbox
  nobody reads; leave it unset and nothing leaves the machine.
- `ledger metrics --out /var/lib/node_exporter/textfile/tarekeep.prom` writes the
  pool's numbers in Prometheus text exposition format, which is what a node
  exporter's textfile collector reads. Run it from the same cron entry as the
  nightly backup. Without `--out` it writes to stdout, so a pipeline can scrape
  it directly. The series are container counts by state, deposit value
  outstanding, movements recorded (all time and since `--since`, 30 days back by
  default), the schema version and the last movement's timestamp.

## Handing the ledger to someone else

- `ledger backup FILE` is the copy to keep: it is verified and restorable.
- `ledger export --out FILE` is the copy to hand over: every table as JSON, with
  the schema version that gives the columns their meaning. An auditor reads it in
  a spreadsheet; a migration script reads it as data. It is not a backup, because
  it does not carry the file's own guarantees.

## Opening a new ledger

- `ledger import-types FILE`, then `ledger import-containers FILE` with the
  serials on hand, then `ledger import-parties FILE`, then `ledger
  import-movements FILE` for the history the spreadsheet holds. Only intake,
  issue and return are imported: a loss or a transfer is a decision someone made,
  not a line to copy. Every import reports the
  line number of each row it refused, and a file with a refused row writes
  nothing: correct those lines and import the whole file again.
- A movement file that was already imported is refused row by row. Only when a row
  really is a second movement, pass `--allow-duplicate`.
- `--dry-run` on any import validates the file and writes nothing.

## Physical counts

- `counts open --type CRATE` at your own site, or `--at-party CODE` at a
  customer's.
- `counts record ID --type CRATE --counted N` per type, or `counts import ID FILE`
  with a `type,counted` CSV when the sheet was filled on paper.
- `counts close ID` once every line is counted; the variances freeze.
- `counts post ID` books them — and needs a different actor from the one who
  opened the count.

## Backups

- `ledger backup /path/to/ledger-YYYY-MM-DD.sqlite` writes a consistent snapshot
  and reads it back before reporting success. The destination must not exist, so
  a backup never overwrites the previous one.
- `ledger verify /path/to/file.sqlite` checks a copy at any time.
- `ledger restore /path/from.sqlite /path/to/new.sqlite` materialises a verified
  copy at a new path. Restoring never writes over a live ledger: swap the files
  yourself once you are sure.

## When a docket was entered wrongly

- `movements show ID` first: see the containers, the lots and the signature.
- `movements reverse ID --reason "..."` records the opposite movement, naming the
  original: an issue, a return, or a transfer (which puts the stock and the deposit
  back with the party that sent it). It is refused once anything else has touched
  those containers or lots, because by then the correction is a new fact, not an undo.
- Never delete a movement: the reversal plus the original is the record. The reversal
  cannot be dated before the movement it undoes (`movement.reversal_before_original`):
  it takes the original's date by default, or the open month when that month is closed.
- Deposit money is corrected the same way: `parties reverse-settlement ID --reason "..."`
  writes the opposite settlement, naming the receipt it corrects, so the cash position
  nets to the right figure and both entries stay in the list. `parties settlements
  PARTY` shows the pair: the `CORRECTS` column names the receipt a correction was
  written for, so a collection and its refund are never read as two separate events.
  A correction dated before the receipt it corrects is refused
  (`settlement.reversal_before_original`): the default is the original's day, and a
  closed month takes the open one.
- Closing a day: `reports day` prints one line when part of the day's cash was a
  correction, and `reports settlements --from ... --to ... --corrections` gives the
  parties whose figures were fixed in a period.
- Answering "what was corrected": `reports corrections --from ... --to ...` lists every
  correction with the receipt it cancels and the reason, and `--out` gives the auditor
  the same rows as CSV. One receipt is corrected
  once, and the correction is booked in the open month when the original's month is
  already closed (`--on DATE`).

## When something looks wrong

1. `db status` — is this the ledger you think it is, and what schema is it on?
2. `ledger verify` on the most recent backup.
3. Read the audit trail for the record in question; every change is signed with
   the actor, the time and the before/after images.

## Reaching a customer

`parties contact ACME --phone +201000000000 --email accounts@acme.example` records how the
depot reaches a party; an empty value clears a detail that has gone stale, and
`parties show` prints both.
