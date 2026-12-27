# Location top-ups

Started as a research spike on 27 December 2026; phases 1 to 4 are built. Keep bulk stock in an overflow location and pull it into the
workspace as it runs down. This reopens "capacity limits", which `plan-locations.md` left out.

## The rule

Set per item **and** location:

| Setting | Blank coasters | Filament |
|---|---|---|
| Holds at most | 20 | 2 rolls (2,000 g) |
| Top up when down to | 5 | 1 roll (1,000 g) |
| Top up from | Overflow | Garage |

- A material gets a **Can be split** yes/no setting.
  - Yes (coaster blanks): move any quantity, up to the maximum. A box of 36 can feed a box of 20.
  - No (filament spools): move only whole packs that fit.
- Never move more than the source holds.
- Locations can chain (workspace ← parts box ← overstock). Each step is the same rule.
- Links are manual: the user confirms each move.
- Same item only. Turning materials into products stays with builds.

## Telling the user

- One daily notification for manual links: "5 items need topping up".
- A list of suggested moves, visible at any time: item, from, to, amount.
- Each row can be confirmed (amount editable) or skipped.
- Skipping has a **Remind me again** checkbox, **ticked by default**. A suggestion is only ever
  muted on purpose.

## Build phases

| Phase | What you get | Status |
|---|---|---|
| 1. Pack size | "Typical reorder qty" renamed to "Pack size". | **Built** |
| 2. Limits and list | Limits per item and location (hard block), **Can be split**, and the Top-ups list with an editable amount. All moves are confirmed by hand. | **Built** |
| 3. Arriving stock | Split builds, receipts and returns across Awaiting Orders, then the usual place, then overflow. | **Built** |
| 4. Daily digest | One notification, with skip and **Remind me again**. | **Built** |
| 5. Automatic links | Links that move stock themselves. | **Not planned** (27 December 2026): moves stay manual, so the counts match the boxes |

A true **reorder quantity** (how much to buy) may be wanted later, as a separate field.

## Agreed since

- Finished products get top-ups too, and can always be split.
- One location may feed several others.
- A muted row returns when the suggested move grows or the source runs low.

## Stock arriving (agreed, phase 3)

Builds, receipts, returns, cancellations and manual increases offer a split, which can be edited:

1. Units that open orders are short of go to **Awaiting Orders**.
2. Then the usual location, up to its limit.
3. Then that location's top-up source.
4. Anything left stays Unassigned.

**Awaiting Orders** is built in, has no limit, is never a top-up source or destination, and is
taken from first when the order ships. A cancelled order's units need putting away again.

Items kept in one place follow their stock automatically today (`plan-locations.md` §5.1), so a
limit has to change that: the overflow goes to the source, or stays Unassigned.

## Decided 27 December 2026

- A limit blocks. If the location can hold more, change the limit. A stock count is never blocked.
- Deliveries are split the same way as builds.
