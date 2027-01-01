# Plan — Pick list and pack list

Written 2026-11-26 against 0.29.x, straight after storage locations (PR #316) landed. Revised
2026-12-27 against 0.31.0 to add a phone view, and 2026-12-28 against 0.32.0: **the first build is
the pick list only**, picking now moves stock to Awaiting Orders, and location order becomes manual.
The pack list and Packed status (§5) were built 2027-01-01; box stickers were dropped 2027-01-01. **Buyer photo thumbnails print on the pages and compact sheet.** Buyer names are deliberately out of the first build (§7).

Today there is nothing between "this order is ready to ship" and "it's in a box". This plan adds two outputs that close that gap, all driven from a selection of ready-to-ship orders:

1. a **pick list** — what to take off the shelves, grouped by location, totals across orders;
2. a **pack list** — the same detail, one page per order, with multi-quantity lines made obvious
   and the box named;

The pick list can be printed or worked through on a phone (§4.6).

---

## 1. Decisions recorded

| Question | Decision | Consequence |
|---|---|---|
| Does the pick list include packaging (boxes, mailers)? | **Yes** (2026-11-26) | Kitting materials are summed across the selected orders and placed by location like products. |
| Items stored in several places? | **Show the primary place and its quantity; add a secondary place only when the primary can't cover the total** (2026-11-26) | A new placement-aware allocation step (§4.2), not just "primary location". |
| ~~Do boxes get one sticker each?~~ (stickers dropped 2027-01-01) | **Yes — "box 1 of N"** (2026-11-26) | N comes from the confirmed boxes (§5). |
| Multi-box orders | **Must be confirmed before they can be picked or packed** (2026-11-26) | Builds on the existing box check (§5). |
| ~~Sticker printer~~ (dropped) | **The existing label printer** (2026-11-26) | Reuses `BarcodeLabel` / Settings › Labels sizes. |
| Buyer name on printouts | **Ideally every storefront, pending terms. Not in the first build** (2026-11-26) | §7 holds the design and the gate. |
| Paper or phone? | **Both: a print option and a mobile view** (2026-12-27) | One server calculation feeds both (§4.6). Depends on phone access (§2.1). |
| Save the selection and ticks? | **Yes, as a pick run** (2026-12-27) | The phone can open what was chosen on the PC (§4.6). |
| Does picking change the order? | **No "picked" status** (2026-12-27) | Ticks live in the run. Warn if an order is already in an unfinished run. |
| Part-allocated orders? | **Not selectable at first** (2026-12-27) | Only fully ready orders, even though part-allocated ones can be shipped. |
| Who is the pack list for? | **The bench only, at first** (2026-12-27) | No buyer name needed. A slip for the parcel would be a later change. |
| First build? | **Pick list only** (2026-12-28) | Pack list and box stickers wait. |
| What order is the walk in? | **A manual location order** (2026-12-28) | Locations default to A–Z and can be reordered (§4.1). |
| Which place, if there are several? | **Primary first, then fullest others** (2026-12-28) | Same order shipping deducts in. |
| Does picking move stock? | **Yes — each tick moves it to Awaiting Orders** (2026-12-28) | Replaces "a run moves no stock". Unticking moves it back (§4.2). Totals don't change. |
| Is Awaiting Orders picked from? | **No, never** (2026-12-28) | It is the destination. Stock already there is noted, not walked to. |
| Is packaging moved too? | **Yes** (2026-12-28) | One rule for every line. |
| Starting a run on the phone? | **"Pick Ready Orders"** (2026-12-28) | No need to choose orders on the computer first. |
| Order numbers on each row? | **Shown** (2026-12-28) | Helps sorting at the packing desk. |
| Bundles? | **None sold** (2026-12-28) | No bundle handling. |
| Where do personalised units wait? | **Awaiting Orders** (2026-12-28) | So they are never on the walk. |
| How does a paper pick get recorded? | **"Mark all picked"** (2026-12-28) | Then untick anything not found. |
| Short shelf? | **Enter how many were found** (2026-12-28) | That many move; the rest becomes a new line at the next place, or "not found". The shelf's recorded figure isn't corrected — that's a stock take. |

---

## 2. What already exists

Confirmed in the source on `main`, not assumed.

| Need | Existing thing | Path |
|---|---|---|
| Where an item lives, with quantities and a primary place | `locations`, `stock_placements` (`is_primary`), `placement_events` | `backend/app/models/location.py`, `docs/plan-locations.md` |
| "Pick from" per order line | Primary place plus "+N more places" on the order page | `frontend/src/routes/orders/$orderId.tsx` |
| Location order that matches the shelves | Count sheet sorted in shelf order | `docs/plan-locations.md` §7 |
| Which box an order uses | Box check: candidates, confirmation, signature | `backend/app/services/box_check.py` |
| Packaging an order will consume | `OrderKittingAllocation` (reserved/consumed per order and material) | `backend/app/models/kitting.py` |
| Personalisation text | `OrderLine.variation_text` | `backend/app/models/order.py` |
| "Ready to ship" state | `orderFulfilment()` | `frontend/src/lib/orderFulfilment.ts` |
| Which place stock comes from | `apply_stock_delta` and `_take_order` | `backend/app/services/placement_hooks.py` |
| Stock set aside for waiting orders | The built-in **Awaiting Orders** location | `backend/app/services/arrivals.py` |
| Units made for one buyer | `OrderLine.custom_qty`, personalisation services | `backend/app/services/order_personalisation.py` |
| Buyer text and photo thumbnails | `PersonalisationText` | `frontend/src/components/orders/PersonalisationText.tsx` |
| Multi-page and multi-size printing | Location labels: print-only portal, `@page` set from the chosen size | `frontend/src/routes/location-labels.tsx` |

**Not there:** any multi-select on the Orders list, any print view for orders, any shipping-label
printing (labels are bought and printed in Etsy's and eBay's own tools — see §6).

**Do not copy `BarcodeLabel`'s print CSS for these.** It fixes the page at 50 × 25 mm and positions
one label over the page, so it cannot print a batch or follow Settings › Labels. Use the location
labels route as the pattern.

### 2.1 Related work

- **Phone and tablet access** shipped in 0.32.0 (`PhoneShell.tsx`, `docs/help/phone-and-tablet.md`).
  Picking is a new section on the phone home screen.
- **Work flow** — branch `claude/gifted-galileo-0gjzwv`, not merged. Keep picking independent of it.

---

## 3. User flow

1. **Computer:** on Orders, tick orders (or **Pick ready orders**) and create the pick list.
   **Phone:** tap **Pick ready orders** on the home screen.
2. Orders that can't go are left out with the reason: box check outstanding, cancellation pending
   review, unmapped items, not fully allocated. Orders already on an open pick list are skipped by
   "Pick ready orders", and warned about if ticked by hand.
3. See it on screen, print it on A4, or work through it on the phone.
4. Walk in location order. Each tick means "I've moved this to Awaiting Orders".
5. **Finish** closes the list.

"Ready to ship" follows `orderFulfilment()`; also apply the box gate (§5.2).

---

## 4. Pick list

### 4.1 Location order

- Siblings can be reordered (rooms, shelves in a room, boxes on a shelf). The walk follows the tree.
- Needs a position on `locations`. Existing ones are seeded from today's A–Z order; new ones go at
  the end of their siblings.
- The same order applies everywhere locations are listed, including count sheets, so screens agree.
- Awaiting Orders is not part of the walk.

### 4.2 What each line is, and what a tick does

The quantity needed is what is **allocated and not yet shipped** on each line; for packaging, the
kitting allocation's `reserved_qty`. Totals are summed across the run, then:

1. **Already in Awaiting Orders** (including personalised units) is taken off first and listed in a
   short note with no tick box.
2. The rest comes from the **primary** place, then other places fullest first.
3. Anything with no placement goes under **No location recorded**, at the end.

Ticking a line moves that quantity from its place to Awaiting Orders (for unplaced stock, places it
there). Unticking moves it back. This is a placement move, so stock totals don't change, and
shipping already deducts from Awaiting Orders first.

Consequences for the build:

- **The run stores its lines** (item, source, quantity, orders, ticked) when created. Recalculating
  after a move would change the list under the picker's feet.
- **An emptied shelf stays the item's usual place.** `move_item` deletes a placement that reaches
  zero; a pick move must keep the zero row and its primary flag.
- Orders cancelled mid-run leave stock in Awaiting Orders; the existing surplus list should pick it
  up. Test this for products and packaging.
- Calculated in the backend, one endpoint for screen, print and phone.
- **Materials on the Default kitting BOM are left off** (added 2026-12-28): labels and other
  every-parcel items are kept at the packing bench. Shipping still deducts them.
- **An order can be on one open list at a time.**
- **Orders on other lists have first claim** on what is in Awaiting Orders, and shelf units another
  open list is heading for aren't offered twice.
- A list finished with lines unticked or not found leaves those orders pickable again.

Placement moves are recorded in `placement_events` as usual (`plan-locations.md` §3).

### 4.3 Substitutions

The pick list works from the **current** lines' items. A line left at 0 by a substitution is skipped.

### 4.4 Layout

Each row: tick box, item, SKU, Products/Packaging label, order numbers with quantities, total.
Personalised units show the buyer's text in the "already there" note.

### 4.5 Left out

- **Replacement parcels** — stock is deducted when recorded, so there is nothing to pick.
- **Bundles** — none sold.

### 4.6 Phone view

Large rows in walk order, tap to tick. The run is saved, so it survives a lock or reload and both
devices show the same ticks. Plain HTTP on the home network, so no camera scanning, and the computer
must be on. Printing stays on the computer.

---

## 5. Pack list

### 5.1 Pack list (one page per order)

For the person packing, not for the buyer: it does not go in the parcel.

- Big order number; platform; ship-by date; shipping profile (e.g. the Royal Mail service).
- Each line: item, SKU, quantity, personalisation text if any.
- **Quantity above 1 is highlighted on that line** — large, bold, inverted "×3" — and must still
  read on a black-and-white laser printer, so no colour-only cues.
- **Box:** the confirmed box name(s) and quantity, in a boxed panel at the top.
- Pick location per line is optional (off by default) — the pick list already did that job.
- Buyer photos show as thumbnails from the marketplace link and are never stored. A printout needs
  them loaded before the print dialog opens, so it needs an internet connection.
- Never prints buyer note or any buyer detail in the first build (§7).

### 5.2 Boxes and the "must be resolved" rule

The box check already holds back an order whose items point at two or more different boxes until a
person confirms which were used. The pack list keeps that gate: such an order is **not selectable**,
with the reason shown and a link to its Box check panel.

### 5.3 Screens (built 2027-01-01)

Packing lives inside **Orders**. There is no separate Pack page.

- **Orders list:** tick orders, then the selection bar offers pick list, pack pages, compact sheet
  and **Mark packed**. The Fulfilment column shows Awaiting packing or Packed, with the box.
- **Computer, one order:** a **Pack** tab in the order's side panel: box to use, lines to tick,
  **Mark packed**. The panel's previous and next arrows step through orders.
- **Phone:** one order at a time, laid out like the phone pick list, with **‹ Home**.
- **Compact sheet:** every order on as few pages as possible, for the bench only: order number,
  ship-by, box, lines with quantity and personalisation, and a Packed tick box. An order is never
  split across pages.

### 5.4 Packed status

An open order reads **Awaiting packing → Packed → Shipped**. Orders still short of stock keep their
current labels (Not allocated, Part allocated, Needs mapping) until every unit is allocated.

- **Optional.** An order shipped on the sales platform, or shipped here without packing, moves on
  exactly as it does today.
- **Order of the Awaiting shipment tab:** Packed, then Awaiting packing, then everything else, each
  soonest due first. The tab keeps its name. Sorting is done by the server, as the list is paged.
- **How it's stored:** a packed time on the order. The underlying status stays `allocated`, so
  stock, imports and marketplace sync are untouched.
- Marking packed can be undone. It clears if the order stops being fully allocated or its lines
  change. A pending cancellation still shows first, so a packed parcel isn't posted by mistake.
- An order with an unconfirmed box can't be marked packed.

## 6. Box stickers — dropped

Dropped 2027-01-01 at the user's request. Order numbers go on the pack list only.

---

## 7. Buyer name (not in the first build)

**Status: deferred. Gate: read Etsy's *current* API terms first.** My search found only an
archived version, which bars storing member personal data without the member's affirmative
authorisation. That is not a confirmed reading of today's terms.

**Your idea — fetch, print, discard — is the right shape.** It matches how the sync preview already
treats receipts (shown, never saved). The design, if the terms allow it:

- A request made at print time, name held in memory for that one response, never written to the
  database, logs, query cache or a saved print file.
- Printed only; nothing re-prints it later (reprint = fetch again).
- Needs the store connected and online at print time.

**Where "all storefronts" runs into a wall:**

- **eBay.** The Account Deletion exemption is claimed on "never retrieves or stores member
  personal data". Fetching a name transiently still *retrieves* it, so the claim itself is likely
  broken, not just the storage half. The fallback is building the deletion-notification endpoint
  that `plan-marketplace-integrations.md` §2 avoided — a strategy decision, not a task. Default:
  **eBay excluded.**
- **Square.** Terms not checked at all.
- **Etsy.** Needs the terms read, and may need a scope the app doesn't request today.

It also touches the "no operated services, per-user developer apps" decision in
`plan-onboarding.md` §8, since each user's own app is the one making the request.

The first build leaves a blank slot in the pack-list header so adding a name later changes data,
not layout.

---

## 8. Build order

1. **Manual location order.** Built 2026-12-28 (arrows; no drag yet).
2. **Pick runs and the pick-list endpoint**, including tick/untick moves. Built 2026-12-28. Backend tests first; this
   is where the risk is.
3. **Pick list on screen and A4 print**, with selection on Orders. Built 2026-12-28.
4. **Phone picking**, with "Pick ready orders". Built 2026-12-28.
5. Next: pack list, on paper and phone. Later: buyer name (only after the §7 gate).

---

## 9. Onboarding & docs impact

- **Seed / defaults:** location positions seeded from A–Z. Paper size should be a setting (A4 is
  UK-ish; Letter elsewhere).
- **Setup order / checklist:** none. Without locations the list still works, everything under "No
  location recorded", with a `HelpLink` to set them up.
- **Empty states:** nothing ready to pick; no open pick list on the phone.
- **Help:** new `docs/help/picking-and-packing.md` (slug in `HELP_SECTIONS`, link from the help
  README); update `locations.md` (reordering), `concepts.md`, `phone-and-tablet.md`.
- **Existing docs made wrong:** `plan-locations.md` §10 "not built"; anything saying locations are
  listed A–Z. The sample workspace needs a few ready-to-ship orders across several locations.
- **Market-specific:** nothing UK-specific. Dates and numbers follow the computer's locale.

---

## 10. Open questions

1. **"Pick from" on the order page:** change it to match the pick list?
2. **Etsy terms:** blocks §7 only.
