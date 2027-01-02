# Command reference

Every command the parser accepts, with the line of help it prints. The file is
written from the parser by `python scripts/command_reference.py`; a command that
is missing here is a command nobody wrote down, and a command listed here that
the parser does not know is a promise the tool cannot keep.
`tests/test_command_reference.py` fails if this file and the parser disagree.

## tarekeep

- `tarekeep` - Deposit and returnable-container pool accounting.

## actors

- `tarekeep actors` - People and processes that sign changes.
- `tarekeep actors activate` - Let a deactivated actor sign changes again.
- `tarekeep actors add` - Add an actor.
- `tarekeep actors deactivate` - Stop an actor signing changes.
- `tarekeep actors list` - List actors.
- `tarekeep actors rename` - Rename an actor; the id and its signature history stay.
- `tarekeep actors show` - Show one actor by name or id.

## containers

- `tarekeep containers` - Individual containers, tracked by serial number.
- `tarekeep containers gaps` - Which numbers in a range the pool never received.
- `tarekeep containers history` - Every movement one container took part in, oldest first.
- `tarekeep containers list` - List containers by serial.
- `tarekeep containers note` - Change what the yard knows about one container.
- `tarekeep containers register` - Add one container to the pool, available on site.
- `tarekeep containers register-batch` - Add a numbered delivery of containers in one go.
- `tarekeep containers show` - Show one container by serial or id.

## counts

- `tarekeep counts` - Physical counts of pooled stock, and the variances they turn up.
- `tarekeep counts cancel` - Cancel an open or closed count without posting it.
- `tarekeep counts close` - Freeze the variances once every line has been counted.
- `tarekeep counts import` - Fill a count session from a CSV of type and counted quantity.
- `tarekeep counts list` - Sessions that are not posted yet.
- `tarekeep counts open` - Start a count and snapshot what the ledger expects to find.
- `tarekeep counts post` - Book the variances as movements; needs an actor other than the counter.
- `tarekeep counts record` - Record the quantity found for one type.
- `tarekeep counts show` - Show one count with its lines.

## db

- `tarekeep db` - Inspect and maintain the ledger file.
- `tarekeep db healthcheck` - Answer whether this installation is usable, for a supervisor to poll.
- `tarekeep db migrate` - Apply any migrations this build carries.
- `tarekeep db status` - Show where the ledger lives and what it holds.
- `tarekeep db verify` - Check the ledger's own invariants and report every finding.

## ledger

- `tarekeep ledger` - Copy, verify and export the ledger itself.
- `tarekeep ledger backup` - Write a verified copy of the ledger.
- `tarekeep ledger export` - Write the whole ledger as one JSON document, table by table.
- `tarekeep ledger export-movements` - Export the movement journal for a period as CSV for reconciliation.
- `tarekeep ledger export-party` - Export everything the ledger holds about one party as JSON.
- `tarekeep ledger import-containers` - Import serial-tracked containers from a CSV with serial and type columns.
- `tarekeep ledger import-movements` - Import the movement history from a CSV, dated as it happened.
- `tarekeep ledger import-parties` - Import parties from a CSV with code, name and an optional role column.
- `tarekeep ledger import-types` - Import container types from a CSV with code, name, tracking and deposit.
- `tarekeep ledger metrics` - Write the pool's numbers in Prometheus text exposition format.
- `tarekeep ledger restore` - Materialise a verified copy of a backup at a new path.
- `tarekeep ledger verify` - Check a copy: its integrity and the schema it was written with.

## letters

- `tarekeep letters` - Printed pages for customers and for the yard.
- `tarekeep letters balance-note` - Write the page that puts one customer's account on a single sheet.
- `tarekeep letters cap-warning` - Write the letter that tells a customer where their deposit cap now stands.
- `tarekeep letters count-request` - Write the note that asks a site to have its stock ready to count.
- `tarekeep letters count-result` - Write the page that tells a customer what the count at their site found.
- `tarekeep letters count-sheet` - Write the sheet the yard counts pooled stock against.
- `tarekeep letters delivery-note` - Write the note the driver counts the van against at the door.
- `tarekeep letters demand` - Write the letter that asks a customer for the deposit their stock carries.
- `tarekeep letters demand-run` - Write the covering note for a run of demand letters.
- `tarekeep letters dispute-answer` - Write the answer to a customer's query on a statement.
- `tarekeep letters handover` - Write the page one shift leaves for the next.
- `tarekeep letters hold-lapse` - Write the note that warns a customer their hold is about to lapse.
- `tarekeep letters intake-receipt` - Write the receipt for the containers a customer brought back.
- `tarekeep letters labels` - Write a sheet of labels for the serials registered in the period.
- `tarekeep letters load-board` - Write the board the yard loads from on the morning of the pickups.
- `tarekeep letters loss-notice` - Write the notice that tells a customer what was written off against them.
- `tarekeep letters missed-pickup` - Write the note that chases a promise the customer did not come to collect.
- `tarekeep letters overdue` - Write the work list for stock that has been out too long.
- `tarekeep letters overdue-notice` - Write the notice that tells a customer their stock has been out too long.
- `tarekeep letters pool-sheet` - Write the sheet that goes on the wall beside the gate.
- `tarekeep letters promise` - Write the note that confirms a promise to a customer.
- `tarekeep letters quarantine-note` - Write the note that goes with a customer's containers that are out of service.
- `tarekeep letters rate-change` - Write the letter that tells a customer their agreed deposit rates.
- `tarekeep letters receipt` - Write the receipt for one deposit payment.
- `tarekeep letters refund-note` - Write the note that goes with money handed back to a customer.
- `tarekeep letters refund-offer` - Write the page that offers a customer the deposit the depot is still holding.
- `tarekeep letters statement-chase` - Write the letter that asks a customer to settle the statements already sent.
- `tarekeep letters statement-run` - Write the covering note that goes out with a run of statements.
- `tarekeep letters transit-manifest` - Write the page the driver and the customer both sign for a carrier's load.
- `tarekeep letters visit-brief` - Write the brief a rep reads before walking into a customer.
- `tarekeep letters writeoff-run` - Write the page that records the aged stock written off in a period.

## movements

- `tarekeep movements` - What happened to the pool, one recorded change at a time.
- `tarekeep movements correct-quantity` - Put the quantity of a pooled issue right, at its original deposit and age.
- `tarekeep movements damage` - Take damaged containers out of service for inspection.
- `tarekeep movements intake` - Take new pooled stock onto the operator's site.
- `tarekeep movements issue` - Send containers out and open the deposit they carry.
- `tarekeep movements list` - List movements, newest first, optionally for one party, type or period.
- `tarekeep movements loss` - Record containers as lost; the deposit is forfeited.
- `tarekeep movements release` - Put inspected containers back into service.
- `tarekeep movements return` - Take containers back and release the deposit they carried.
- `tarekeep movements reverse` - Record the opposite of a wrongly entered issue, return, transfer or loss.
- `tarekeep movements scrap` - Destroy inspected containers and take them out of the pool.
- `tarekeep movements show` - Show one movement with the containers, lots and signature behind it.
- `tarekeep movements transfer` - Move custody between parties, carrying the deposit with it.

## parties

- `tarekeep parties` - Customers, carriers and depots the pool moves through.
- `tarekeep parties account` - One party's deposit account for a period: opening, what moved, what is open.
- `tarekeep parties activate` - Resume trading with a party.
- `tarekeep parties add` - Register a party under a code.
- `tarekeep parties contact` - Record how to reach a party, or clear a detail with an empty value.
- `tarekeep parties deactivate` - Stop trading with a party that holds nothing.
- `tarekeep parties history` - Every change recorded on a customer, newest first.
- `tarekeep parties limit` - Cap how much deposit a party may carry, or lift the cap.
- `tarekeep parties limits` - Every deposit cap a party has had, oldest first.
- `tarekeep parties list` - List parties by code.
- `tarekeep parties merge` - Fold a duplicate party into the one that survives.
- `tarekeep parties pay-out` - Hand back every refundable deposit as one run.
- `tarekeep parties pay-outs` - Every refund run, newest first, with what it paid.
- `tarekeep parties rate` - Agree a deposit with one party for one container type.
- `tarekeep parties rates` - Every deposit agreed with one party, oldest first.
- `tarekeep parties rename` - Change the name behind a code.
- `tarekeep parties reverse-pay-out` - Undo a whole refund run, one correction per refund it paid.
- `tarekeep parties reverse-settlement` - Correct deposit money written down wrongly, by recording its opposite.
- `tarekeep parties settle` - Write down deposit money taken from a party or handed back.
- `tarekeep parties settlements` - Deposit money that moved for one party, oldest first.
- `tarekeep parties show` - Show one party by code or id, with what it holds and what it may hold.
- `tarekeep parties tag` - Put one or more labels on a customer.
- `tarekeep parties tags` - The labels on one customer, or every label in use with how many carry it.
- `tarekeep parties untag` - Take one or more labels off a customer.
- `tarekeep parties withdraw-rate` - Withdraw a future agreed deposit price before any lot uses it.

## periods

- `tarekeep periods` - Close the months that have been reported, and reopen one when it must be.
- `tarekeep periods changes` - What landed in a period after its figures went out.
- `tarekeep periods close` - Close a period so nothing more can be posted into it.
- `tarekeep periods list` - The closed periods, newest first.
- `tarekeep periods reopen` - Lift a close, recording who did it and why.
- `tarekeep periods review` - What a month holds, and whether it is ready to close.
- `tarekeep periods show` - One closed period, with the reopen that lifted it when there was one.

## reports

- `tarekeep reports` - What the pool is worth and where it is.
- `tarekeep reports activity` - Movement traffic over a period, by day, actor and movement kind.
- `tarekeep reports actor-months` - Changes each actor signed, month by month, the busiest month first.
- `tarekeep reports adjustments` - Every adjustment in the period, the biggest move first, with who signed it.
- `tarekeep reports aged-loss` - Preview or charge deposits older than the write-off window.
- `tarekeep reports ageing` - Deposit value by how long it has been outstanding.
- `tarekeep reports audit-kinds` - The period's recorded changes by kind, the most frequent first.
- `tarekeep reports audit-load` - Recorded changes day by day over the period, the busiest day first.
- `tarekeep reports cap-events` - Every change to a customer's deposit cap in the period, newest first.
- `tarekeep reports cap-months` - Customers past their cap at each month end, the furthest past named.
- `tarekeep reports cash` - Deposit cash held against deposit owed, at each of the last month ends.
- `tarekeep reports cash-flow` - The parties that moved the most deposit money in the period, biggest first.
- `tarekeep reports closed-periods` - The closed periods, newest first, with what each one came to.
- `tarekeep reports collection-rate` - Deposit charged over a period against the cash that came in over it.
- `tarekeep reports collection-run` - Parties owing deposit, biggest gap first, with when they last paid.
- `tarekeep reports collection-trend` - Deposit charged against cash collected at each of the last month ends.
- `tarekeep reports contact-gaps` - The customers holding something with no phone and no email on file.
- `tarekeep reports contact-trail` - Contact edits in the period, the newest first, with which details moved.
- `tarekeep reports container-age` - Serials still in service, the oldest first, with how long they have served.
- `tarekeep reports container-value` - What each type is worth in deposit, split between out and on site.
- `tarekeep reports corrections` - Every deposit correction in a period, with the receipt it cancels.
- `tarekeep reports count-coverage` - Every type with when it was last counted, the stalest first.
- `tarekeep reports count-post-lag` - Counts posted in the period, the longest wait between closing and posting first.
- `tarekeep reports count-sites` - Customer sites holding stock, the one counted longest ago first.
- `tarekeep reports count-turnaround` - Counts closed in the period, the longest stretch from opening to closing first.
- `tarekeep reports count-value` - Posted count variances in the period, valued at the deposit rate, the biggest first.
- `tarekeep reports count-value-trend` - Posted count variances at each of the last months, the newest first.
- `tarekeep reports count-variance` - What the posted counts found against the ledger, per container type.
- `tarekeep reports coverage` - The pool's value against the deposit money held against it.
- `tarekeep reports daily-cash` - Deposit money in and out each day, with the balance it left.
- `tarekeep reports damage-rate` - Damage against issues per container type, the worst rate first.
- `tarekeep reports day` - What was entered today, and what was dated today.
- `tarekeep reports delivery-lag` - Statements handed over in the period, the longest wait before handover first.
- `tarekeep reports delivery-methods` - Statements handed over in the period, counted by the way they went out.
- `tarekeep reports deposit-balance` - Collected against refunded per customer over the whole book, the largest held first.
- `tarekeep reports deposit-months` - Deposit owed at each of the last month ends, split by type.
- `tarekeep reports deposit-summary` - The deposit charged, collected and held over a period, and the gap it left.
- `tarekeep reports dispute-load` - Every open dispute, the oldest first, with the money behind the statement.
- `tarekeep reports dispute-outcomes` - Disputes decided in the period, counted by how they went, with the money behind them.
- `tarekeep reports dispute-rate` - Disputes against statements issued, per customer, the highest rate first.
- `tarekeep reports dispute-turnaround` - How long each customer waited for an answer, the slowest first.
- `tarekeep reports dormant` - Customers nothing has been recorded for in a long time, with what they still hold.
- `tarekeep reports dormant-cash` - Customers holding deposit money with nothing recorded for a long time.
- `tarekeep reports empty-statements` - Statements issued in the period with no line on them, the newest period first.
- `tarekeep reports exposure` - Deposit value outstanding per party, at the rate each lot was charged.
- `tarekeep reports first-issues` - Customers whose first issue fell in the period, the newest first.
- `tarekeep reports first-payment` - Customers that took stock before they ever paid, the longest wait first.
- `tarekeep reports first-return` - Customers that took stock and never brought any back, then the longest waits.
- `tarekeep reports handover` - One day for the shift change: what moved, what was paid, what wants attention.
- `tarekeep reports handovers` - Every statement handed to a customer over a stretch of days.
- `tarekeep reports headroom` - How much deposit each capped party may still take on.
- `tarekeep reports hold-value` - Open promises per type with what they hold, the most stock first.
- `tarekeep reports holds-due` - Open promises whose hold lapses within the window, the soonest first.
- `tarekeep reports in-transit` - Serials with a carrier, the longest on the road first, with what they carry.
- `tarekeep reports issue-frequency` - Issues per customer per month over the stretch, the busiest first.
- `tarekeep reports issue-size` - Containers per issue per customer over the period, the biggest handful first.
- `tarekeep reports late-months` - Stock that had been out too long at each of the last month ends.
- `tarekeep reports late-returns` - The lots that have been out with customers past the threshold, oldest first.
- `tarekeep reports liability` - What the deposit owed on a day, per party and container type.
- `tarekeep reports loss-by-party` - Containers that left the pool in the period, by customer, the worst first.
- `tarekeep reports loss-by-type` - Containers that left the pool in the period, by type, the worst first.
- `tarekeep reports loss-months` - Containers that left the pool each month, and what their deposit cost.
- `tarekeep reports losses` - Where containers were lost, damaged, released or scrapped, and what it cost.
- `tarekeep reports merge-trail` - Merges recorded in the period, the newest first, with the code that disappeared.
- `tarekeep reports movement-gaps` - The days in the stretch with no movement on them, the earliest first.
- `tarekeep reports movement-lag` - Movements written late, the latest entry first.
- `tarekeep reports new-parties` - Accounts opened in the period, with what they hold now, the biggest first.
- `tarekeep reports no-show-cost` - Lapsed promises per type with what they held, the most stock first.
- `tarekeep reports no-shows` - Reservations whose pickup day has gone by and nobody came.
- `tarekeep reports notes` - Movements whose note holds the word, the newest first.
- `tarekeep reports oldest-lots` - Open deposit lots, the one out longest first, with what it is still worth.
- `tarekeep reports open-statements` - Statements issued in the period with no collection behind them, the oldest first.
- `tarekeep reports over-cap` - Customers past their cap on the day, the furthest past first.
- `tarekeep reports override-rate` - Issues let past the cap against all issues, per customer, the highest rate first.
- `tarekeep reports overrides` - Every issue that was let past a deposit cap, with the reason and the signer.
- `tarekeep reports overview` - One screen: what the pool holds, and what wants attention today.
- `tarekeep reports party-credit` - Customers holding more cash with the depot than their stock carries, the largest first.
- `tarekeep reports party-mix` - Each customer's stock split by container type, the biggest holder first.
- `tarekeep reports party-months` - Deposit charged per customer per month, the newest month first.
- `tarekeep reports party-payment-speed` - Statements issued in the period, grouped by customer, the slowest average first.
- `tarekeep reports party-return-rate` - Containers back for every hundred issued, per customer, the weakest rate first.
- `tarekeep reports party-share` - Each customer's share of the deposit book, the biggest first.
- `tarekeep reports party-statement-gap` - Customers whose stock moved in the period with no statement over it, the busiest first.
- `tarekeep reports party-value` - Each customer's whole record: containers handled, deposit taken, statements issued.
- `tarekeep reports payables` - Refundable deposit by how long it has been waiting to go back.
- `tarekeep reports payouts` - Every refund run that went out, with what it paid.
- `tarekeep reports pickup-accuracy` - Promises kept in the period, per customer, the latest collectors first.
- `tarekeep reports pool` - Where every container is: serial states and pooled balances.
- `tarekeep reports promise-load` - Open promises per type against the stock standing on site.
- `tarekeep reports promise-months` - Promises by pickup month, with how many were kept and how many lapsed.
- `tarekeep reports promise-parties` - Each customer's promises over a period, the worst record first.
- `tarekeep reports promises` - Promises made for a period, and how many were kept.
- `tarekeep reports quarantine` - Containers waiting for inspection, oldest first.
- `tarekeep reports quiet-actors` - Every actor with the last thing they recorded, the silent ones first.
- `tarekeep reports quiet-stock` - Container types nothing has moved in a long time, with what is standing.
- `tarekeep reports rate-changes` - Every deposit price that took effect in the period, with what was issued at it.
- `tarekeep reports rate-discount` - Stock still out at less than the list rate, the biggest gap first.
- `tarekeep reports rate-drift` - Agreed party rates that differ from the published deposit, widest gap first.
- `tarekeep reports rate-missing` - Holdings with no agreed rate on the book, the biggest holding first.
- `tarekeep reports rate-trail` - Agreed rate changes in the period, the newest first, with what the rate was before.
- `tarekeep reports receipt-gaps` - Deposit money written down in the period with no receipt to check it against.
- `tarekeep reports reconciliation` - Cash held against deposit owed, per party, and the gap between them.
- `tarekeep reports refund-gap` - Refunds in the period against the return before them, the longest wait first.
- `tarekeep reports refund-ready` - Customers owed money with nothing of theirs out, the largest balance first.
- `tarekeep reports refund-runway` - Deposit held per customer against the refund pace, the shortest runway first.
- `tarekeep reports refunds` - Who has paid more than their deposit, and how long that money has been held.
- `tarekeep reports released-holds` - Promises cancelled or lapsed in the period, per customer, the most stock first.
- `tarekeep reports reopened-periods` - Every close that was lifted, the newest reopen first, with who and why.
- `tarekeep reports reservation-lead` - Promises made in the period, the longest lead first.
- `tarekeep reports return-lag-months` - Returns by month, with the average days the containers had been out.
- `tarekeep reports revaluation` - What the outstanding holding of one type would be worth at another rate.
- `tarekeep reports reversals` - Every movement that was corrected in a period, with who and why.
- `tarekeep reports serial-holders` - Serials out with customers, by customer and type, the most first.
- `tarekeep reports serial-lifetime` - How long the serials retired in the period served, per container type.
- `tarekeep reports set` - Change one operator setting.
- `tarekeep reports setting-trail` - Setting changes in the period, the newest first, with what each one was before.
- `tarekeep reports settings` - Show one operator setting.
- `tarekeep reports settlement-cadence` - Each paying customer's average gap between receipts, the slowest payer first.
- `tarekeep reports settlement-clerk` - Receipts in the period grouped by the actor who recorded them, the most receipts first.
- `tarekeep reports settlement-docket-gap` - Receipts in the period with no docket written down, the most money first.
- `tarekeep reports settlement-lag` - Statements issued in the period, the slowest payment behind them first.
- `tarekeep reports settlement-method` - Money taken and paid back in the period, by how it moved, the most first.
- `tarekeep reports settlement-size` - Each customer's receipts with the smallest, largest and average, biggest average first.
- `tarekeep reports settlements` - Deposit money collected and handed back in a period, per party.
- `tarekeep reports signoff-trail` - What each actor posted, issued, closed or reopened in the period.
- `tarekeep reports statement-coverage` - The customers who traded in a period and have no statement covering it.
- `tarekeep reports statement-lag` - Statements issued in the period, the longest wait after the period end first.
- `tarekeep reports statement-lines` - The period's statement lines grouped by container type.
- `tarekeep reports statement-queue` - Each trading customer's current statement, whether it went out, and how long it waited.
- `tarekeep reports statement-superseded` - Every statement a correction replaced, with what the change came to.
- `tarekeep reports statement-trend` - The statements still standing, by the month they cover, the newest first.
- `tarekeep reports statement-undelivered` - Statements issued in the period with no handover recorded, the oldest first.
- `tarekeep reports statement-value` - The money the period's statements carry, per customer and in total.
- `tarekeep reports stock-turns` - Issues against the stock standing on site, per type, the most turns first.
- `tarekeep reports summary` - One period end to end: what moved, what was issued, and what the book was worth.
- `tarekeep reports tag-summary` - Every label with what its customers hold and what cash is on the books.
- `tarekeep reports tag-trail` - Label changes in the period, the newest first.
- `tarekeep reports takings` - Deposit money in and out over a stretch of days, split by how it moved.
- `tarekeep reports top-parties` - The customers carrying the most stock, or the most deposit, right now.
- `tarekeep reports trail` - The signed record, narrowed to one record, one signer, one kind of change.
- `tarekeep reports trend` - What the deposit owed at the end of each of the last months.
- `tarekeep reports turn-time` - How many days a container of each type is out before it comes back.
- `tarekeep reports turnover` - Accounts and types switched on or off in the period, the newest first.
- `tarekeep reports type-demand` - Issues per type per month, the newest month first.
- `tarekeep reports type-flow` - In, out, back and gone per container type over the period.
- `tarekeep reports type-months` - Deposit charged per type per month, the newest month first.
- `tarekeep reports type-return-rate` - Containers back for every hundred issued, per type, the weakest rate first.
- `tarekeep reports unlabelled` - Customers holding stock with no label, the biggest holder first.
- `tarekeep reports unposted-counts` - Count sessions the ledger is still waiting on, the oldest first.
- `tarekeep reports utilisation` - The split of each type between out with customers, on site and in repair.
- `tarekeep reports value-trend` - What the stock out was worth in deposit at each of the last month ends.
- `tarekeep reports week-close` - What moved, what was paid, and what the week left waiting.
- `tarekeep reports weekday-load` - Issues and returns per weekday over the period, the busiest day first.
- `tarekeep reports writeoff-runs` - Every write-off run recorded, the newest first, with what it charged.

## reservations

- `tarekeep reservations` - Promises of pooled stock, and the room left to make another.
- `tarekeep reservations add` - Promise a quantity of one type to a party for a pickup day.
- `tarekeep reservations cancel` - Drop a promise and give its capacity back to the pool.
- `tarekeep reservations capacity` - On-site, promised and free for each container type.
- `tarekeep reservations expire` - Write down every promise whose expiry day has gone by.
- `tarekeep reservations extend` - Push the day a promise stands, on a promise still open.
- `tarekeep reservations fulfil` - Link a promise to a single matching issue or close it by hand.
- `tarekeep reservations list` - Promises that still stand, soonest pickup first.
- `tarekeep reservations show` - Show one promise by id or number.

## statements

- `tarekeep statements` - Period statements of what a party held and what it was worth.
- `tarekeep statements close` - Close an open statement once stock and money have both cleared.
- `tarekeep statements deliver` - Record that a statement reached the customer.
- `tarekeep statements deliver-batch` - Record every current statement nobody has handed over as one print run.
- `tarekeep statements deliveries` - Every statement handed to one party, newest first.
- `tarekeep statements dispute` - Record that a customer says this statement is wrong.
- `tarekeep statements disputes` - Claims that a statement is wrong, newest first.
- `tarekeep statements export` - Export every issued statement line in a period as CSV for accounting.
- `tarekeep statements generate` - Issue a statement for a period, refusing one that overlaps another.
- `tarekeep statements generate-all` - Issue a statement for every active customer, skipping the ones already covered.
- `tarekeep statements list` - List the statements issued to one party.
- `tarekeep statements render` - Write one statement as a self-contained HTML page for a customer.
- `tarekeep statements render-all` - Render every issued statement in a period as one document.
- `tarekeep statements resolve` - Decide a dispute one way or the other.
- `tarekeep statements show` - Show one issued statement with its lines, and whether it is still current.
- `tarekeep statements stale` - Every issued statement that a later movement has made out of date.
- `tarekeep statements supersede` - Replace an issued statement with a corrected one for the same period.
- `tarekeep statements undelivered` - Current statements nobody has recorded handing over.

## types

- `tarekeep types` - Kinds of container and what their deposit is worth.
- `tarekeep types add` - Register a container type with its opening deposit.
- `tarekeep types list` - List container types by code.
- `tarekeep types note` - Write the note on a type, or clear it with an empty value.
- `tarekeep types rate` - Announce a new deposit rate from a date.
- `tarekeep types rates` - Show a type's whole deposit history.
- `tarekeep types rename` - Change a type's display name.
- `tarekeep types restore` - Put a retired type back into service.
- `tarekeep types retire` - Stop issuing a type that has nothing left in circulation.
- `tarekeep types show` - Show one container type.
- `tarekeep types withdraw-rate` - Withdraw a future deposit price before any lot uses it.
