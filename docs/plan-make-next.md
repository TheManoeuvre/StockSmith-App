# Plan — What to make next, and the print queue

Written 2027-01-01, before any code. **Nothing here is built.**

StockSmith knows what orders are short of and what the materials could make. It doesn't say what to
make next, how to order the work, or what to load into a printer. This plan adds that in stages:

1. a **Make** list covering printing and finishing, on screen or printed, useful with no printer connected;
2. **print files** that StockSmith can read, and a **daily print plan** per printer;
3. a **connection to [Bambuddy](https://github.com/maziggy/bambuddy)**, which runs the printers.

The first target is Bambu Lab P2S and H2D. Nothing in stage 1 assumes 3D printing.

---

## 1. Decisions recorded (2027-01-01)

| Question | Decision |
|---|---|
| Print for stock, to order, or both? | Both, set by product. |
| Normal working hours | Queue runs as usual: due orders first, fewest filament changes. |
| Quiet hours | User configurable. Nobody is there to clear plates or change filament; printers can run. A delayed start inside them is fine if the plate is clear and filament loaded. |
| Before quiet hours | Fit shorter prints that finish, and can be cleared, before quiet hours start. |
| Dispatch | Due today means before the day's dispatch time, which is normally before quiet hours. |
| Overnight timing | Jobs are timed to finish near the end of quiet hours, so the day starts with clearing plates. |
| Outcome of a print | Marked by hand after clearing the plate: success or failed. |
| Stopped prints | Estimate the material written off; the user can overwrite it. |
| Plates and colours | A product can need several plates and several colours. |
| Colour choice | Always through variations (for example size, colour 1, colour 2). |
| Spare parts | None held or shared between products. |
| Finishing | A printed item is not ready to sell. It is then finished or assembled, and can fail there too. |
| Printer control | Use Bambuddy over its API. LAN-only mode is acceptable. StockSmith sends no commands to a printer itself. |
| Several printers of one model | Treated as a pool; a job can be pinned. |
| Notifications | Wanted. |
| Audience | The author first. Anything printer-specific is optional for other sellers. |

---

## 2. What already exists

| Need | Existing thing |
|---|---|
| What orders are short of | Dashboard summary (`services/buildability.py`), `services/demand.py` |
| Dispatch deadline | `Order.ship_by_date`, where the marketplace provides one |
| Recording made and failed units | `Build.qty_built` / `qty_failed`, `BuildFailedConsumption` (`services/builds.py`) |
| Print failures burn filament, not hardware | `MaterialCategory.consumed_on_failed_build` |
| Files on a product or one variation | `ProductAsset` under user-defined file types (`AssetFileType`, e.g. 3MF, GCODE). Stored, never read. |
| Materials per variation | Base BOM plus `ProductVariantMaterial` overrides |
| Phone view | See `docs/help/phone-and-tablet.md` |

Gaps: finished products have **no reorder or target level**; a build is **one step**, consuming the
whole BOM at once; files carry **no print time, weight, yield or printer**.

---

## 3. Two stages of making

Making becomes **print, then finish**.

| Step | Stock effect |
|---|---|
| Print succeeds | Print-stage materials leave stock. Units are **awaiting finishing**. |
| Print fails or is stopped | Estimated print materials written off. Units go back on the Make list. |
| Finish succeeds | Finishing materials leave stock. Units become finished stock and are allocated to orders. |
| Finish fails | The printed unit is written off, plus whichever finishing materials were used. Back on the Make list. |

- Each BOM line is used **at print** or **at finish**. The default follows the material category:
  what is consumed on a failed build today is print stage, everything else is finishing.
- A product with no print stage keeps today's one-step build.
- One plate can be marked partly good: 3 printed, 2 good, 1 failed.
- A unit needing several plates is awaiting finishing only when all of them have succeeded. Good
  plates waiting for a reprint are shown as such. They are not a separate stock item.

### Things that must not break

- **Sellable quantity.** Once filament is consumed at print, buildable capacity falls although the
  printed units exist. Units awaiting finishing must count towards what is pushed to marketplaces,
  limited by finishing materials.
- **Demand.** Awaiting-finishing units cover open orders, so they are not printed twice.
- **Cost.** The unit's cost is print materials plus finishing materials, each at the time consumed.
- **Stock take.** Units awaiting finishing are counted separately from finished stock.
- **Personalised orders.** A printed unit made for one order line stays tied to it through finishing.

---

## 4. The Make page

Printing and finishing are two stages of one job, so they share one **Make** page, filtered by
**All · To print · To finish**. One row per product or variation, grouped by product: why it's
needed and by when, how many to print, how many to finish (with the finishing materials to gather),
and whether materials are there. Rows come in this order:

1. Owed to orders.
2. Top-up to a target level (new, optional per product or variation), shown separately and never
   ahead of orders.

Quantity = owed + target shortfall − free finished stock − awaiting finishing − already printing.

Recording a print moves the quantity to To finish; recording a finish makes it ready to ship.

The phone shows the same page, finishing first. The printed list carries both stages; its Make rows
have blank **Made** and **Failed** columns to record from afterwards. The first version (orders
only) has no print times.

---

## 5. Print files

Stock stays per variation, but files follow only what changes the model. For each product the user
marks which attributes **change the model** (style, size) and which are **colour only**. A file is
attached once per combination of the model-changing values. A speaker stand with 4 styles and 5
colours has 20 variations and needs 4 files.

The variation's materials decide the colours. `ProductAsset` attaches to one variation or the whole
product today, so this needs a link by attribute values. One variation can still have its own file
where it is an exception.

Print files attach through the user's file types; a sliced file is recognised by its `.gcode.3mf`
name, whichever type holds it.

A product's print is a list of plates. Each plate records:

| Field | Source |
|---|---|
| Print time, grams per filament, filament type and colour | Read from a sliced `.gcode.3mf` |
| Units or parts yielded | Read if possible; always editable |
| Printer it was sliced for | Read if possible; always editable |
| Which filament is which colour choice | Confirmed once by the user ("filament 1 is colour 1") |

- An unsliced project file has no time or weight; say so.
- A different material type (PETG instead of PLA) needs its own sliced file.
- File weights can fill in a variation's print materials, on request, never silently.

**Unverified:** what can be read from real P2S and H2D files. Check sample files from both (several
copies on a plate, several colours, both H2D nozzles) before building the reader.

---

## 6. The daily plan

Per printer: what to load into which slot, then the jobs in order.

In the app the queue is a **timeline**: a lane per printer on a computer, a vertical list on a
phone. Quiet hours are shaded and their start marked. Held starts, filament swaps and finished
prints waiting on the plate are shown as their own blocks.

With several printers, a phone opens on a list of them all: those needing the user first, each with
a small timeline. Tapping one opens its full timeline. A computer keeps one lane per printer, in a
fixed order, with a **Needs you** strip above (each item with its action) and a marker on those
lanes.

### Working hours

1. Jobs at risk of missing dispatch.
2. Fewest filament changes: blue pot, blue stand, then black pot.
3. Dispatch date, then age of order.

**Spare time** = working time left before dispatch − print time − finishing time. A job is **at
risk** when there is no longer time to print it twice. A failure during quiet hours is only found
when they end, so quiet time doesn't count as time to react. Finishing time is optional per product;
orders with no dispatch date use a configurable default.

### Dispatch time

One time of day (for example the post collection), the same each weekday, with Saturday optional. Anything due that day
must be printed **and finished** before it. An overnight print never helps today's dispatch.

### Before quiet hours

Fill each printer's time with jobs that finish early enough to be cleared before quiet hours start,
in the order above, shorter prints taking a gap a longer one would not fit. Then leave the overnight
plate running.

### Quiet hours

- Set per day of week, in the computer's local time.
- Each free printer gets the plate that best uses the gap, preferring the largest yield that orders
  or targets need, and no new filament change.
- The start is delayed so the print finishes shortly before quiet hours end.
- A job due the next morning starts at once instead and waits on the plate, keeping slack for a reprint.
- "Print immediately" remains available for any job.

Stock targets fill idle time only after every order is covered.

---

## 7. Outcomes and stopped prints

After clearing a plate: **success**, **failed after finishing** (full material written off),
**stopped early** (estimate written off), or **partly good** (split by unit).

For a stopped print, Bambuddy already estimates each filament from the G-code up to the layer
reached ([Spoolman docs](https://wiki.bambuddy.cool/features/spoolman/)). Before it is connected, the
user enters a percentage or layer; a percentage of time is a rough guide to weight and should be
labelled so. The figure is always editable, for anyone who weighs the scrap.

---

## 8. Bambuddy

Use Bambuddy for everything about running a printer, and build none of it here.

| Area | Owner |
|---|---|
| Orders, stock, materials, costs, finishing | StockSmith |
| What to make, order of work, quiet hours, dispatch time | StockSmith |
| Printer connection, sending files, running the queue | Bambuddy |
| Choosing a printer in a pool ("Any P2S") and matching slots | Bambuddy; StockSmith pins timed overnight jobs |
| Live progress, camera, failure detection, maintenance | Bambuddy; link to it |
| Estimating a stopped print's filament | Bambuddy; StockSmith records it |
| Timeline | StockSmith shows the plan, with quiet hours, dispatch and what needs the user |
| "Needs you" alerts | StockSmith's existing notifications (Pushover, Windows toast) |

Keep printer production quiet hours separate from the notification quiet hours StockSmith already has.

[Bambuddy Orders](https://wiki.bambuddy.cool/orders/) is a separate, paid application that takes shop
orders, queues prints, keeps a parts shelf and stock goals, and marks orders shipped. It overlaps
StockSmith and is **not** part of this plan. Its documentation shows Shopify, WooCommerce and Etsy
(by file import); no eBay, Square, hardware materials or finishing step was found.

From its [queue](https://wiki.bambuddy.cool/features/print-queue/) and
[API](https://wiki.bambuddy.cool/reference/api/) documentation (read 2027-01-01, **not tested**):
jobs can be added with a scheduled start, plate and AMS mapping; held for a manual start; and wait
for plate-clear confirmation. No quiet hours, finish-by timing or filament-change ordering was found,
so StockSmith owns those.

- Needs an always-on computer on the printers' network, and LAN Only plus Developer Mode on each
  printer, which gives up Bambu's cloud features.
- Start prints from Bambuddy: on P2S and H2D it can't fully read prints sent with Bambu Studio's
  Print button.
- It is AGPL-3.0. Talk to it over HTTP; copy none of its code.
- Filament stock stays in StockSmith. Bambuddy's inventory is not a second source of truth.
- The API key is a secret, stored like the marketplace credentials.

---

## 9. Build order

| Stage | Contents | Done when |
|---|---|---|
| 0 | Read sample P2S and H2D files | The table in §5 is confirmed or corrected |
| 1 | Make page (print and finish), target levels, two-stage making | A day's work can be run from paper |
| 2 | Print files and plates, reading sliced files | A Make list row says which plates to run |
| 3 | Read printers and slots from Bambuddy; quiet hours, daily plan, outcome marking, alerts | The plan is followed by hand for a few weeks and its choices are trusted |
| 4 | Send jobs to Bambuddy and receive results | A print is recorded without retyping |

---

## 10. Still open

- Must a sheet of the plan name a physical spool, or only material and colour?
- How long a job may sit finished on a plate before it should not be scheduled that way.
- How Bambuddy tells StockSmith a result: notification webhook, polling, or both.

---

## Onboarding & docs impact

- **Seed:** default finishing stage by material category; quiet hours unset, meaning none.
- **Setup:** printers and print files are optional steps, offered to 3D-printing business types only.
- **Help:** update `builds-and-failures.md` and `concepts.md` at stage 1; add a print-queue page at
  stage 3. Empty states for both lists.
- **Existing installs:** products stay one-step until print-stage making is turned on for them.
