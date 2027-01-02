# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[semantic versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased

## 1.8.1

- Debts for lost stock, merged customers and past months read right again.
- `reports collection-run` lists a customer who lost everything and owes for it. An
  account switched off with a debt is listed too, with the command that opens it again.
- `db verify` and `db healthcheck` no longer fail when a customer was repaid in full and
  lost stock later. A refund of more than was ever collected is still a finding.
- Switching a customer off or retiring a type no longer changes the figures of a past
  day: `summary`, `liability`, `exposure`, `headroom`, `container-value`, `pool`,
  `stock-turns`, `count-coverage`, `revaluation`, `statement-coverage` and the statement
  export keep both, by code. `exposure --as-of` reads `--tag`.
- `parties merge` joins two records that held the same pooled type, and its dry run
  refuses what the merge refuses. Statements that both records had for one month stay
  valid; `statements supersede` replaces them with one page. Schema 32 records which
  account a payment was booked on. It also repairs books merged by an earlier version,
  and gives a cap moved by such a merge back to the record it was set on.
- A quantity corrected after stock had moved counts once, with its difference, on the day
  it was put right. This changes `collection-rate`, `collection-trend`,
  `deposit-summary`, `party-months`, `type-months`, `refund-gap`, the return rates and
  lags, `type-demand`, `issue-size`, `damage-rate`, `stock-turns`, `weekday-load` and the
  return receipt. An issue cancelled in a later month takes
  its charge back in that month.
- `value-trend` counts a return entered late once. `turn-time` leaves out cancelled and
  corrected issues. `serial-holders` leaves out serials that were written off.
  `rate-missing` shows one line for each price a customer holds.
- `movements correct-quantity` downwards no longer asks for the cap or the promises.
- `parties pay-out` pays the smaller of what was due on the day and what is due now, and
  its dry run gives the same answer. `parties reverse-pay-out` works after one of its
  refunds was taken back alone.
- `ledger import-movements` refuses rows that are already booked, with or without a
  docket, and takes `--allow-duplicate`.
- `letters demand` says what is still to pay after payments and losses. A customer who lost
  everything is asked for that deposit and no longer told that nothing is outstanding.
- `letters receipt` refuses a receipt that was taken back. `counts cancel` takes a count
  that is still open. A late return that does not fit names the day it can be booked on.

Changed in 1.8.0 and missing from its notes; the figures since 1.8.0 are right:

- A transfer no longer counts as a new charge in `collection-rate`, `collection-trend`
  and `deposit-summary`.
- HELD in `refund-runway` is the cash held, not the deposit owed.
- `overview`, `container-age`, `quiet-actors`, `turn-time` and `party-payment-speed` read
  the day asked for.
- CSV columns that ended in `_cents` lost the ending and hold decimal amounts:
  `over` and `worst_over` in `cap-months`; `value` in `count-sites`, `count-value`,
  `deposit-months`, `in-transit`, `late-months`, `quarantine` and `serial-holders`;
  `rate` in `count-value`; `short`, `long` and `net` in `count-value-trend`; `closing` in
  `open-statements`, `settlement-lag` and `statement-undelivered`; `cash`, `owed` and
  `excess` in `party-credit`; `charged`, `collected` and `unpaid` in `party-months`;
  `charged` in `type-months`; `rate`, `list` and `gap` in `rate-discount`; `held`,
  `refunded` and `pace` in `refund-runway`; `collected`, `refunded` and `net` in
  `settlement-clerk` and `settlement-method`. In `loss-months`, `cost_cents` is now
  `forfeited`.
- New CSV columns: `forfeited` in `daily-cash`, `deposit-balance`, `reconciliation`,
  `loss-by-party` and `loss-by-type`; `corrections` in `daily-cash`; `lost`, `damaged` and
  `scrapped` in `losses` and `loss-months`; `state` in `payouts`; `by_hand` in `promises`,
  `promise-months` and `promise-parties`.

Released 2027-01-02.

## 1.8.0

- Pooled release and scrap draw only on stock waiting for inspection. Scrap no
  longer takes stock out of the yard twice. On upgrade the yard figure goes up
  by the part of each old scrap covered by quarantine at the time. Any excess
  still comes from the yard. The original movements are unchanged.
- Pool reports separate yard, customer, carrier and quarantine stock. Verification
  checks for overdrawn quarantine and names the return for legacy depot stock.
  Health checks mark only failed checks as failures.
- Loss notices and reports use the deposits on the lots lost. Damage and scrap
  are separate and carry no forfeiture. Return receipts, count valuations and
  stock in transit also use the actual deposit prices.
- Quantity corrections can use the next open lots when the original has come
  back. A later increase first gives back what an earlier correction took, to the
  same lots at the same prices. An issue with a live correction can't be reversed
  before the correction is. A count surplus flags an outstanding loss before
  opening a new lot.
- `types withdraw-rate` and `parties withdraw-rate` withdraw unused future prices
  with a signed reason. `types show` displays the current and next price.
- Issues protect other customers' reservations unless a supervisor signs an
  exception. Fulfilment links to an unused issue made since the promise or
  records a separate manual closure with a note. Cancelling that issue opens the
  promise again, or lets it expire when its last day has passed. A corrected
  quantity keeps the promise on the new docket.
- Aged-loss previews leave no record. Historical previews are excluded from
  totals. Period reviews and unposted counts use the status on the requested day.
- Imports list bad lines and roll back the file. Receipt numbers are checked
  even if the amount differs. Empty payouts take no number. Statement batches
  cover customers only. Clerk messages show money to two decimal places.

- Losses, count shortages and aged write-offs transfer the original deposit to the
  depot. Refunds and payouts now deduct that money. Reversing a loss restores
  the stock and credit on the reversal date.
- After an upgrade this also counts for losses booked before it, in closed months
  too: a customer shown 525.00 refundable, with 60.00 lost, now shows 465.00.
  Check refunds already paid to customers who lost containers.
- `movements correct-quantity` puts a pooled issue right at its original price and
  age, including after a period close. Once part of it has come back, only the
  difference is booked. Late entries affect only the parties involved.
- Pooled stock that arrived by a transfer can be returned or passed on, and a carrier
  holding it no longer fails `db verify`. A transfer to a depot is refused.
- Reports on demand, issue size and frequency, return and damage rates, stock turns,
  weekday load and price changes count a corrected movement once.
- Cancelled receipts and payouts no longer inflate collections or refunds.
  Duplicate receipts and dockets need `--allow-duplicate`, and so does the same amount
  twice on one day without a receipt number. Advances need a reason.
- A second signer can cancel an obsolete count. Customer closure lists the steps
  to clear stock, money and open statements.
- Calendar dates require `YYYY-MM-DD`. Imports accept UTF-8 CSV files with a
  byte order mark. Money columns, filtered totals and scheduled prices now
  match the figures shown on screen.
- The release check reads the contents of every file, not only its date.
- Reports share the checks on their dates and the way they print a table and write its CSV.

## 1.7.1

- `ledger backup` refuses a destination it should never have accepted: the directory has to
  exist (the tool no longer creates one), the name has to be a plain file name rather than a
  formatted string, and a path may not climb out with `..`. A destination that was really a
  Python object repr used to become a directory with that name and a database inside it.
- Two such databases had been committed at the repository root; they are untracked, and
  `.gitignore` now carries the ledger-file and object-repr patterns that should have been
  there from the first commit.

## 1.7.0

- A movement that was undone is no longer counted as a second visit: `movement_records.live_movement`
  is the one definition of "this movement still stands", and the party totals, the monthly tab,
  the quiet-customer lists, the cash view, the closed-period figures, the collection rate, the
  cash flow and the refund queue all read it.
- The cash side follows the same rule. A receipt that was corrected no longer counts as money a
  clerk took, as a month's answer to its charge, as part of a closed period, or as money the
  collection rate calls collected; `settlement_queries.live_refunded` joins `live_collected` so
  the refunds read the same way as the receipts.
- Seven more invariants in `db verify` (sixty-three checks): a correction never undoes another
  correction (movements and receipts), a correction is the same stock and size as what it undoes,
  a correction moves the stock back the way it came, a transfer never names the same party twice,
  and a receipt correction is dated on or after its receipt and stays on that receipt's customer.

## 1.6.0

- The definition of a receipt the depot actually kept lives in one place now: eight money reads
  carried their own copy and one had none, so a corrected receipt counted as payment in some
  reports and not in others. `settlement_queries.live_collected` is that definition.
- The refusal for a period that ends before it starts is written once too: seventy-four commands
  call `dates.refuse_backwards` instead of repeating the same three lines.
- A batch of containers registers through `containers.register`, so the retired-type refusal and
  the insert live in one writer rather than in a copy beside it.
- Two more invariants in `db verify` (fifty-six checks): a correction undoes a receipt rather than
  another correction, and a correction takes back the whole amount its receipt took.
- `reports collection-run` puts a customer whose only receipt was corrected back on the chase list.

## 1.5.0

- An account still holding deposit money can no longer be switched off, the same bar the merge
  already held it to: a closed account with cash against it is a refund no list looks at.
- Three money reads stop crediting money that was taken back: a corrected receipt no longer pays
  a statement, no longer counts as the day a customer first paid, and no longer counts the
  customer as paid for the period in the collection rate.
- One more invariant in `db verify` (fifty-four checks): the cap on the party row matches the
  newest row of its own history, so the party page and the headroom report answer the same.

## 1.4.0

- Three rules that held on one door and not on its neighbour now hold on both: a batch of
  containers refuses a retired type the way registering one does, a count refuses a retired type
  the way a movement does, and a retired type takes no new deposit price.
- Three more invariants in `db verify` (fifty-three checks): a consumption never happens before
  its lot was opened, a statement line falls inside the days its statement covers, and the audit
  trail is stamped in the order things happened.
- `reports stock-turns` divides the issues by the shelf on the day the period ends, `reports
  coverage` values the pool on the day it names, and `reports container-value --as-of` reads the
  pool as it stood that day, so a period closed in November is not scored against December's yard.

## 1.3.0

- Eight more invariants in `db verify`, which now runs fifty checks: a closed lot is empty and
  closes on or after it opened, a retired container is scrapped and a pool balance belongs to a
  pooled type, a posted count counted at least one line, each movement names the parties its kind
  moves between, and a settlement is recorded on or after the day the money moved.
- Together with the round before it, `db verify` now catches the states the reports would otherwise
  read as true: stock closed while still out, a receipt written before it happened, and a return
  that names a party receiving the containers.

## 1.2.0

- Eleven more invariants in `db verify`, so `db verify` now checks forty-three: a lot was opened by
  an issue of its own type to its own party, a consumption draws on a lot of the type the movement
  carried, a correction reverses a settlement of the opposite kind, a counted line is never negative,
  a registered container belongs to a serial-tracked type, deposit money and promises and statements
  belong to customers, every lot carries a rate above zero, every price on file is above zero, and a
  count carries a posting time exactly when it is posted.
- `reports settlement-cadence` and `reports settlement-size` count money the customer paid in: a
  refund and a corrected receipt are no longer counted as receipts, which made a customer taking
  refunds look like a regular payer.
- `reports holds-due` reads the promises standing on the day it names, so a hold kept since is not
  reported as still waiting.

## 1.1.0

- The delivery note now lists the crates the customer holds on the day the note is dated, not the
  crates the ledger records today, so a note reprinted for an earlier run matches what the driver
  counted.
- The month-end walk the trend reports use is one function now, so every report that reads month
  ends lands on the same days.

## 1.0.0

- Eight more reads now answer for the day they name: `settlement-cadence` counts the receipts
  taken by then, `count-coverage` the counts posted by then, the overdue sheet and the demand run
  chase the lots that were out on their own day, `cap-warning` and `demand` count the stock the
  customer held when they were written, and `first-issues` and `new-parties` read the book at the
  end of their period instead of today's.
- Same fault as the round before it: the day picked the rate or the age while the quantity came
  from the position recorded now, so a page about an older day could clear a customer who still
  had the stock then, or chase one who had already brought it back.

## 0.99.0

- Seven money reads now answer for the day they name instead of for today: `hold-value` prices the
  promises that stood on the day, `party-credit` and `refund-ready` read the stock that stood then,
  `rate-discount` counts the lots still out then, `refund-runway` reads the holding at the window's
  end, `count-sites` draws the list for its day, and `letters balance-note` shows what the customer
  held on the day the page is dated.
- Each one was wrong in the same way: the day was used to pick a rate or age a row, while the
  quantity came from the position recorded now, so a page about last month could say a customer owed
  nothing for crates they still had then.

## 0.98.0

- Two more reads on the book: `actor-months` reads who signed what month by month, and `cap-months`
  reads how many customers sat past their cap at each month end and names the furthest past.
- `reports over-cap --as-of` now reads what was owed on that day rather than what is owed today: the
  cap was already read as of the day, so the two halves of the answer disagreed.
- Three more invariants in `db verify`: every container type carries a deposit price, every recorded
  change names a signer on file, and a closed count counted every line.

## 0.97.0

- Two more reads on the book: `first-return` measures each customer's first round from the issue
  to the first containers back, and `deposit-months` splits what the depot was owed at each of the
  last month ends by container type.
- `reports count-sites` now shows what each uncounted site is holding, so the site to count next is
  the one with money on the shelf rather than the one with the oldest docket.
- A count sheet that names the same type on two lines is refused instead of quietly taking the last
  figure, and `db verify` gained three checks: a closed count counted every line, no two parties
  share a code, and every correction follows what it undoes.

## 0.96.0

- `reports return-lag-months` reads how long the stock that came back had been out, month by month,
  and `reports party-months` now puts the money that came in beside the money the month charged, so
  each customer's tab is one line.
- Two refusals that keep a promise from being stranded: an account with a promise standing cannot be
  switched off, and a type with one cannot be retired.
- Three more invariants in `db verify`: every deposit lot belongs to a customer, every open promise is
  on a trading account, and every correction is dated on or after the movement it undoes.

## 0.95.0

- Four more reads on money already on the book: `promise-months` reads how the promises went by
  pickup month, `first-payment` reads how long each customer went before paying anything at all,
  `quarantine` now values the stock waiting for inspection, and `serial-holders` now carries the
  deposit behind each customer's serials.
- `letters count-result` puts the deposit behind each difference on the page the customer keeps, at
  the rate the count was posted at.
- A monthly trend refuses to read more than sixty months back: every month is its own read of the
  ledger, so a mistyped count is a wait rather than a page.

## 0.94.0

- Three more money trends read at each of the last month ends: `type-months` values what each
  container type earned and names the type that fell furthest, `loss-months` reads what left the
  pool and what its deposit cost, and `late-months` reads how much stock was sitting past the
  threshold with what it carried.
- `reports in-transit` now names the customer each load came from and can be narrowed to one carrier
  or one customer, and `db verify` refuses to pass a customer with two live statements over the same
  days.
- A handover recorded against a replaced statement is refused: the replacement is the page the
  customer is owed.

## 0.93.0

- Three reports on money already on the book: `party-months` reads what each customer was charged
  month by month and names the biggest fall, `in-transit` reads the serials a carrier is holding with
  what their deposit comes to, and `collection-trend` and `count-value-trend` read the collection rate
  and the money the counts found at each of the last month ends.
- `letters transit-manifest` writes the page the driver and the customer both sign for a carrier's
  load, and refuses a party that is not a carrier.
- A count now signs the record when it is opened, closed and posted, and `db verify` checks it: the
  audit reads a count back the way it reads a movement or a receipt.
- Two more invariants: a posted count must have the movement behind every difference it found, and a
  container is held by the role its state means.

## 0.92.0

- `reports count-value` values the variances a period's posted counts found at the deposit rate each
  type carried on the day it was posted, per customer and type, with what the period came to short
  and long.
- Two more invariants in `db verify`: a posted count must have the movement behind every difference
  it found, and every statement line must be the party's own movement dated inside the month the page
  covers.
- Five guards that refuse a state the ledger should never hold: a return, a loss or a transfer dated
  before the issue it undoes, a container acquired on a day that has not happened, and a period
  closed before it started.
- A contact detail has to be something a letter could use: a phone with letters in it and an email
  with no domain are refused instead of being printed on the next page that goes out.

## 0.91.0

- Seven guards that refuse a state the ledger should never hold: a write-off run against a future
  day, stock issued to a party that is not a customer, a promise made to one, a statement generated
  for one, deposit money settled against one, a deposit cap set on one, an agreed rate given to one,
  and a handover dated after today.
- Log lines are written to the stderr of the moment rather than the stream the logger was built
  with, so a line written after that stream was replaced or closed no longer raises inside the crash
  handler.

## 0.90.0

- `letters overdue-notice` writes the per-customer page the yard's overdue list implies: the lots,
  the day each went out and how long it has been, before the deposit is charged.
- Two more reports: `open-statements` reads the money still owed on statements already issued, with
  each one's age band, and `settlement-clerk` groups a period's receipts by the actor who signed
  them, so a drawer that does not match the till has a name against it.

## 0.89.0

- Three more `letters` pages: `load-board` is the yard's loading board for a day of pickups,
  `visit-brief` is what a rep reads before walking into a customer, and `statement-chase` asks a
  customer to settle the statements already sent.
- Two more reports: `party-payment-speed` ranks customers by how fast the money arrives after a
  statement, and `settlement-docket-gap` names the receipts with no docket to match them against.

## 0.88.0

- Three more `letters` pages: `demand-run` is the covering note for a run of demand letters with
  what the run asks for, `intake-receipt` receipts the containers a customer brings back and the
  deposit it releases, `writeoff-run` records the aged stock written off in a period, and
  `balance-note` puts one customer's whole account on a single sheet.
- Two more reports: `reports party-return-rate` measures what a customer takes against what comes
  back, and `type-return-rate` does the same per container type beside the damage rate.
- The rate-in-force question lives in one module now, so the letters and the discount report no
  longer each carry their own copy of it.

## 0.87.0

- Eight more `letters` pages, all written from the ledger and none of them needing a spreadsheet:
  `loss-notice` tells a customer what was written off against them and what the deposit came to,
  `dispute-answer` answers a query on a statement in writing, `rate-change` puts the agreed deposit
  rates on paper, `refund-offer` offers back the money the depot is still holding, `missed-pickup`
  chases a promise nobody collected, `hold-lapse` warns before a hold runs out, and `count-result`
  reports what a count at a customer's site found.
- The customer pages move out of the one letters module into their own, sharing the group and the
  page writer, so each file stays short enough to read in one go.

## 0.86.0

- Four more reports: `reports party-credit` names the customers whose collected deposit is worth
  more than the stock they still hold, `count-turnaround` measures how long a count stays open
  before it closes, `settlement-lag` reads how long the money takes once a statement is out, and
  `delivery-lag` follows a statement from the day it is written to the day it is handed over.
- Three more `letters` pages: `quarantine-note` travels with a customer's containers that are out
  of service, `refund-note` goes with money handed back and shows the deposit still held, and
  `count-request` asks a site to have its stock ready to count.

## 0.85.0

- Six more reports: `reports loss-by-party` names the customers the lost, damaged and scrapped
  stock went through, `refund-runway` puts the deposit each customer still holds against the
  refunds that actually left, `settlement-method` reads a period's money by how it arrived and
  names the receipts with no method written down, `rate-discount` puts the stock out below the
  list rate and what the difference costs on one page, `statement-undelivered` names the
  statements issued with no handover recorded, and `party-statement-gap` names the customers whose
  movements in a period no statement ever covered.
- `letters cap-warning` writes the page a customer gets before the counter turns their next order
  away: what they hold, what it is worth, where the cap sits and the room left.

## 0.84.0

- Five more `letters` pages, each a self-contained HTML file with `--out`: `letters promise` confirms
  a reservation in writing with its hold and its pickup day, `letters receipt` prints the receipt for
  one deposit payment against what the customer still owes, `letters pool-sheet` puts the pooled stock
  on the wall beside the gate with its counted and its issued columns, `letters overdue` is the work
  list for stock that has been out past its agreed stretch, and `letters statement-run` is the covering
  note that goes out with a run of statements and totals what the run asks for.
- Three more reports: `reports hold-value` reads the open promises per container type with what they
  hold, the most stock first; `reports party-share` reads each customer's share of the deposit book,
  the biggest first; and `reports count-post-lag` reads the counts posted in a period and the longest
  wait between a count closing and being posted.
- The two letters that read a single record now refuse a row that is not there instead of failing on
  it, and the promise page names its fields its own way rather than borrowing the pickup queue's.

## 0.83.0

- A `letters` group that prints the pages a depot hands out: `letters demand` asks a customer for
  the deposit their stock carries, `letters delivery-note` is what the driver counts the van
  against at the door, `letters count-sheet` is what the yard counts pooled stock on,
  `letters handover` is the shift change on one sheet, and `letters labels` prints the labels for
  serial-tracked containers registered in a period.
- Five more reports: `reports refund-ready` names the customers owed money with nothing of theirs
  out, `serial-holders` reads which customers hold the serial-tracked stock, `count-sites` reads
  when each customer's site was last counted, `over-cap` names the customers past their cap right
  now, and `movement-lag`'s sibling `override-rate` covers the cap that was let past.
- Every letter writes one self-contained HTML file with `--out`, and each carries its own
  command-line test.

## 0.82.0

- Ten more report commands: `movement-lag` reads entries written days after the day they
  happened, `override-rate` reads how often a cap is let past, `issue-frequency` reads how
  often each customer comes, `type-demand` reads issues per type per month, `deposit-balance`
  reads what each customer has paid in against what was handed back, `tag-trail`,
  `contact-trail`, `rate-trail` and `merge-trail` read the period's label, contact, rate and
  merge changes with who made them, and `dispute-rate`'s sibling `override-rate` covers the
  other policy the counter can bend.
- Commit subjects now follow the conventional-commit prefixes the changelog already implies,
  so the history can be filtered by kind.

## 0.81.0

- Ten more report commands: `reports statement-lag` reads how long after a period its statement
  is issued, `reservation-lead` reads how far ahead promises are made, `container-age` lists the
  serials longest in service, `refund-gap` reads each refund against the return before it,
  `issue-size` reads how big a handful each customer takes, `settlement-size` reads the smallest
  and largest receipts per customer, `dispute-rate` reads disputes against statements issued,
  `no-show-cost` prices the stock lapsed promises held, and `audit-kinds` counts the period's
  changes by kind.
- Each takes `--out` for CSV, reads under `--json`, and carries its own command-line test.

## 0.80.0

- Ten more report commands: `reports pickup-accuracy` reads the promise day against the day
  the stock actually left, `settlement-cadence` reads how often each customer pays,
  `quiet-actors` names the accounts that never sign anything, `audit-load` reads how much the
  book changed each day, `notes` finds movements by a word in the note, `stock-turns` reads
  issues against the stock standing, `type-flow` explains a balance change per type,
  `statement-trend` sums the standing statements by the month they cover, `writeoff-runs`
  lists every write-off with what it charged, and `setting-trail` reads every setting change
  with the value it replaced.
- Each takes `--out` for CSV, reads under `--json`, and carries its own command-line test.

## 0.79.0

- Ten more report commands: `reports adjustments` lists the stock the ledger moved without a
  container changing hands, `damage-rate` reads damage against issues per type,
  `weekday-load` reads issues and returns by the weekday they landed on, `new-parties` shows
  the accounts opened in a period and what came of them, `rate-missing` finds holdings
  charged the list price with no agreement behind them, `empty-statements` lists the
  statements issued for a period nothing happened in, `first-issues` says when each customer
  first took stock out, `turnover` reads accounts and types switched on or off, `unlabelled`
  finds holders no label covers, and `dispute-turnaround` reads how long each customer waited
  for an answer.
- Each one takes `--out` for CSV, reads under `--json`, and carries its own command-line test.

## 0.78.0

- Ten more report commands, each a whole question: `reports count-coverage` says which
  container types have not been counted lately, `movement-gaps` lists the days in a stretch
  with nothing written down, `statement-superseded` reads every statement a correction
  replaced with the figure it moved, `loss-by-type` splits what left the pool by type,
  `party-mix` shows what each customer holds type by type, `cap-events` reads every deposit
  cap that changed with what it was before, `serial-lifetime` gives the average service life
  of the serials retired in a period, `released-holds` counts the stock customers let go of,
  `value-trend` reads what the stock out was worth at each month end, and `signoff-trail`
  counts who posted, issued, closed and reopened in a period.
- All of them take `--out` for CSV and read under `--json`, and every one carries its own
  command-line test.

## 0.77.0

- Eleven new report commands, each a whole question the desk was answering by hand:
  `reports promise-parties` reads a period's kept and broken promises per customer,
  `receipt-gaps` lists the deposit money written down with no receipt to check it
  against, `delivery-methods` counts statement handovers by the way they went out,
  `unposted-counts` lists the count sessions the ledger is still waiting on,
  `count-variance` puts each type's shortfall against the ledger, `oldest-lots` reads
  the deposit lots out with customers longest, `rate-drift` shows the agreed rates that
  sit away from the price list, `holds-due` warns before a promise's hold lapses,
  `reopened-periods` lists every close that was lifted with who and why,
  and `dispute-outcomes` counts the decided disputes by outcome.
- Every one of them writes CSV with `--out` and reads `--json`, so a month-end tie-out
  can be handed on without retyping it.

- `reports statement-lines --from 2026-12-01 --to 2026-12-20` groups a period's statement
  lines by container type, so the type carrying the depot's deposit is read with its quantity
  and value instead of guessed at.

- `reports cash-flow --since 2026-12-01` ranks the customers by how much deposit money moved
  for them in a period, in and back, so the money's traffic has names on it.

- `reports coverage` puts the pool's value beside the deposit money held against it and reads
  the share the customers' money covers, so the part of the yard the operator is financing
  alone is a number.

- `reports dispute-load` reads every dispute still open with how long the customer has waited
  and what the statement behind it is worth, so unanswered claims are a number rather than a
  pile on somebody's desk.

## 0.76.0

- `reports collection-run` reads the parties who owe deposit and have not paid lately, biggest
  gap first, with what they hold and when they last paid, so a morning of calls starts from the
  ledger instead of from whoever shouted loudest.

- `reports dormant-cash` names the customers holding deposit money with nothing recorded for
  months, with the amount and the number to ring, so money the depot cannot spend is handed
  back instead of sitting on the books.

- `reports container-value` values each type at its current deposit and splits that value
  between the containers out with customers and the ones standing in the yard, so the value
  earning nothing is a number on a page.

- `reports closed-periods` reads every closed period with what it came to - movements,
  containers, deposit money and statements - so a year of closes reads down one column and
  the month that does not fit stands out.

- `reports statement-queue` reads every trading customer's current statement on one line:
  issued, handed over, and how long it has been waiting, so the office sees who is behind on
  paperwork without opening each customer.

- `reports rate-changes --from 2026-12-01 --to 2026-12-31` reads every deposit price that took
  effect in a period with what was issued at the new price after it, so a price move can be
  explained instead of guessed at.

- `reports contact-gaps` names the customers holding stock or cash with no phone and no email
  on file, so a chase list never ends at a name nobody can ring.

- `reports promise-load` reads the open promises per type against the stock standing on site,
  so a promise the yard can no longer keep - because the crates went out to somebody else
  after the promise was made - is seen before the customer arrives with a lorry.

- `reports statement-value --from 2026-12-20 --to 2026-12-27` adds up what a period's
  statements said: opening, charged, refunded, forfeited and closing, per customer and in
  total, which is the figure the deposit ledger has to agree with.

- `reports tag-summary` reads every label with what its customers carry between them:
  containers out, deposit value, cash on the books and the gap, so "how is wholesale doing"
  is one page instead of a filter on four reports.

## 0.75.0

- `reports statement-coverage --from 2026-12-01 --to 2026-12-20` names the customers who
  traded in a period and hold no statement covering it, which is how a customer added midway
  through a statement run stops going unnoticed.

- `reports week-close` reads the week on one page: what moved, what money came in and went
  back, which statements went out and which are still waiting, and what is being chased.

- `reports late-returns` names the lots that have been out with customers past a threshold,
  oldest first, with the quantity, the deposit value and the number to ring, so the chase list
  comes out of the ledger instead of somebody's memory.

## 0.74.0

- The self-audit gained a check that every recorded statement handover is dated after the
  period its statement covers, so the handover log cannot claim paperwork went out before
  the figures existed.

- `reports deposit-summary` puts a period's deposit on one page: charged, collected,
  refunded, the cash held at the end, the deposit owed at the end, and the gap between them
  that a month-end has to explain.

- `reports utilisation` splits each container type between out with customers, standing on
  site and in repair, and reads the working share, so the type that is mostly a stack in the
  corner shows up as a number.

- `reports turn-time` reads how many days a container of each type is out before it comes
  back, and how long the ones still out have been gone, so the type that quietly keeps a
  crate for a season is seen next to the one that turns over in a week.

## 0.73.0

- `reports headroom --tag wholesale` reads the deposit caps of one labelled group, so the room
  left on the accounts that matter is one command away.

- `reports reconciliation --tag wholesale` reads the cash-against-stock gap for one labelled
  group, so a branch of customers can be reconciled on its own.

- `reports liability --tag wholesale` and `statements export --tag wholesale` read the deposit
  owed and the statement lines for one labelled group, so a group's paperwork can go to its
  accountant on its own.

- `reports party-value` reads each customer as a whole - containers handled, deposit money in
  and back, statements issued - so "who is actually worth keeping" is answered by numbers
  rather than by the code order of the customer list.

- `reports quiet-stock` lists the container types nothing has moved in a long time, with how
  many are standing and what they are worth, so dead stock is seen before the next order.
- `containers list --tag wholesale` reads the containers held by one labelled group.

## 0.72.0

- `reports takings --tag wholesale`, `reports payables --tag wholesale` and
  `reports refunds --tag wholesale` read the deposit money of one labelled group, so the
  cash a branch of customers is owed can be answered without the rest of the depot.

- `movements list --tag wholesale` and `reports exposure --tag wholesale` read the money and
  the stock side of the ledger for one labelled group of customers.

- `reports collection-rate --since 2026-12-01` puts the deposit charged over a period beside
  the cash actually collected over it and reads the share covered, so slow collection shows
  up as a number instead of as a growing exposure nobody can spend.

- `containers gaps KEG- --from 1001 --to 1050` lists the numbers a delivery should have
  brought and the pool never received, so three crates left on the lorry are found while the
  driver is still in the yard.

- `reports daily-cash` reads the deposit money one day at a time with the balance it left,
  so a drawer that disagrees with the book shows up on the day it happened and not at month
  end.

- `statements deliver-batch --method printed` records a whole print run as handed over, one
  row per current statement nobody had yet, so a month of paperwork is not forty commands.

- `reservations extend RSV-000001 --hold-until 2027-01-20` moves the day a promise stands
  when the customer rings to change it, instead of cancelling it and losing the fact that it
  was made once and moved.

- `parties history ACME` reads every change recorded on a customer as one line each - "phone
  0100 -> 0111", "cap 500.00 -> 1000.00" - with who signed it and when, so a number nobody
  recognises is answered without reading a diff.
- `parties merge HASSAN HSN --dry-run` counts what the merge would move and says whether it
  would be refused, before anything moves.

## 0.71.0

- `reports top-parties --tag wholesale`, `reports dormant --tag wholesale` and
  `statements generate-all --tag wholesale` read the depot one label at a time, so a run of
  statements or a round of calls can be aimed at a group instead of everyone.

- `containers register-batch KEG- --type KEG --start 1001 --count 50` puts a whole numbered
  delivery into the pool in one command, refusing it whole if any serial is already there,
  and `--dry-run` shows the run first. `containers list` now carries each container's note.

- `parties tag ACME wholesale ramadan` puts labels on a customer, `parties untag` takes one
  off, and `parties list --tag wholesale` narrows the list to the ones carrying it, so the
  list can be read by something other than the code.

## 0.70.0

- `reports top-parties` ranks the customers carrying the most stock, or the most deposit with
  `--by cash`, so a day's calls start with the accounts that actually matter.

## 0.69.0

- `types note CRATE "red 20 litre crates, stack two high"` puts on the type what the code
  cannot say, and `types show` prints it, so whoever issues stock reads the difference
  instead of asking.

- `statements undelivered --party ACME` narrows the list of statements nobody has handed over
  to one customer, so a call about their paperwork does not need the whole depot's list.

- `parties pay-out --method transfer` records how a refund run actually reached the customer,
  so the money handed back reads by the same methods as the money taken in.

- `reports dormant` lists the customers nothing has been recorded for in a long time, with the
  containers and the deposit they still hold, so a quiet account is chased before the stock sits
  on the floor another quarter. `--with-stock` narrows it to the ones that still hold something.

- `reports handovers` reads the statement handover log across the whole depot for a stretch
  of days, so the office can answer "what went out this week and to whom" without opening
  each customer's page.

- `reports no-shows` lists the reservations whose pickup day has gone by while the stock is
  still on the floor, with how late each one is, so somebody chases the customer or frees the
  containers instead of finding out at month end.

## 0.68.0

- `parties settle --method cash` says how the deposit money moved, and `reports takings` reads
  the last stretch of days split by method, so a drawer can be counted against the cash that
  was actually taken instead of the day's whole total.
- `statements deliver STM-000001 --method handed --on 2026-12-22` records that a statement
  reached the customer, and `statements undelivered` lists the current statements nobody has
  handed over yet, oldest period first.
- `parties merge HASSAN HSN --confirm` folds a duplicate customer record into the one that
  survives: every movement, statement, price, cap and settlement moves across, and the source is
  left inactive so its code still resolves on old paperwork. Refused while the source still holds
  containers, pooled stock, cash or a promise.

## 0.67.0

- `reports day --party ACME` reads the day book for one customer: what was entered for them and
  what was dated to them, without the rest of the depot's day around it.
- `parties list --out` writes the customer list with the phone, the email and the address a
  driver needs, and `containers list --out` writes the yard's list with its notes.
- `movements list --search "corner shop"` finds an entry by what was written on it or on its
  reference, and `containers list --note dent` finds the containers the yard noted. An operator
  remembers the docket by what it said, not by its identifier.
- `reports payables --unreachable` mirrors the refunds list for the aged one, and a printed
  statement now ends with the address a reply should go to when the party has one on file.
- `containers note K-1 --text "dent on the lid"` changes the note after the fact, and an empty
  value clears it. A note that can only be written once goes stale the first time the yard fixes
  the thing it described.
- A party carries the address a delivery goes to: `parties add --address`, `parties contact ACME
  --address "12 Nile Street"`, and `parties show` prints it. The depot knew every customer's
  number but not where their shop was.
- Fixed: renaming or deactivating a party cleared its phone and email. Both now re-read the row
  instead of rebuilding it, so a rename no longer looks like a customer whose contact details
  were wiped, in the ledger or in the audit trail.
- `parties list --search baker` finds a party by a fragment of its name or code, which is how a
  counter looks up a customer: by the shop on the corner, not by the code on the docket.


## 0.66.0

- `parties list --without-contact` and `reports refunds --unreachable` answer the one question a
  chase list cannot: which of these names has no phone and no email on file. The party list also
  prints the number it has.
- The release script is now three files: the tagging decision, the gates and the log of what
  they answered. The test count is unchanged and the suite is the same.


## 0.65.0

- `containers register --note "lid replaced in March"` keeps what the yard knows about one
  container on the container itself, and `containers show` prints it. A dent or a repaint is the
  kind of thing that lived on a whiteboard.
- `reports refunds` carries the number to ring next to the money waiting to go back, and a
  rendered statement ends with "Questions about this statement:" when the party has a phone or
  an email on file. A chase list without a way to reach the customer is a list of names.
- A party now carries the phone and the email the depot uses to reach it: `parties add --phone`,
  `parties contact CODE --phone/--email`, and both are printed on `parties show`. The number a
  depot rings about an overdue deposit was the one thing the ledger could not answer, and an
  empty value clears a detail that has gone stale.


## 0.64.0

- The ledger test file was split into the import path and the backup, restore and export path,
  so each reads as one job.
- `reports corrections --min 50.00` leaves the small corrections out of the list, so a review
  reads the ones that moved real money. The money-seam test file was split into the statement
  seams and the dating rules in the same change.


## 0.63.0

- `reports losses --min-quantity 5` keeps the losses worth chasing and leaves the single
  containers out. The pool-and-money test file was split into the pool and the statements in the
  same change.
- `periods list --out FILE` writes the closed months to a spreadsheet, which is how an auditor
  asks for them. The period test file was split into the close and the review in the same
  change.
- `db verify --check movements_match_holdings` runs one invariant by name, so triaging a single
  finding no longer means waiting for the other eighteen. A name the audit does not know is
  refused, because an empty report would read like a clean one.


## 0.62.0

- `reports overrides --type CRATE` narrows the cap decisions to one container type, which is how
  a question about one product's risk gets answered. The movement test file was split three ways
  by area in the same change, with the shared fixture moved to `conftest`.
- `reports payouts --until DATE` closes the run list at a day, so a quarter's refunds can be
  read without the runs since. The CLI test file was split into four by area in the same change,
  and the case-floor guard now allows a move as long as the suite total holds.


## 0.61.0

- `reports quarantine --older-than 30` shows only the containers that have been waiting too long
  for inspection, which is the list an owner chases.
- `reports reconciliation --min-difference 5.00` keeps only the parties whose cash and stock
  disagree by real money, so the month-end list is the gaps worth explaining.
- `statements supersede --preview` shows the corrected closing figure before the replacement
  goes out. Reissuing a statement is a letter to a customer, so it gets read first.
- `parties rates --current` answers the price list as it stands today, one line per type,
  instead of making the reader scan the whole history for the line that still applies.
- The cap-override list narrows by quantity in the query itself, so the manager's "only the big
  ones" view no longer reads every override to throw most of them away.


## 0.60.0

- `reports headroom --full` shows only the capped customers with nothing left to take on, which
  is the list the counter needs before it promises another pallet.
- `reports overrides --min-qty 20` keeps only the decisions that let a real quantity past a cap,
  which is the list a manager actually reviews.
- `reports refunds --over-days 30` leaves out the money that only just arrived, which is how the
  question "who has been waiting too long" gets asked.


## 0.59.0

- `reports promises --by-day` reads the period by pickup day, so a month that looks healthy
  overall still shows the Friday nobody collected on.
- The self-audit gained check 19: no settlement is dated inside a closed period. The close
  already refused a movement there, and cash is the other half of the same month.
- `movements list --out FILE` and `reports activity --out FILE` write the journal and the daily
  traffic to a spreadsheet, which is how both get handed to an accountant.
- `movements list --min-qty 40` and `--max-qty` narrow the journal to a size of movement, so a
  question about the largest deposits no longer means reading the whole journal.
- `reports pool --out FILE` writes the position counts to a spreadsheet, the last of the depot-
  wide reports that could only print to the terminal.
- `reports exposure --as-of DATE` reads the deposit outstanding on a past day, per party and
  type. The report an operator reaches for first could only read today, so a question about the
  day a statement was issued had to be rebuilt from the liability report by hand.


## 0.58.0

- `reports overview` now says what is refundable, what was paid back today, and how many
  movements were corrected or let past a cap. The morning screen answered "is anything
  wrong" for the stock and the statements but not for the money: a depot holding a
  customer's deposit with nothing against it could read the whole page and not see it.


## 0.57.0

- `reports cash --party CODE` reads one customer's cash against their deposit month by
  month, and `reports day --out` writes the day book to CSV with the corrections marked.
  The trend was firm-wide and the day book lived only on screen, so a customer's history
  and a shift's sheet both had to be rebuilt by hand.


- `reports reconciliation --as-of DATE` reads both halves of the deposit on a past day
  instead of today. The gap it reports is only meaningful when the cash and the stock are
  cut off at the same moment, and the report could only ever read the current one - so a
  month that has closed could not be reconciled at all.


## 0.56.0

- `reports trail --by-actor` counts the signed changes per person over a period. A review
  starts with the shape of the record - who is signing most, and whether that is who should
  be doing the work - and reading it off an event list means counting by hand.


- `movements list --over-cap` shows only the issues that were let past a cap, and
  `types rates --out` and `parties limits --out` export the two histories as CSV. The
  journal could not answer "show me the issues that went over" without reading every row,
  and a price history that cannot leave the tool is one an accountant retypes.


- `reports overrides --by-party` and `reports reversals --by-party` count the decisions and
  the corrections per customer. Who is being carried past a cap, and who keeps needing their
  entries fixed, are questions about a customer rather than about a signer, and only the
  signer could be counted.


## 0.55.0

- `reports summary` counts the movements the period corrected beside the caps it let past.
  A month end that reports what moved and what was paid back but not what was fixed leaves
  the correction out of the one page somebody actually reads.


- `reports refunds`, `reports payables`, `reports overrides` and `reports reversals` all take
  `--party CODE`. Every money page answers the same question about one customer - what is
  owed back, what was let past, what was corrected - and each one made the operator read the
  whole list to find that customer's line.


## 0.54.0

- `movements list --corrected` / `--no-corrected` narrows the journal to the corrections, or
  to the entries nobody had to correct. A supervisor reviewing a shift had to read the whole
  journal to find the corrections in it, which is exactly the reading that gets skipped.


- `reports activity` says how many of a period's movements were corrections and how many
  issues were let past a cap, leaving the clean movement count beside the raw one. A month
  of fixing entries is not a month of business, and the traffic report was the one page that
  could not tell them apart.


## 0.53.0

- `reports handover [--on DATE] [--out]` is one day for the shift change: the traffic
  entered and dated, the corrections, the cash, the caps that were set aside, the refunds
  paid and what is still refundable at the close. The day book answered what moved; a
  handover also has to say what went wrong and what was let through, because those are the
  things the next shift inherits and cannot see in a list of movements.


- `reports trail [--entity-type TYPE] [--entity ID] [--actor NAME] [--action PREFIX]
  [--since DATE] [--until DATE] [--limit N] [--out]` reads the signed record the ways an
  auditor asks for it: one record, one signer, one kind of change, one month. The reads that
  existed answered a single entity or the newest page, which left "what did this person do
  in March" to reading the whole ledger in order.


## 0.52.0

- `parties account` now names the movements the period corrected and counts the issues it
  let past the cap, and `reports reversals --by-actor` counts the corrections per signer.
  A dispute usually starts with "you charged me for something we never took", and the page
  that answers it has to carry the correction with the docket it corrected - otherwise the
  answer lives in a second report nobody opened.


- `reports day` now lists the movements the shift corrected, apart from the traffic. A
  correction is the shift admitting an entry was wrong; counting it as movement made a day
  of fixing look like a day of business, and leaving it out hid the one thing a handover
  most needs to say out loud.


## 0.51.0

- The self-audit gained an eighteenth check: a correction must point at the movement it
  corrects, and the reference a person reads must name the same movement. Two records of one
  fact that disagree leave an operator following a docket to the wrong entry.


- A reversal now names the movement it reverses in its own column (schema 22), filled for
  the rows already written from the reference they carried. The correction used to be
  findable only by parsing "reversal of mov-000123", which made a rule out of a string and
  a report out of a guess; the database now refuses a second reversal of the same movement.
- `reports reversals [--from DATE] [--to DATE] [--out]` lists the corrections of a period
  with the entry they correct, who signed them and why. A month end that hides them shows a
  corrected figure with no sign it was corrected.
- `reports overrides --by-actor` counts the caps that were set aside per signer, which is
  the number an owner reads before a credit review.


## 0.50.0

- `reports payouts` and `parties pay-outs` say whether a run was reversed, and the
  self-audit gained a seventeenth check: a run marked reversed must have a correction for
  every refund it paid. A run that says it was undone while a payment in it still stands is
  the worst of both, because an operator reads "reversed" and stops looking.


- `parties reverse-pay-out RUN --reason TEXT [--on DATE]` undoes a whole refund run, one
  correction per refund it paid, and the self-audit keeps its check on the corrections.
  A run is paid from a list and a list can be wrong: the wrong month, a customer paid
  twice, a batch that should have waited. Correcting the refunds one at a time left the run
  looking like it went out, and the cash position never moved back.


## 0.49.0

- `reports summary` now says what the period paid back, what was still refundable at its
  end, and how many issues were let past a cap. A period end that reports what the book was
  worth but not what left it leaves the two questions an owner actually asks to a second
  report, and the second report is where the two numbers stop agreeing.


- The self-audit gained a sixteenth check: an issue let past a cap must name the signer and
  the reason, and the signer must be an actor on file. Allowing the override only means
  something if the record of it can be held against somebody.
- `parties show` now says what is refundable and when the cap in force started, with the
  reason it was given. The page is where a customer's position is read, and the cap's date
  is what explains a refusal from last month.


## 0.48.0

- A transfer can be let past the receiving party's cap with `movements transfer --over-cap
  REASON`, the same escape an issue has and with the same capability behind it. The
  hand-over check was added so a party could not be walked past its cap a transfer at a
  time; a guard that cannot be set aside on the record just moves the work back to editing
  the file by hand, and the reason is what makes the decision reviewable.


- `reports overrides [--from DATE] [--to DATE] [--out]` lists every issue that was let past
  a cap, with the reason and the signer. A guard that can be set aside only means something
  if the times it was set aside can be read back, and this is the list an owner asks for.


- An issue may go over a party's cap when the operator says why (schema 21).
  `movements issue --over-cap REASON` records the reason and the signer on the movement,
  and it needs the capability that can change a customer's terms - a cap is a guard, not a
  law, and a good customer on a Friday afternoon used to mean either breaking the cap by
  hand or losing the sale. Without the reason the refusal stands, so the guard still bites.


## 0.47.0

- `parties account` now carries what is refundable and every refund run that paid the
  party inside the period, with the day and the amount. The page is what a dispute is
  argued from, and "we already sent that back" is one of the arguments: it belongs there
  with the run that did it rather than in a settlement list someone has to search.


- `reports payouts [--since DATE] [--out]` lists the refund runs that went out, with what
  each paid and the total across them, and the self-audit gained a fifteenth check: a run
  must have the signed event that opened it, and its refunds must add up to what that event
  recorded. A run is the record of money leaving, so a run edited afterwards is exactly the
  thing an auditor is looking for.


## 0.46.0

- `parties pay-out [--min AMOUNT] [--on DATE] [--note TEXT] [--dry-run]` hands back every
  refundable deposit as one run, and `parties pay-outs` lists the runs that went out. The
  ledger could say who was owed money but not that the money left: a run records the
  refunds together, so "did the December run go out, and for how much" is one row instead
  of a pile of timestamps. A run pays what the ledger says on the day it runs, refuses a
  second refund for the same party inside it, and `--dry-run` shows the list without
  writing anything.


- A deposit rate now records why the price moved (schema 19). `types rate --note` writes
  the reason, and `types rates` shows it in the history beside the amount and the date.
  The rate is already priced into every lot it touched, so the number is recorded twice
  over; what the ledger could not say is why, and that answer was living in an inbox.


- A cap change now records why it happened (schema 18). `parties limit --note` writes the
  reason, and `parties limits` shows it beside the amount and the date. A cap is a
  decision about a customer's credit, and the history is what an operator reads when the
  customer asks: the amount and the date answer half of it, and the reason - a review, a
  bad month, a first order - is the half nobody can reconstruct later.


## 0.45.0

- `reports payables [--min AMOUNT] [--as-of DATE] [--out]` ages the refundable deposit by
  how long it has been waiting, longest first, in the same buckets the deposit ageing
  report uses. The payout list says who is owed money; this says who has been waiting six
  months for it, which is the order the calls come in. The bucket totals add up to the
  list total by construction, so the two cannot disagree.


## 0.44.0

- The self-audit gained a fourteenth check: the day reading of the cash and the position
  the refund guard reads must agree on the day the last settlement was typed. A refund
  allowed on one reading and refused on the other is a difference an operator only finds
  out about at the counter, and a settlement dated ahead of the day it was recorded now
  shows up as a finding instead of hiding in the newest date.


- `reports refunds [--min AMOUNT] [--as-of DATE] [--out]` is the payout list: every party
  whose cash is ahead of the deposit it owes, how much is refundable, and the day the
  oldest unreturned payment came in. Reconciliation shows the gap per party, which is what
  a month-end explains; this answers the other question, whose money the operator has been
  sitting on longest, which no balance can say because a balance has no dates in it.
  Refunds are not linked to the payment they pay back, so the oldest money goes back first
  - the same rule the lots use for returns.


## 0.43.0

- A refund is now checked against the cash held on the day it went back, not the cash held
  today. A refund dated before the collection that paid for it was never covered, and
  reading today's balance let it through on money that arrived afterwards; the guard and
  the audit check now agree about the day.


- `reports cash [--months N] [--as-of DATE] [--out]` reads the two halves of the deposit -
  the cash held and the deposit owed - at each of the last month ends, with the gap
  between them. Reconciliation answers that for today; a month-end close asks it about a
  month that has already ended, and the two halves have to be read on the same day or the
  gap means nothing. Both come from the same day: cash from the settlements recorded up to
  it, deposit from `liability_as_of`.


## 0.42.0

- `reports liability --party CODE` narrows the day's reading to one customer, which is how
  the question is asked when a statement is disputed: what did this party owe on that day,
  not the whole book.


- `reports headroom` now carries the day each cap started and can be narrowed with
  `--over` to the parties already past it, with `--out` for the rows. Headroom was a
  list to read; the line an operator acts on is who is over the line and since when,
  and that is the one the report now leads with.


- `parties limits CODE` lists every deposit cap a party has had, oldest first, with the
  day each started. It is the page an operator shows a customer who asks why an issue
  was refused: the answer is the cap that applied that day, not the one in force now.


- A transfer is refused when the deposit it carries would take the receiving party past
  its cap. The cap was checked on issue and on a count surplus, but a hand-over moves
  the liability as well: a party could be walked past its cap one transfer at a time, and
  the report that said it was over the line had nothing that had stopped it. The check
  asks the cap the transfer day had, at the rate that day charges the receiver; the lots
  keep the rates they were opened at.


## 0.41.0

- An issue is now refused by the deposit cap the day had, not the cap today. The cap
  check measured today's cap against today's holding, so a cap raised in December
  retroactively refused an issue dated in November, and a return entered since could
  make an issue look like it was over a cap it never crossed. Both sides now read the
  day of the movement: `require_within_limit` takes the date, and the holding it
  measures is that day's, from the same `liability_as_of` the reports read.


## 0.40.0

- A deposit cap is now a value over time (schema 17). `parties limit --from DATE` records
  the day a cap applies from, `reports headroom --as-of DATE` reads the cap a party had
  that day, and a change dated before the last one or after today is refused. The cap
  decides whether the next issue is refused, so "was this party over its cap when we sent
  those crates?" was a question the ledger could not answer: raising a cap in December
  made a November issue look refused for no reason. Parties that already carry a cap get
  one history row dated the day they were created.


- `reports trend [--months N] [--type CODE] [--as-of DATE] [--out]` reads the liability at
  each of the last month ends and says how much the book moved. One figure says what is
  owed; a row of them says which way it is going, which is the number a depot argues over
  when it sets next year's price. Each point is the day reading at that month's end, so a
  closed month keeps its figure and a return entered later cannot rewrite it. The month
  holding the day asked about has not ended, so it is read on that day.


- The self-audit gained a thirteenth check: the day reading and the book must agree on
  the newest date in the ledger. `reports liability --as-of` rebuilds what was owed from
  the issue and its consumptions, while billing reads the lots as they stand; on the
  newest date nothing is left to happen, so a gap between them means a lot was written
  around its movement and every past date inherits the error. `db verify` now says so.


## 0.39.0

- `reports revaluation TYPE --rate AMOUNT [--as-of DATE] [--out]` prices what is still
  out of a container type at a rate nobody was charged. The book keeps every lot at the
  rate it was issued at, because that is the money owed back, so a rate rise moves the
  next issue and not the ledger. Answering "if kegs go to thirty-five, what are we
  holding?" used to mean arithmetic on the exposure report; now it is one command, it
  can be asked about a closed period, and it writes the rows out for the meeting.


- `reports liability [--as-of DATE] [--out]` answers what the deposit owed on a day, per
  party and container type. `reports exposure` says what is owed now, which is the wrong
  answer for the auditor asking about the thirtieth: a return entered in December for a
  November docket changes today's outstanding and must leave that day alone. The per-date
  quantities come from `outstanding_as_of`, the one place that rule lives, and `--out`
  writes the same rows as CSV.


- Six tests hold the account page to the ledger: an issue in the period is the closing
  balance, the opening is what happened before it, a transfer in shows on both parties'
  pages and their two closings add up to the deposit that moved, the cash and the
  corrections and the statement on the page agree with each other, and a page ending
  today lands on the exposure the lots show while a past page is not asked to.


- `parties account CODE --from ... --to ...` is the page a dispute is argued from: what
  the party owed at the start of the period, what the period issued, refunded and
  forfeited, how many containers came and went, what cash was collected, handed back and
  corrected, what is held against what is owed now, and the statements and disputes that
  belong to it. `--out` writes the statements as CSV. The closing figure is checked
  against the lots whenever the period ends today or later - the page adds up movements
  while the exposure counts lots, and both describe the same deposit.


## 0.38.0

- `reports corrections --party CODE` narrows the list to one customer, which is how the
  question is usually asked: a dispute about one party's statement, not a month's worth
  of everyone's corrections.


- `settlements` splits into the writes and the reads: recording a settlement and
  correcting one stay in a module of 290 lines, and the position, the period totals, the
  corrections and the row mapper move to `settlement_queries` (206 lines). The module had
  grown to 451 lines as the cash surfaces were added, which is two jobs in one file. Both
  are reachable from the old path, so the command layer and the reports are unchanged.


## 0.37.0

- A money interaction test holds the corrections list and the per-party total to the
  same money: two queries, two readers, one number.


- `reports corrections --from ... --to ...` lists every deposit correction in a period:
  the day, the party, the amount, the receipt it cancels and the reason somebody wrote.
  The per-party report says how much was corrected; an auditor asks to see each one, and
  until now that meant reading every party's settlements list. `--out` writes the same
  rows as CSV, and the command reference is regenerated.


## 0.36.0

- The settlement-correction check now also asks about the dates: a correction dated
  before the receipt it corrects is a finding, the way a wrong amount or another party's
  receipt already was. The tool refuses that write, so the check exists for the ledger
  somebody edited by hand - which is the case a refusal cannot see.


- The "not before the thing it corrects" rule lives in one function,
  `periods.require_not_before`, which the settlements and the movements call with their
  own code and their own noun. Two copies of the same comparison are how the two halves
  of the deposit drift apart.


- A movement reversal cannot be dated before the movement it undoes, for the same reason
  the settlements cannot: the correction would undo something that had not happened yet,
  and the ageing and the statements read the pair in date order. Refused with
  `movement.reversal_before_original`.


- A settlement correction cannot be dated before the receipt it corrects. The reversal
  takes the original's date by default, and an operator books it in the open month when
  that month is closed - both are at or after the money moved. A date before it would
  record a refund that cancels a collection that had not happened yet, and every report
  that reads the pair in order would read it backwards. Refused with
  `settlement.reversal_before_original`.


## 0.35.0

- A money interaction test holds the two surfaces that answer "how much of this day was
  a correction" to the same number: the day book and the period report, which are built
  from different queries and would drift without one.


- The day book separates a correction from new money: each cash entry says which
  receipt it corrects, and the day prints one line when part of its cash was a
  correction. A cashier closing up sees a collection and a refund of the same amount
  and has to be told they cancel.


- `parties settlements PARTY --corrections` shows only the corrections, so the two rows
  that look like a collection and a refund are read as what they are: one wrong receipt
  and the entry that cancels it.


- `db verify` checks that every settlement has the signed audit event that recorded it,
  the way it already checked the movements. The event is written in the same transaction
  as the money, so a settlement without one was written around the tool - and cash is
  the number an operator is asked to explain, so the record of who moved it is the only
  answer there is. The audit is twelve checks; the new one passes on a healthy ledger
  and fails on a row typed straight into the file.


- `reports settlements --corrections` answers the narrower question: which parties had
  a correction in this period. Without it the report lists everyone whose cash moved,
  and the one party whose figure was fixed is a line among twenty.


## 0.34.0

- `reports settlements` says how much of a period's cash movement was a correction: a
  `CORRECTIONS` column and `corrections_cents` in the payload and the CSV, per party and
  in the total. A correction is real money in the ledger and no money in the world - it
  cancels an entry that was wrong - so a period that reads "collected 50.00, refunded
  50.00" without it looks like a deposit taken and handed back when nothing moved at all.


## 0.33.0

- `parties settlements` shows which receipt a correction corrects: the list gains a
  `CORRECTS` column naming the settlement a reversal was written for. The pair was
  already in the JSON and in the ledger export, but the screen an operator reads at the
  counter showed two rows that looked like a collection and a refund with nothing to
  say they were the same money.


## 0.32.0

- The last four functions over 80 lines are split, and the tree now has none: the fake
  runner in the release tests answers through one method per command shape instead of
  one long chain (its complexity falls from 18 to 4), the ledger seed into the three
  things it sets up, the loss fixture into what it sets up and what it loses, and the
  pool-and-lots walk into its setup and its check. Functions over 80 lines: 15 at the
  start of this work, 0 now. The cases are the same cases.


## 0.31.0

- The build installs the package from scratch before it believes the suite: a new
  virtualenv, `pip install -e ".[telemetry]"`, and the whole suite against the
  installed package. It is a CI-only gate, because installing the wheel and its extras
  needs the package index and the releasing machine has no network; it is declared in
  `CI_ONLY_GATES`, blocking in the workflow, and never `continue-on-error`. A suite
  that only passes on a warm development environment is a suite that fails for the
  person who installs this. The optional extra stays a bounded range
  (`sentry-sdk>=2.19,<3`), and `uv.lock` pins what CI actually resolves.


- The test gate runs in two shards over the same files, each appending to one coverage
  data file, with one `coverage report --fail-under=96` at the end. Nothing is skipped
  and nothing is relaxed: the same files, the same 96% floor, the same count - the sum
  of what the shards report, left out of the tag message when no shard printed a
  summary. The reason is a caller with a shorter budget than the suite needs: one
  `pytest --cov` call over this tree no longer fits in one, and a gate that cannot
  finish is a gate that never runs.


## 0.30.0

- Seven functions that had grown past a screen are split where their subject changes,
  with no change to what any of them decides: the day report into its payload and its
  lines, superseding a statement and creating a reservation into a guard and a write,
  reversing a return into a guard and the two writes it makes, handing custody over and
  quarantining stock into the write that moves them, posting a count line by the three
  variances it can carry, and the period activity into its three readings. The dead
  `refuse_quantity` in the command layer is gone: the guard it repeated lives in
  `movement_targets` and is the one that runs. Functions over 80 lines: 15 before this
  run, 7 after.


## 0.29.0

- The release gates can be run in batches without any of them being relaxed. `--gate
  NAME` runs one gate and records its answer in `.git/tarekeep-gates.json`; `--tag-only`
  tags from that record instead of running everything again. The record names the
  commit it was made on, the gates and what each answered, and a hash over those facts.
  Tagging refuses a record that hashes to something else, was written for another
  commit, is more than thirty minutes old, or is missing a gate - the same refusals a
  red gate gets, because a tag made from another tree's green run is exactly the tag
  that says the tests passed where nobody looked. Ten tests cover the batches and the
  five refusals, and the gate list, the commands and the numbers are unchanged.


## 0.28.0

- A migration carries a checksum of its own statements, stored in `schema_migrations`
  when it is applied and compared every time the database is opened. A migration is
  history: once it has run, its text is the only record of how that database got its
  shape, and editing it afterwards makes two databases at the same version hold
  different schemas with nothing to say so. The edit is now refused with
  `store.migration_changed` and the version in the details. A registry row written
  before the column existed is adopted rather than refused, because the only other
  option is stranding every ledger written before today. Four tests: the fingerprint
  changes with the text, the record is written with the version, an edited migration
  is refused, and an old registry is adopted.


## 0.27.0

- CSV exports neutralise a cell a spreadsheet would run. A party name is typed by a
  person, and a name starting with `=`, `+`, `-`, `@`, a tab or a carriage return is a
  formula the moment an accountant opens the file in Excel or LibreOffice: the export
  was the path by which the operator's own data became code in someone else's program.
  Such a cell now gets the spreadsheet convention for text, a leading apostrophe, so it
  reads the same in the grid and runs nothing. A plain number is left alone, including
  a negative one, because a difference column is full of them and quoting the minus
  would break the column it was protecting. Before the fix the same writer produced
  `['=ACME', '=HYPERLINK("http://x")']` untouched; fifteen cases cover the guard.


## 0.26.0

- The four money functions over 80 lines are split where their subject changes, with no
  change to what any of them decides. `reverse_transfer` was 129 lines and is now four
  functions - reading the transfer back, moving custody, reopening the lots, and the
  twenty lines that name the order; `_reverse_issue` was 90 and is now three, the same
  way. `settlements.record` (84) and `settlements.reverse` (89) each split into the
  refusals and the write, so the guards a reader has to check are one function with one
  docstring. Functions over 80 lines in the tree: 15 before, 11 after.


## 0.25.0

- `tests/test_money_interactions.py` was 1,237 lines, the only file in the tree over
  800. It splits where the subject changes: the cash side - settlements, their
  corrections, disputes and the reports that read them - stays in a file of 507 lines,
  and the seams where stock meets deposit - a transfer that must not count twice, a
  pooled damage coming back through inspection, a closing value that must equal the
  lots - move to `tests/test_pool_money_interactions.py` (703 lines). The `depot`
  fixture moves to `conftest.py` and the two lookups to `tests/money_helpers.py`, so
  neither file copies them. Every case is the same case: 942 tests before and after.


## 0.24.0

- `scripts/release.py` packs the whole history into `/tmp/<repo>.bundle` after the tag.
  The price of the repository is measured from every revision of every file, and a
  working copy carries one; the bundle is the same history in one file, so the number
  can be read without a clone. The path and size are printed with the rest of the
  release log, and a bundle that cannot be written refuses the release the way a red
  gate does.


## 0.23.0

- `db verify` checks the corrections themselves: every settlement that names a receipt
  it corrects must mirror it - the same amount, the same party, the opposite direction,
  and no correction of a correction. The tool writes a reversal from the original it
  read, so a row that disagrees was written around the tool, and a reversal with the
  wrong amount still nets to a cash position nobody can explain. The audit is eleven
  checks; the new one passes on a healthy ledger and fails on a hand-edited row.


## 0.22.0

- Deposit money has a correction path: `parties reverse-settlement ID --reason "..."`
  records the opposite settlement, signed, naming the receipt it corrects. Until now a
  collection typed as 30.00 instead of 3.00 could not be fixed without editing history,
  which this ledger never does; the movements had `movements reverse` and the cash did
  not. One receipt is corrected once, enforced by a unique index rather than by a
  read-then-write, and a correction cannot itself be corrected - a second reversal would
  cancel the first and leave the position where the mistake put it. The correction is
  dated the day of the original by default and can be booked in the open month when
  that month is closed. Schema version 16 adds `settlements.reverses_settlement_id`.
  Three interaction tests and two command-line tests.

- A settlement dated after today is refused with `settlement.in_future`, the way a
  movement already was. The deposits had the rule and the cash did not: a collection
  dated next month raised the cash held and the period totals while no statement yet
  written could show the containers it was collected against, so a month-end
  reconciliation counted money that had not moved. The rule itself is now one
  function, `periods.require_not_future`, that both the movements and the settlements
  call with their own error code. Two interaction tests: the refused one leaves the
  position and the period totals at zero, and a settlement dated today still writes.

- `spec.models` keeps the party, container, movement and audit shapes and hands the
  statement shapes - `StatementLine`, `Statement`, `Settlement`, `StatementDispute` -
  to `spec.statement_models`, where they sit together because they are one
  conversation with a customer about one period. The module is 272 lines instead of
  360; every import path still works, because `spec.models` re-exports the four.

- `statement_disputes` splits into the writes and the reads. Raising a dispute,
  upholding it, marking the corrected statement and the row helper they need stay in
  `statement_disputes` (271 lines); the questions about disputes already recorded -
  `find_dispute`, `require_dispute`, `disputes`, `open_count`, `needing_correction`,
  `party_of`, `reason_for_correction` and the row mapper - move to
  `statement_dispute_queries` (163 lines) with the three state names. The module was
  381 lines. Both are reachable from the old path, so the command layer and the tests
  are unchanged.

- `movement_reversal` splits by what is being undone: `reverse` and the issue case
  stay in a module of 174 lines, and the transfer and return cases move to
  `movement_reversal_kinds` (293 lines) together with the two checks both of them make
  before writing - no second reversal, and the containers or lots untouched since the
  original. The module was 441 lines; the rules, the errors and the exit codes are the
  same, and the 932 tests stay green.

- `pyproject.toml` writes its two runtime dependencies one per line instead of both on
  one line: `click>=8.1,<9` and `structlog>=24.1,<27`, the same declarations in the
  layout `uv` and `hatch` write themselves. Measured before and after: the collected
  score stays 95.4 and the dependency dimension stays 80, because that dimension reads
  the lockfile and the update tooling, not the manifest. The change is a correct
  manifest, not a moved number.

- The dependency audit measures the runtime set instead of the toolchain.
  `scripts/audit_runtime.py` exports `uv.lock` twice - with and without the
  development group - audits only the packages `pip install tarekeep` brings, and
  refuses when the two exports come back the same, so a green result cannot be about
  the wrong list. The audit is 3 packages (click, structlog, typing-extensions)
  against 20 development-only ones. The step is named
  `pip-audit over the runtime dependencies`, keeps the tool's name in the workflow,
  `SECURITY.md` and `CONTRIBUTING.md`, and `SECURITY.md` records the update procedure.
  The step stays blocking; `filelock`
  (CVE-2026-144388) is written down in `SECURITY.md` as a development-only exception
  rather than silenced in the workflow.

- The gates are declared once and held together by a test. `scripts/release.py` now
  carries `GATES` (the six local gates: the tests with the 96% coverage floor, lint,
  format, the command reference, the security rules and the types), `CI_ONLY_GATES`
  (the dependency audit, the wheel build, the cross-platform matrix and publishing,
  which need the network or docker and block the build alone), and
  `RECORDED_EXCEPTIONS`, which names the one step allowed to be
  `continue-on-error` - the duplication report - with its reason. `release.yml` ran
  only the test suite before, so a tag could be published with lint, format, types,
  the command reference or the security rules red; it now runs all six. The coverage
  floor was a CI-only number until now and is a release gate too.

- `holdings` splits three ways: the two dataclasses a lot is read and written as move to
  `holding_types`, the reads (`open_holdings`, `outstanding_as_of`, `outstanding_quantity`,
  `exposure_cents`, `consumption_value`, `outstanding_by_type`) move to `holding_queries`,
  and `holdings` keeps the write path (`require_within_limit`, `open_holding`, `consume`,
  `consume_from`). The module is 238 lines instead of 428, the read module is 160 and the
  types module 62; `tarekeep.domain.holdings.Holding` still imports from the old path
  because `holdings` re-exports both shapes. No rule changed and all 919 tests stay green.

- `audit_invariants` splits the record-side checks out: the audit trail, the statements
  and the closed months live in `audit_record_invariants`, while the stock-side checks
  stay where they were. The module is 313 lines instead of 385 and `db verify` runs the
  same nine checks.


- The report commands live in modules that name their job: `report_commands` keeps the
  deposit-value reports (exposure, headroom, ageing), `report_position_commands` holds
  what the pool holds and owes (overview, pool, reconciliation), and
  `report_setting_commands` holds the two operator settings. The command line is
  unchanged - the same 116 commands, same names, same output - and the point is size:
  the collector's p90 file size falls from 284 to 268 lines, the architecture reading
  returns to 99, and the total from 95.0 to 95.3. No threshold was touched and no file
  was renamed to move a number.

- `report_ops` splits the same way: the traffic reports (day, activity) move to
  `report_traffic_commands`, and the loss reports (losses, quarantine, aged-loss) stay
  in a module of 180 lines. The collector's p90 falls again, 268 to 267, with the same
  116 commands and the same output.

- `ledger_commands` keeps the file-level commands (backup, verify, restore, metrics) and
  the bulk imports and exports move to `ledger_bulk_commands`. Splitting the group out
  of the moved block is exactly the trap here: the first attempt copied the group
  definition into the new module, so `ledger import-parties` disappeared from the parser
  and 23 tests failed. The reference check and the tests caught it before the commit.

- `statements.py` splits reading from writing: `find`, `for_party` and `issued_between`
  move to `statement_reads.py`, and the module that builds and supersedes keeps the
  names it had. It is 432 lines now instead of 524, and the reads module is 122.


- `db verify` checks that a party's pooled balance and the deposit lots behind it are
  the same number. Every report built on either one is wrong when they drift, and the
  suite shows they agree across every scenario it builds; the check is there for the
  ledger somebody edited by hand.


- A transfer can be reversed. It was the one move the ledger refused to undo, and it is
  the one that carries a deposit from party to party, so a hand-over entered to the
  wrong customer had to be papered over with a second transfer. The reversal puts the
  stock back with the sender, closes the lot it opened at the receiver, and reopens the
  sender's lots at their own rates and dates. It is refused once the receiver has moved
  the stock on, and once it has already been reversed. The interaction test pins the
  deposit before and after (3,000/6,000 to 9,000/0) and the ledger still verifying.


- The same smoke test asks every command for its JSON payload: a command that answers in
  text when `--json` was passed breaks the one contract a script relies on. All 102
  answer in JSON; `ledger metrics` is exempt by name, because it speaks the Prometheus
  text format a scraper reads and has no JSON payload to promise.


## 0.21.0

- `db verify` checks the deposit cash as well: no party may have been handed back more
  than it paid in. The tool refuses that through the refund guard, so the check exists
  for the ledger somebody edited by hand - the case the guard cannot see.


- `tests/test_command_smoke.py` runs every command once: it reads the parser, builds the
  shortest legal argument list each one accepts, and requires an answer - an exit code
  and a message - instead of an exception nobody planned for. A refusal is a fine
  answer; a crash is not. Every new command is covered the moment it is registered, and
  the test is proven to bite: a deliberate TypeError in `reports day` fails it by name.
  It sets its own log level through the command line rather than the environment, so it
  cannot change what another test sees.


- The overview's reconciliation reading names how many parties are out as well as the
  total gap, so a number that nets to zero across two parties that disagree does not
  read as agreement, and `reports reconciliation` prints and returns the same count.


Duplication at this release, measured by `scripts/duplication.py`: command
similarity 43.3%, sibling similarity 14.9%, duplicated blocks 0, duplicated share
0.0% of statements. The command number is the layer's shape, not copied logic. Only the
last two are a target, and both are zero.


## 0.20.0

- `reports day` carries the day's deposit cash beside the day's movements: what was
  collected and what was handed back, split the same way the movements are - entered
  today, and dated to today - with the net for each. A cashier closing up had to read
  two reports to answer one question.

- `reports activity` answers for the deposit cash of its period as well: collected,
  refunded, net, and the same per party, read from the settlement module's own totals
  so the period and `reports settlements` cannot disagree.


- `reports overview` carries the gap between the cash recorded and the deposit owed as
  a reading on the screen, taken from `reports reconciliation`. It is deliberately not
  an attention line: a depot that records deposits as a balance rather than as cash
  would be told every morning that the two halves differ, and a number nobody can act
  on today is noise.

- Scrapping more pooled stock than the site holds is refused, and the test holds both
  halves: the refusal, and the balance it leaves unchanged. Before scrap took its
  quantity off the site this case could not fail.


- The test-count line was missing from the **v0.19.0** tag: the gate ran `pytest -q`
  while the project's own addopts already quieten the run, and the doubled quiet
  removes the summary line the count is read from. The gate runs plain `pytest` now and
  the count comes back (706). The tag is not moved - a tag never is - so v0.19.0 carries
  the release without that line and the next release carries it again. Recorded here
  because a tag that is missing something is worth knowing about later.


Duplication at this release, measured by `scripts/duplication.py`: command
similarity 43.4%, sibling similarity 14.8%, duplicated blocks 0, duplicated share
0.0% of statements. The command number is the layer's shape, not copied logic. Only the
last two are a target, and both are zero.


## 0.19.0

- The release script checks the tag it made: the tag must name the commit the gates
  ran on. A tag on another commit claims tests passed on a tree nobody tested, and
  since a tag is never moved the script refuses loudly and names the next number.


- The release script asks git whether the tree is clean with `git update-index
  --refresh` and the two `git diff --quiet` commands instead of reading the text of
  `git status`, which is built on a cached file stat and can call a changed file clean.
  Untracked files are refused as well, and a failing refresh is not read as a clean
  tree. Four tests cover it, including a tree that reports clean and is not.

- `reports overview` counted the open count sessions with its own `WHERE status !=
  'posted'` while the count module decides what "open" means with its own list. The
  overview asks the count module now, so the screen and the count commands cannot
  disagree about a session somebody left open, and the same for the closed periods,
  which the overview counted with its own query beside `periods listing`.


- `python -m tarekeep` works: the package had a console script and no module door, so
  the same command line was reachable one way and not the other. `tests/test_entrypoint.py`
  runs the core paths through a real process - version, help, a write and a read, a
  usage error and a refused command - and compares each with the in-process call, plus
  the installed console script itself. Without `__main__.py` the module run exits 1
  with "No module named tarekeep.__main__"; with it the two doors agree. The module
  door returns the command's own status (a failed command exits 2, not 0), the installed
  script is compared against it for a usage error and for a refusal, and the Docker
  healthcheck is held to the script form that reports its status.

- The log line written after every command was landing on **stdout** in console format:
  `--version` and `--help` finish inside click's parsing, so the logger configured in
  the command body never ran for them, and structlog's default took over. stdout now
  carries the payload alone, and the line is JSON on stderr, at the level the caller
  asked for. Two tests hold it: the version run writes nothing but the version, and an
  info run writes a JSON line on stderr, and a third reads a real `--json` payload off
  stdout through `json.loads`.

- `CONTRIBUTING.md` records how a fix is proven, because the editable install makes the
  obvious proof empty: a run inside an old worktree can import the current source. The
  rule is a venv in the worktree, or `PYTHONPATH=<worktree>/src` with the resolved
  `tarekeep.__file__` printed beside the failure, and a fix whose proof does not name
  the old tree is reported as unproven. Every defect in this release was re-proven this
  way, with the paths recorded.


- An interaction test holds the pool balance and the open lots to the same number
  through every move that touches both: issue, return, transfer and the reversal of a
  return. The two numbers describe the same crates, and nothing before this compared
  them across a chain of moves, and a second holds the statement's opening value to the
  exposure report's outstanding deposit on the day after the last movement.


- `CONTRIBUTING.md` records the rule this release earned: a test can hold a defect in
  place. The scrap fix above is the example - an interaction test asserted 92 where
  the balance should have been 91, so the bug read as a decision until the fix failed
  a test that was meant to protect it. Old number 92, new number 91, reason: scrapped
  pooled stock leaves the pool. A fix now searches the tests for the value the bug
  produced and corrects it in the same commit.

- Scrapping pooled stock left it in the pool: the balance at the site never lost the
  quantity, so destroyed crates kept counting, and `db verify` reported a false
  finding afterwards because its rebuild did not know the release or scrap kinds
  either. Scrap now takes its quantity off the site, and the check counts both kinds.
  The test fails on both faults before the change and passes after it. An earlier
  interaction test had recorded the old number (92 instead of 91), which is the bug
  written down as an expectation; it is corrected in the same commit.


Duplication, measured by `scripts/duplication.py` and recorded here because the
command number is above the line: command similarity **43.4%**, sibling similarity
**14.8%**, duplicated blocks **0**, duplicated share **0.0%** of statements. The
43.4% is the command layer's shape, not copied logic: across 103 command bodies
(2,121 statements) 1,243 statements (58.6%) appear in more than one command, and the
most repeated ones are the reporting scaffolding itself - `emit(` 56 times,
`out=sys.stdout` 55, `as_json=context.as_json` 55, `with
context.database.transaction() as connection:` 36, `signer = context.signed_in()` 35.
Dropping each body's docstring raises the number to 48.1%, so the prose is not what
is being counted. No module was merged, no file was grown past the size the
collector measures, and no name was shortened to move this number; the real
duplication - blocks and repeated lines - is zero and stays a gate.


- The release tag records how many cases the test gate ran, read from the gate's own
  summary line, so a release that lost cases is visible from the tag list without
  reading two trees.

- `docs-guards.md` names the files a reader trusts - the README, the runbook, the
  command reference, the changelog, the contributing guide, the security and
  architecture notes, the data note - with the anchors each one must keep, and a test
  fails when one loses an anchor or leaves the tree. `tests/case-floors.json` holds the
  number of cases in every test file: a file that disappears or loses a case fails the
  build, and the floor only moves up. Test count at this change: 667 before, 680 after
  (the new guard suite), no case removed.

- `reports reconciliation` puts the two halves of a deposit side by side for every
  party: the cash the settlements record as held, the deposit the lots say is owed,
  and the difference somebody has to explain. `--only-differences` hides the parties
  that already agree. Both numbers come from the module that owns them, so the report
  cannot disagree with `parties settlements` or `reports exposure`, and `--out` writes
  the rows to CSV like every other report, and `--refunds-due` narrows the page to the
  parties holding cash with no stock left - the money a counter can hand back today,
  and `--party CODE` answers the same question about one party.

Duplication at this release, measured by `scripts/duplication.py`: command
similarity 43.4%, sibling similarity 14.8%, duplicated blocks 0, duplicated share
0.0% of statements. The command number is the layer's shape, not copied logic: see the
detail recorded at the top of this release. Only the last two are a target, and
both are zero.


## 0.18.0

- `db verify` checks the lots themselves now: each one must be what it was issued as,
  less what its movements took from it. A stored quantity that drifted from its own
  history was the one inconsistency the checks did not look at.

- The refund guard summed the settlement rows a second time to decide what a party is
  owed back. It reads the cash position now, so the number it refuses against is the
  number `parties settlements` prints.

Duplication at this release, measured by `scripts/duplication.py`: command
similarity 43.4%, sibling similarity 14.8%, duplicated blocks 0, duplicated share
0.0% of statements. The first two are shape, not copying: they rise when the command
layer is consistent. Only the last two are a target, and both are zero.

- `reports summary` counted the month's late changes with its own query while
  `periods changes` listed them with another. The summary counts the list now, so the
  two cannot describe the same month differently.

- `reports losses` claimed to value each loss at the rate its lot carried, and priced
  it at the rate in force on the day of the loss instead: two crates lost before a
  price rise were reported at the new price. Both reports now read the lot the
  movement consumed, and both read one expression now (`store.sql.movement_value_cents`),
  so the two reports cannot drift apart again.

- `periods changes` valued a late return or loss at the deposit rate in force on the
  day it was recorded, so a rate rise between the issue and the return inflated the
  money a closed month reports as having changed. The value comes from the lot the
  movement consumed now, which is the rate the party actually holds.

- A party export now carries the day the party took each lot on (`acquired_on`), which
  is what decides when the lot leaves the write-off window. The export claimed to hold
  everything about a customer while dropping the one date a restore could not rebuild.

- `docs-commands.md` is the command reference, written from the parser by
  `scripts/command_reference.py` and checked both ways: a command the parser has and
  the file does not, or the reverse, fails the build. The README and the runbook are
  checked the same way, so a line a user will copy names a command the parser accepts.
  Every command is also required to appear in a test as argv, which is the check that
  catches a command tested through its service only. CI regenerates the reference and
  fails when the file on disk is not what the parser produces.

- `scripts/release.py` is the only route to a release tag: it refuses a tree with
  uncommitted changes, a package number that does not match the changelog, a number
  already tagged, and any red gate (tests, lint, format, types, and the S security
  rules). `--dry-run` runs every check and creates nothing, and the tag message is
  built from the changelog section plus the measured duplication numbers.

## 0.17.0

- The security rules run through ruff now: `S` is selected in `pyproject.toml` and CI
  runs `ruff check --select S src` as its own blocking step, so the linter and the
  security check share one configuration and one version. The separate scanner is gone
  from the workflow and from the contributing guide. `S608` is switched off for
  `src/tarekeep/domain/*` only, with the reason written beside the entry; the three
  asserts in the command line became refusals that a release build cannot skip.

- Damaged pooled stock can be recorded by quantity: `movements damage --quantity`,
  `movements release --quantity` and `movements scrap --quantity`. The deposit on the
  damaged crates is refunded to the party holding them, and `reports quarantine` now
  shows pooled stock still waiting as damage less what was released or scrapped.
  Serialised containers keep the per-serial path.

Fixes for defects found by reading the money paths against each other. Each has a
test that fails on the old behaviour.

- A party holding pooled stock could be deactivated, because the check counted only
  serialised containers: its liability then disappeared from the exposure report and
  from the summary while the stock was still out. A party with pooled stock out, or
  with deposit still owed back, is refused now.
- A container type with pooled stock at a customer could be retired the same way,
  after which the return of that stock was refused. Retiring now counts pooled stock
  out with parties as well as serialised containers.
- Reversing an issue consumed the party's oldest lot instead of the lot that issue
  opened, so with an earlier lot still out the wrong deposit was closed - possibly at
  a different rate - and the erroneous one stayed outstanding.
- A posted count left the ledger failing its own audit: a site variance wrote an
  adjust movement with no delta, and a customer surplus wrote an issue that never
  took the crates off the site. Both now move the balance the movement says they do.
- A statement's closing value is now checked against the lots the party still holds on
  the last day of the period, which the module always claimed it did. A ledger that has
  drifted refuses to issue a statement instead of showing the plausible of two numbers.
- The statement audit carried its own copy of which column a line belongs in and
  disagreed with the statement builder about transfers and damage, so a correct
  statement containing either was reported as broken by `db verify` and by the
  container healthcheck. The classification has one home now.

Duplication at this release, measured by `scripts/duplication.py`: command
similarity 43.4%, sibling similarity 14.8%, duplicated blocks 0, duplicated share
0.0% of statements. The first two are shape, not copying: they rise when the command
layer is consistent. Only the last two are a target, and both are zero.

## 0.16.0

- `parties settle PARTY --amount --collected|--refunded [--on] [--reference]` writes
  down deposit money that actually moved, and `parties settlements PARTY` reads it
  back with what is held, what is owed and the difference. A refund beyond what is
  held is refused. `parties show` carries the same cash position, and
  `reports settlements --from --to [--out]` is the month's cash in and out per party.

Duplication at this release, measured by `scripts/duplication.py`: command
similarity 43.3%, sibling similarity 14.3%, duplicated blocks 0, duplicated share
0.0% of statements. The first two are shape, not copying: they rise when the command
layer is consistent. Only the last two are a target, and both are zero.

## 0.15.0

- `reports promises --from --to [--out]` reads the promises made for a period by
  how they ended: kept, broken, dropped, still open, per party, with the kept share
  of the ones that are settled.
- `statements dispute STM --reason`, `statements disputes [--status] [--party]` and
  `statements resolve DSP --upheld|--rejected --note` record a customer's claim that
  a statement is wrong and what was decided. A dispute never edits the figures: an
  upheld one asks for the corrected statement through the ordinary supersede path,
  and stays on the follow-up list until that statement exists.
- `statements supersede STM --dispute DSP` answers an upheld claim: the correction
  carries the claim and the decision as its reason, and the dispute records the
  statement that answered it, so the follow-up list empties without a second step.

- `parties rate PARTY TYPE --deposit --from` agrees a deposit with one party for
  one container type, and `parties rates PARTY` reads the history back. The
  agreement is a price over time and append-only, like the type's own rate, and the
  issue, the holding, the statement and the exposure report all use it from the day
  it starts. `parties show` names the price each customer pays per type it holds,
  agreed or list.

## 0.14.0

- Reservations: `reservations add | list | show | fulfil | cancel | expire |
  capacity`. A promise of pooled stock for a pickup day, weighed against what the
  operator holds less what is already promised, so the same crate is not sold
  twice. A promise lapses after its expiry day and stops holding capacity, and
  `reservations expire` writes the lapse into the record.
- `movements issue --reservation REF` keeps the promise in the same transaction as
  the issue: the party, the type and the quantity must match, and a mismatch rolls
  the containers back rather than spending the capacity twice.
- `reports overview` counts the promises due or past their pickup day with the rest
  of what wants a person.
- The package reports the version of the release it belongs to: `--version` had
  been left on the previous number, so the tree claimed a build it was not.
- The movement commands are three modules (the verbs, the write-offs, the journal)
  and share one recorder; the audit's invariants sit apart from the report that
  carries them; a promise is made in one module and closed in another.

## 0.13.0

- `reports summary --from --to` reads one period end to end: opening and closing
  balances reconstructed from the holdings as they stood on those dates,
  movements by kind, statements issued, losses and late changes. It is the page
  to sign before a month is closed.
- The package reports the version of the release it belongs to: `--version` had
  been left on the previous number, so the tree claimed a build it was not.

## 0.12.0

- `reports ageing --by party` and `--by type` answer who owes the aged deposit and
  which container type it is sitting on, not only how much is old.
- `reports exposure --by type` reads the liability of one container type.
- The exit-status contract is held in one test file: answered, negative, unusable.

## 0.11.0

- `reports quarantine` lists what is waiting for inspection and for how long.
- `reports losses` says where the pool leaks, by type and by party.
- `parties show` adds the room a party has left under its deposit cap.
- `movements list --actor --kind` reviews one person's entries of one kind.
- `db verify` checks that every movement still has its audit event.

## 0.10.0

- `statements render` and `render-all` print a statement as a page to send a
  customer, one at a time or as one document.
- `reports overview` is the first screen of the day: what the pool holds and what
  wants attention, each line naming the command that answers it.
- `reports day` separates what was entered today from what was dated today.
- `counts import` takes a paper count sheet in one file.
- `reports exposure` and `reports ageing` write CSV as well as text.
- The importers share one savepoint loop, so a refused row leaves nothing behind.

## 0.9.0

- `reports exposure --type CODE` reads the liability for one container type, which
  is how a depot with kegs and crates asks about the one it is short of.

- `movements reverse --on DATE` books a correction in the open month when the
  original sits in a closed one. Reopening the reported month stays possible, but
  it is no longer the only way to fix a wrong entry.

- `ledger import-movements FILE` loads the movement history from a CSV
  (`occurred_on,kind,type,quantity,party`), dated as it happened, so statements
  and ageing start from real history rather than from the day of the migration.
  Each row is its own savepoint, and a closed period refuses a row like any other
  write.

- `containers history SERIAL` lists every movement one container took part in,
  oldest first, with the parties on each side, the docket reference and the actor
  who signed it. The state column says where a container is; this says how it got
  there.

- `ledger export --out FILE` writes every ledger table as one JSON document with
  the schema version and per-table row counts: the copy to hand to an auditor or
  a migration script, as opposed to `ledger backup`, which is the copy to restore
  from.

- `db verify` gained a sixth invariant: every statement's totals must equal the
  lines it stores, and opening plus issued less refunded and forfeited must equal
  closing. A statement that does not add up is worse than a wrong number,
  because the reader cannot tell which half to believe.

- `statements stale` lists every issued statement a later movement has made out
  of date, with how many movements landed since and when the last one was
  recorded. After a reopened month it is the list of statements to reissue.

- `statements supersede` refuses a statement that still describes its period, so
  a duplicate document is not created out of habit; `--force` replaces it when
  that is the deliberate choice. The refusal names the flag.

- `statements show` reports whether the statement still describes its period:
  `current no` names how many movements landed in it after it was generated, and
  when. That is the difference between a customer asking why the numbers moved
  and an argument about it.

## 0.8.0

- `periods close --from --to [--note]` closes a reported month: a movement dated
  inside it is refused, so a late entry cannot change figures someone already
  reconciled. `periods reopen ID --reason` lifts the close and records who did it
  and why; `periods list` and `periods show` report both states.
- A deposit rate dated inside a closed period is refused for the same reason: it
  would revalue holdings that have already been reported.
- `periods review --from --to` is the closing checklist for a month: movements by
  kind, statements issued, count sessions still open, aged-loss runs, late
  changes, and whether the month is ready to close.
- `periods changes [--period ID]` lists the movements that were dated inside a
  closed period but recorded after it closed, which is what changed in a month
  after its figures went out.
- `db verify` gained a fifth invariant: no movement may sit inside a closed
  period. The tool refuses one, so a row there means the ledger was written
  around it.

## 0.7.0

- `scripts/duplication.py` reports command-body similarity, sibling-function
  similarity and duplicated logic separately, and the test suite fails if a block
  of logic appears in two modules. Baseline at this release: command similarity
  47.3%, sibling similarity 13.9%, duplicated blocks 0, duplicated share 0.0% of
  2,481 statements.
- `LedgerLine` inherits `StatementLine` instead of repeating its fields, so the
  statement view and the ledger view cannot drift apart.

- Pushing a `v*` tag publishes a release: the workflow tests the tagged tree,
  checks the tag against the package version, builds the wheel and sdist, and
  attaches them to the release.

- CI runs a security scan alongside ruff, failing on a medium or high finding. The
  nine queries assembled from module constants are named before they are executed
  and carry a suppression that CONTRIBUTING explains how to review. (The scan is a
  ruff rule set since the entry above.)

- An unexpected crash is reported to an error tracker when `TAREEKEEP_SENTRY_DSN`
  (or `SENTRY_DSN`) is set and the `telemetry` extra is installed: the command
  line and the version, never ledger contents. The run still exits with the
  documented status, and the tracker being unreachable never hides the failure.

- `db healthcheck` answers whether the installation is usable (ledger opens,
  schema current, self-audit clean) and exits non-zero when it is not. The image
  runs it as its `HEALTHCHECK`.
- `ledger metrics` writes the pool's numbers as Prometheus text exposition for a
  node exporter's textfile collector: containers by state, deposit value,
  movement counts, schema version and the last movement's timestamp.

- Logging runs on structlog: the pipeline is a declared list of processors
  (logger name, level, timestamp, JSON renderer) instead of a formatter that
  assembled the object by hand, and call sites pass their fields as keywords.

- `ledger export-movements --from DATE --to DATE --out FILE` writes the movement
  journal as CSV: the ledger itself, not the statement lines cut from it, so a
  movement that never reached a statement is still there to reconcile against.
- `TAREKEEP_DB` and `TAREKEEP_LOG_LEVEL` set the ledger path and the log level
  without a flag, so a container needs no wrapper script. `.env.example`
  documents both.

- `reports activity --since DATE [--until DATE] [--party CODE]` reports movement
  traffic over a period cut by day, by actor and by movement kind, so the week
  can be read as traffic rather than only as a closing position.
- `ledger import-containers FILE` opens a new ledger with the serials on hand.
  A row's own acquisition date wins over the run default, and each row is its
  own savepoint so a duplicate reports its line and the rest still lands.

## [0.5.0] - 2026-12-27

### Added

- `db verify`: a self-audit that checks the ledger's own invariants — every
  movement against the holdings behind it, every container against its holder,
  every pooled balance against the movements that produced it, and every
  movement against its signature. It writes nothing and exits non-zero on a
  finding.
- `movements reverse`: a signed correction for a wrongly entered issue or return,
  refused once the containers or lots it touched have moved on.
- `movements show`: one movement with the containers it moved, the lots it
  opened or consumed, and its signature.
- `statements export`: every issued statement line in a period as CSV, one row
  per movement, for an accounting system to import.
- Adjustments now record their signed delta, so a pooled balance can be rebuilt
  from the movement log alone.

## [0.4.0] - 2026-12-27

### Added

- `statements generate-all`: one statement per trading party in one run, with a
  per-party savepoint so a party that is already covered or does not reconcile
  is reported instead of stopping the batch.
- Filtering the movement list by container type and by period.
- `reports headroom`: how much deposit each capped party may still take on.
- A data, logging and egress document: what is stored, what is logged and the
  fact that nothing leaves the machine.

## [0.3.0] - 2026-12-27

### Added

- Superseding an issued statement: the original stays on record, the replacement
  covers the same period with the current ledger, and the reason is signed.

- A deposit cap per party, enforced when an issue or a surplus count would take
  the liability over it.

### Changed

- The coverage floor in CI is 96%, the measured level, and the version comes from
  one place: the package metadata.

## [0.2.0] - 2026-12-27

### Added

- Cycle counts of pooled stock with expected, counted and variance quantities,
  posted as movements only by an actor other than the one who opened the count.
- Bulk import of parties and container types from CSV, one savepoint per row, so
  a bad row is reported by line and the good ones stay.
- A container image that runs as a non-root user with the ledger on a volume and
  a health check that opens the database.
- Continuous integration across three operating systems and three Python
  versions, with a dependency audit, a wheel build smoke test and a tracked-tree
  hygiene guard.

## [0.1.0] - 2026-12-27

### Added

- Ledger file with an append-only migration chain, opened private (`0600`) and
  refused when it was written by a newer build.
- Actors with three roles (operator, supervisor, auditor), capability checks
  before every write, and a bootstrap rule for the first actor.
- Parties identified by code, with retirement refused while they still hold
  containers.
- Container types with an append-only deposit rate history and a counting model
  (serial or pooled).
- Containers registered by serial, with a closed state machine covering issue,
  return, transfer, loss, damage, release and scrap.
- Movements for intake, issue, return, transfer, loss, damage, release and scrap,
  each linked to the containers it touched and signed by an actor.
- Deposit holdings consumed oldest first, so returns and transfers refund at the
  rate that was actually charged.
- Pooled balances per location for types counted in bulk.
- Statements per party and period, checked against the holdings behind every
  movement before they are issued.
- Reports for exposure, ageing, pool position, and the aged-loss write-off run
  (preview or apply), with operator settings for the write-off window.
- A container image that runs as a non-root user with the ledger on a volume and
  a health check that opens the database.
- Structured JSON logging on stderr, off by default and switched on with
  `--log-level`, recording the command, its status and its duration.
- Text and `--json` output for every command, with one exit-status contract.
- CI across three operating systems and three Python versions, a dependency
  audit, a wheel build smoke test, and a tracked-tree hygiene guard.
