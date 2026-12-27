# Location top-ups (idea, not built)

Research spike, 27 December 2026. Keep bulk stock in an overflow location and pull it into the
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
- A link can be automatic (moves itself) or manual (the user confirms).
- Same item only. Turning materials into products stays with builds.

## Telling the user

- One daily notification for manual links: "5 items need topping up".
- A list of suggested moves, visible at any time: item, from, to, amount.
- Each row can be confirmed (amount editable) or skipped.
- Skipping has a **Remind me again** checkbox, **ticked by default**. A suggestion is only ever
  muted on purpose.

## Build phases

Each phase is usable on its own.

| Phase | What you get | Status |
|---|---|---|
| 1. Pack size | "Typical reorder qty" renamed to "Pack size". Older CSV files still import. | **Built** |
| 2. Limits and list | "Holds at most", "top up when down to" and "top up from" per item and location, the **Can be split** setting, and the list of suggested moves with confirm, adjust and skip. All links are manual. | Waiting on the questions below |
| 3. Daily digest | One notification counting the moves due, and **Remind me again** on skip. | Not started |
| 4. Automatic links and chains | Links that move stock themselves, and multi-step chains. | Not started |

Phases 2 to 4 each need their own help page updates (`docs/help/locations.md`) and a look at sample
data and the onboarding checklist (`plan-onboarding.md`).

A true **reorder quantity** (how much to buy) may be wanted later, as a separate field.

## Agreed since

- Finished products get top-ups too, and can always be split.
- One location may feed several others.
- A muted row returns when the suggested move grows or the source runs low.

## Stock arriving at a full location (proposed, not yet agreed)

Builds, receipts, returns, cancellations and manual increases offer a split, which can be edited:

1. Units that open orders are short of go to **Awaiting dispatch**.
2. Then the usual location, up to its limit.
3. Then that location's top-up source.
4. Anything left stays Unassigned.

**Awaiting dispatch** is built in, has no limit, is never a top-up source or destination, and is
taken from first when the order ships. A cancelled order's units need putting away again.

Items kept in one place follow their stock automatically today (`plan-locations.md` §5.1), so a
limit has to change that: the overflow goes to the source, or stays Unassigned.

## Still open

- Can a limit be exceeded by hand? Proposed: warn, but allow. A count is never blocked.
- A setup where a whole pack can never fit (holds 1 roll, tops up at half) needs a warning.
