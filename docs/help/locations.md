# Locations

Locations say **where** your stock is kept. StockSmith already knows how much of everything you
have; locations add where to find it. They're optional, and you can set them up at any time.

## What locations are

A location is a place: a room, a shelf, a box. Locations nest, as deeply as you like, so
`Workshop › Oils rack › Bin 1` is a bin on a rack in a workshop. One level is fine too: just
`Box A1`.

You build the tree yourself on the **Locations** page, under **Stock** in the sidebar. There are no
fixed levels to fill in and nothing to configure first.

Each location has a scan code, like `LOC-000042`. It never changes, even if you rename or move the
location, so a printed label stays valid.

## Add locations

- **Add location** makes one. Choose what it sits inside, or leave it at the top level.
- **Add child** (on a selected location) makes one inside it.
- **Generate range** makes a whole run at once. See below.

## Set your walk order

Locations are listed A to Z to begin with (Box2 before Box10). To match the order you walk past
them, click **Reorder** under the list on the Locations page and use the arrows, then **Done**.

A location moves among the ones beside it, and takes its contents with it: shelves within a room,
boxes on a shelf. The same order is used everywhere locations are listed, including stock takes by
location. Locations you add or move afterwards go to the end of their group. **Reset everything to
A–Z** undoes your ordering. **Export CSV** lists rows in your order, but importing a file doesn't
set it.

## Generate a range

To make Box01 to Box05 without typing five names, use **Generate range** and write a pattern with
the changing part in braces:

| Pattern | Makes |
|---|---|
| `Box{01-05}` | Box01, Box02 … Box05 (the leading zero is kept) |
| `Bin-{A-F}` | Bin-A, Bin-B … Bin-F |
| `Shelf {1-3}` | Shelf 1, Shelf 2, Shelf 3 |
| `{A-D}{1-6}` | A1, A2 … D6: a grid of 24 |
| `Col{AA-AD}` | Col AA, Col AB, Col AC, Col AD |

Letters carry on past Z (…Y, Z, AA, AB…), and the number of zeros in the first number sets the
padding. Use at most two ranges in one pattern, and at most 500 locations at a time.

You see every name before anything is saved. Names that already exist in that place are shown
struck through and skipped, never overwritten. If you change your mind straight after, **Undo**
archives the new ones.

## Placing and moving stock

**Placing** says how much of an item is in a location. Do it from the item itself (its **Stored in**
section, on a material's Stock tab or a product's **Locations** tab) or from a location with **Place
an item here**.

You can split an item across several locations: 5 spools on the shelf and 20 in the loft. Stock
you haven't placed anywhere is shown as **Unassigned**. That's normal, not a fault, and it's where
every existing item starts.

One location per item is its **primary** one, the place you take from first. The first place you
put an item becomes its primary; change it with **Make primary**.

A product that has variants is placed per variant, because the variants hold the stock. A default
location saves you doing that one variant at a time.

### Default location for a product

On the **Locations** tab of a product with variants, choose a **Default location**. Then:

- Variants that have no place yet are put there. A variant with no stock goes there when stock next
  arrives.
- Variants you've already placed somewhere else stay where they are.
- Changing the default moves the variants that were only at the old one. **Clear** removes the
  default and moves nothing.

The tab lists only the variants that differ, under **Kept somewhere else**, and any that want doing
something about, under **Needs attention**. The rest are behind **Show … kept at the default**.

- **Set a different location for a variant** records all of that variant's stock as being there.
- **Edit** on a variant splits it across places, moves some of it, or changes its primary one.
- **Use default** records all of a variant's stock as being back in the default location. **Move all
  to default** does the same for every variant that isn't there.

The product's **Stock** tab shows one line summing this up, with **Manage locations**.

You can't archive or delete a location while it's a product's default. **Empty into…** moves the
default along with the stock.

### Moving

- **Move an item** (from a location's contents or an item's Stored in section) moves some or all of
  one item's stock between two locations. The item's total never changes.
- **Move location** puts a location inside a different one: Box01 from Shelf 1 to Shelf 2. Everything
  in it comes along.
- **Move several locations** at once: Ctrl-click (Cmd-click on a Mac) locations in the tree to
  select them, then choose **Move selected…** and pick the new parent. Click any location without
  Ctrl to go back to a single selection.
- **Empty into…** takes everything out of one location and merges it into another. The first
  location stays, empty.

Each move is recorded in the location's **History**.

## Stock that follows itself

If an item is placed in **exactly one** location, StockSmith keeps that quantity right for you:
builds and sales take stock off it, and deliveries, returns and corrections add to it.

Items placed in **several** places work like this:

- **Stock going down** (a build, a sale, scrap, a correction) is taken from the **primary** place
  first, then from whichever other place holds the most, never taking a place below zero. On a
  manual adjustment you can choose **Taking from** to say which place instead.
- **Stock coming in** isn't added anywhere, because StockSmith can't know which place a delivery
  went to. It shows as **Unassigned** until you put it away.
- When the **primary place runs out** but another still has some, the item's **Stored in** section
  says so, for example "Jar store is empty, but Loft still has 20." **Move stock to Jar store…**
  opens the move window filled in, so you can change how much goes back.

After you receive a purchase (one delivery, or **Receive all** on the Purchases list) or record a
build, StockSmith asks where items went if they're kept in several places, or have no place yet. It
suggests the amount that just arrived, with the primary place filled in where there is one. A
phone or tablet asks too, straight after you [confirm a delivery](phone-and-tablet.md#put-it-away). **Not
now** leaves it Unassigned. For an item with no place you can tick **Don't ask about this again**;
its **Stored in** section then offers **Ask again**, and placing it switches asking back on.

Items placed nowhere aren't changed automatically. The exception is a variant of a product with a
[default location](#default-location-for-a-product): stock arriving for it is placed there.

## Limits and top-ups

A **limit** says how much of one item a location can hold, for example 20 blank coasters in the desk
box. The same box can have a different limit for something else. Set one with **Set a limit** in an
item's **Stored in** section.

StockSmith won't let you place or move more than the limit into that location. If the real box holds
more, change the limit. When stock arrives automatically, only what fits is added and the rest shows
as **Unassigned**. A [stock take](#counting-a-location) records whatever you count, even over the limit.

To be told when to refill a location, also choose **Top up from** and a level. For example, hold 20,
top up from the overflow shelf when down to 5. The location you top up becomes the one stock is used
from first.

**Top-ups**, at the top of the Locations page, lists what is due at any time. Change the amount if you
moved something different, then press **Moved**. Nothing moves until you do.

**Skip** leaves a suggestion for now. **Remind me again** is ticked each time: leave it and you're
reminded the next day. Untick it to mute that suggestion until the amount to move grows or the source
starts running low. A skipped suggestion stays on the list either way, and putting stock in that
location clears the skip.

Once a day, if anything is due, you get one notification saying how many items need topping up. It
goes out with your first digest of the day. Change or turn it off under **Settings › Notifications**.

A material has a **Can be split** setting. Leave it ticked if you can move part of a pack, such as
coasters from a box of 36. Untick it for things like filament spools: suggestions are then whole
packs only, using the material's **Pack size**.

## Putting away new stock

After a build, a delivery, a return or adding stock by hand, StockSmith fills in where it should go
and waits for you to confirm:

1. **Awaiting Orders** gets the units that waiting orders claimed or are short of.
2. Then the item's usual place, up to its [limit](#limits-and-top-ups).
3. Then whatever that place is topped up from.
4. Anything left stays **Unassigned**.

Change any amount or place before pressing **Put away**, or press **Not now**. You aren't asked when
the stock has already gone to the right place.

**Awaiting Orders** is created the first time it's needed. It has no limit and is used first. You can
move it inside another location with **Move location**, but you can't rename, archive or delete it. For materials, a delivery only goes there if the stock you already had
couldn't cover the waiting orders. If an order is cancelled, **Top-ups** lists what is no longer
needed there.

Ticking a line on a [pick list](picking.md) also moves stock there.

## When the numbers drift

If more is placed than is in stock (say you used some from a split item), the item is marked
**Drift** in amber. This is routine and doesn't block anything. Use **Reduce … by …** to take the
extra off, or move stock to the right place.

Anything with a drift also shows on the Locations page under **Attention**.

## Import and export

**Export CSV** on the Locations page saves your whole layout as a spreadsheet, one row per
location, and **Import CSV** reads one back. It is the quickest way to set up a big layout, or to
move one between computers.

| Column | Meaning |
|---|---|
| `path` | Where it is, written as `Workshop > Oils rack > Bin 1`. Required. |
| `code` | The scan code. For reference only: it is never read on import, because codes can't change. |
| `notes` | Optional note. A blank cell leaves an existing note alone. |
| `archived` | `yes` to archive, `no` to bring one back, blank to leave it. |

Importing makes any parent that's missing along the way, so a file can list just the deepest rows.
A location that already exists is matched by its path (capitals don't matter), never duplicated.
A row with a problem is skipped and listed with its row number, and the rest still import.

The file holds the layout only, not what's stored in it.

## Printing labels

Each location can have a label with its name, where it sits, and a barcode of its scan code.
Stick them on shelves and boxes, and a scanner (one that types, like most USB and Bluetooth ones)
can jump straight to a location: scan into **Scan or type a LOC- code** at the top of the Locations
page.

1. On the Locations page, select a location and choose **Print label**. Or, straight after
   generating a range, choose **Print labels for these**.
2. On the print screen, tick the locations you want. **Include everything beneath each tick** adds
   the locations inside them too.
3. Pick a size and check the preview, then **Print**. Each label prints on its own page.
   For sticky label sheets, tick **Several to a page on A4** instead: labels are laid out edge to
   edge, as many as fit, and the page margin is 10 mm. Print at 100% scale, not "fit to page", or
   the labels won't line up with the sheet. This needs a label under about 95 mm wide.

Two sizes are built in, and each has its own layout:

- **51 × 25 mm** (the default): the location's own name leads, with where it sits as a small line
  above. Long names are cut short with an ellipsis, and a long path drops its outermost parts
  first, so the nearest one always stays.
- **6 × 4 in**: the full path is the headline, so it works as a shelf or bay sign from across the
  room, with a large barcode.

Choose **Custom** for any other size, in millimetres. It uses whichever layout is closer. The size
you pick is remembered on this computer, and you can also set it under **Settings › Labels**.

Set your printer's paper size to match the label before printing. If labels come out cut off or
on the wrong size of page, that is almost always the printer's paper size setting.

## Counting a location

Counting what is on a shelf is a [stock take](concepts.md#stock-takes) limited to that place. Open
the location and press **Count**, or start a stock take and use **Only what is kept in** to pick
one. Everything inside the location you choose is included.

The sheet has a line for each item in each place, grouped by place in shelf order, with the amount
you expect there. Enter what you actually find, as on any stock take. Leave a line blank to leave it
alone. If something turns up that the sheet doesn't list, use **Add an item found here**.

When you approve:

- Each place is set to the amount you counted.
- Where counting more than expected doesn't add to your stock, the sheet says **total stock
  unchanged** under the difference, and the **Value** column shows only what your stock gains or loses.
- The item's **total** changes only by what the count proves. If you count fewer than expected,
  the shortfall comes off your stock. If you count more, StockSmith first assumes it is stock
  you hadn't placed anywhere yet (the **Unassigned** amount) and only adds to your stock for
  anything beyond that. So placing stock for the first time, by counting it, never doubles it.
- An item kept in several places isn't dated as counted from one shelf, because the others
  haven't been looked at. An item kept in one place, with nothing unassigned, is.
- If the amount changed while you were counting (someone moved stock), or finished goods are
  allocated to open orders and you counted fewer, that line is held back for you to settle, the
  same as any stock take line.

## Archiving and deleting

A location that has never held anything can be **deleted**. Once it has, it can only be
**archived**, which keeps old history meaningful. Neither is possible while it's a product's
[default location](#default-location-for-a-product). A location must be empty, with its own
locations archived or moved, before you can archive it. Show archived locations with **Show
archived** under the tree; you can unarchive one at any time.

## See also

- [How StockSmith thinks](concepts.md)
- [Stock takes](concepts.md#stock-takes)
