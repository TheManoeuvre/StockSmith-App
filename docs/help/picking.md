# Picking and packing orders

A pick list is everything to collect for a set of orders, in the order you walk past it: the
products and the packaging, with the place each is kept. Ticking a line records that you've moved
it to **Awaiting Orders**, the place for stock put aside for orders.

Packaging on your **Default kitting BOM** (in Settings) is left off: it goes in every parcel, so
keep it where you pack.

## Before you start

Picking works without [locations](locations.md), but everything then shows under **No location
recorded**. Set up locations and put your stock in them to get a walk, and use **Reorder** to
[set your walk order](locations.md#set-your-walk-order).

## Make a list

On the computer, open **Orders**, **Awaiting Shipment**:

- **Pick ready orders** takes every order that can go and isn't on a list yet.
- Or tick the orders you want and choose **Create pick list**.

On a phone or tablet, tap **Pick ready orders** on the home screen.
See [connecting a device](phone-and-tablet.md#connect-a-device).

An order can be on only one unfinished list at a time. If you made a list by mistake, finish it.

An order can't be picked until it is fully allocated and every item is mapped to a product. One
that uses more than one parcel box needs its box check confirmed first, one marked packed is left out, and one with a
cancellation waiting for review is left out, as is one your store already shows as shipped. The
Orders page says why beside an order that looks ready but can't be chosen.

## Work through it

Each line shows the item, how many, and which orders they're for. Tick it once it's in Awaiting
Orders. Untick it to put the stock back where it came from. Your stock totals don't change either
way: only where StockSmith thinks the stock is.

Where an item is kept in several places you're sent to its primary place first, then to whichever
other holds the most. Anything already in Awaiting Orders is noted at the top, with any
personalised text, and isn't part of the walk.

The computer and your phone show the same list, so ticks on one appear on the other.

### Not all there?

Choose **Not all there?** and enter how many you found. Those are moved, and the list adds the rest
at the next place that has it, or marks it **Not found**. StockSmith doesn't change what it thinks
the first place holds. Do a [stock take](locations.md#counting-a-location) to correct that.

## Picking from paper

Choose **A4** or **Letter** and press **Print**. When you're back, press **Mark all picked**, then
untick anything you didn't find. Ticks on paper don't reach StockSmith by themselves.

## Finish

**Finish** closes the list. If lines are still unticked or not found, their orders can be put on a
new list. Ship each order as usual: shipping takes the stock from Awaiting Orders first.

If an order is cancelled after you've picked it, **Top-ups** on the Locations page lists what is no
longer needed in Awaiting Orders.

## Pack the parcels

Once an order is fully allocated it reads **Awaiting packing**. Marking it **Packed** is optional:
you can ship without it, and an order your store reports as shipped moves on as usual.

On the computer, in **Orders**:

- Press **Pack** on an order to see its box and items, tick them off as they go in, then
  **Mark packed**. The arrows at the top step to the next order.
- Or tick several orders and choose **Mark packed**.

Packed orders are listed first on **Awaiting shipment**, then those awaiting packing, then the
rest. **Undo packed** reverses it, and it clears by itself if the order's items change.

On a phone or tablet, open **Packing** on the home screen: one order at a time, soonest due first.

### Print a pack list

Tick the orders, then:

- **Print pack pages**: a page per order, with the order number, box, items and any
  personalisation.
- **Print compact sheet**: all the orders together, with tick boxes, to keep on your bench.

Neither shows the buyer's name or address, and ticks on paper don't reach StockSmith. The paper
size is the one you last chose on a pick list.

The box shown comes from the order's packaging: materials in a
[category](material-categories.md) that is checked for box duplicates.

