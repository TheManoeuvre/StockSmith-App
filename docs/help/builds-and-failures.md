# Recording builds and failures

Record what you make on the product's **Stock** tab, under **Record a build**. If the product has
variants, pick the one you made first.

## A successful build

Enter **Qty built** and press **Record**. StockSmith:

- takes the recipe's materials out of stock (quantity per product × number built);
- adds the finished products to stock.

If you use [locations](locations.md#stock-that-follows-itself) and the product isn't kept in exactly
one place, StockSmith asks where the finished units went.

## Building for an order, from the order

If an order is short of stock (for example, the marketplace shows it shipped but there was
nothing to allocate when it synced), you don't need to leave it. Open the order and click
**Build and allocate** on the row that's short.

A box opens with **Qty to build** filled in: what the row is short by, less any units already free
on the shelf. Change it if you made a different number, add **Qty failed** if some didn't come
out, and confirm. StockSmith records the build exactly as above and reserves the new units for
**that row only**, so an older order can't take them first.

It doesn't ship the order. Once every row is allocated, click **Ship** yourself (you may be asked
to confirm the parcel box first).

The button doesn't appear for bundles, products with no recipe, or orders the marketplace has
reported cancelled. Failed units use the usual defaults for which materials are consumed; for
per-material control, record the build on the product's **Stock** tab instead.

## Personalised products

Set **Personalisation** on the product's details:

| Setting | What it means |
|---|---|
| **None** | Built for stock, as usual. |
| **Optional** | Built for stock, and can also be personalised for an order. |
| **Required** | Every unit is built for an order. Never held in stock or counted in stock takes. |

An order row is **personalised** when the buyer sent personalisation text. On an Optional product
you can tick or untick **Personalised** on the row yourself (some marketplaces don't send the
text). A Required product's rows always need their own unit.

A row that needs its own unit is never filled from blank stock automatically.

Photos a buyer uploaded show as a row of thumbnails numbered **#1**, **#2** and so on, on the order
row and in the **Build for** list. Click a picture to copy its link; on the order, click its number to
open it full size. They load from the marketplace's link, so they need an internet
connection. A file that isn't a picture shows as a box marked **file**. The copy button next to the text copies
only the buyer's words, not the photo links.

- **Build for it.** Under **Record a build**, choose the order in **Build for**. The new units go
  to that order only. Required products must pick one. **Build and allocate** on the order row
  does the same.
- **Personalise from stock** (Optional products only). On the order row, this takes a finished
  blank from stock and reserves it for the order, for something you add afterwards such as a name.

### Changing your mind

**Unassign** on a row with personalised units asks what to do with them:

- **Move to another order** waiting for the same product and variation.
- **Return to blank stock**, if it was never actually personalised (Optional products only).
- **Write off.**

A personalised unit never goes back on sale by itself. Cancelling or returning the order writes it
off, with a note in the stock history. To use a unit for a different order, move it **before** you
cancel.

## Failed units

If some didn't come out right, enter **Qty failed** as well. That's the number of *products* that
failed. Failed products never go into stock, but they can still use up materials.

When Qty failed is above 0, a panel appears asking **which materials were consumed** for the
failed units. For each material in the recipe you can set:

- **Consumed** (the checkbox) — whether this material was actually used up. Materials in
  categories marked "consumed by failed builds" are ticked by default (see
  [Material categories](material-categories.md#consumed-by-failed-builds)). Untick anything the
  failed run never reached.
- **Units scrapped** — how many products' worth of that material to scrap. It starts at Qty
  failed, which is the right answer when every failed product was a complete write-off. Lower it
  when only part of the run was lost.

Next to each material StockSmith shows the sum it will apply, so you can check it before you
press Record: **units scrapped × quantity per product = amount scrapped**.

### Worked examples

**A coaster set uses 2 blanks per set, and 2 sets fail completely.** Set Qty failed to 2 and leave
Units scrapped at 2. The panel reads `2 × 2 blanks per unit = 4 blanks scrapped`, and 4 blanks
come out of stock.

**One coaster of a 2-coaster set is ruined.** Set Qty failed to 1, then set the blanks'
Units scrapped to 0.5. That scraps `0.5 × 2 = 1` blank, not 2.

**A 3D print fails half way.** Set Qty failed to 1 and Units scrapped to 0.5 on the filament
(a rough estimate is fine). Half the filament for one print is taken out of stock.

Units scrapped can be a fraction, and it can differ per material: for instance, the filament may
be fully used but the metal insert never reached.

## When a material runs short

If a build would use more of a material than you have, StockSmith says so and offers any
fallback materials you've set up for it. Failed units count towards the amount needed.

## Stock history

A failed run shows in the product's stock history as a **Failed build**. It doesn't change the
product's stock count, because nothing usable was made. The materials it used up appear in each
material's own history as "(failed units)".

## Fixing a mistake

If you recorded the wrong numbers, correct material stock with an adjustment on the material's
**Stock** tab, or product stock with **Adjust built stock** on the product's.
