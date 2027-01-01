# Changelog

All notable changes to StockSmith are recorded here.

The release workflow reads the section matching the tag being built and uses it as the
GitHub Release body, which in turn becomes the `notes` field in `latest.json` — that's
what the in-app update prompt shows. So whatever is written here is what users read when
deciding whether to install an update: write it for them, not for the commit log.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Packing.** A fully allocated order now reads **Awaiting packing**, and you can mark it
  **Packed** from the order, from a selection on the Orders page, or from **Packing** on your phone.
  It's optional. Print a page per order, or one compact sheet for the bench.
- **Your own file types on a product's Assets tab.** Add patterns, recipes, 3MF files or anything
  else, from the tab itself or under **Settings › Lists › File types**, and choose which products
  have which.

### Changed

- Orders awaiting shipment are now listed packed first, then awaiting packing, then the rest,
  each soonest due first. "Ready to ship" is now "Awaiting packing".
- A product's Assets tab now starts with **Images** and **Assembly guides**. The fixed STEP, 3MF
  and G-code sections are gone: any files you had there are kept, under file types of the same
  names, on the products that had them.

### Fixed

- **StockSmith now connects when added to an iPhone or iPad home screen as a web app.** In your
  browser, tap **Copy connection link**, then paste it into the home screen app.

## [0.33.0] - 2026-12-29

### Added

- **A weekly low stock digest.** One list of materials that are low with nothing on order,
  on Fridays at 09:00. It is on by default: change the day, time or turn it off under
  **Settings › Notifications**.
- **StockSmith has its own icon:** stock on shelves, on the desktop app, the browser tab and your
  phone's home screen. Already added it to your home screen? Remove it and add it again to see
  the new icon.
- **Receive deliveries on your phone or tablet.** See open purchases, check off what arrived, say
  whether anything missing is still coming, and confirm. Then say where it went.
- **Check what to reorder from your phone or tablet.** Materials grouped into order now, order soon
  and already on order, with a link to the supplier.
- **Pick lists.** On Orders, choose **Pick ready orders** or tick some and **Create pick list**:
  products and packaging (not what's on your
  Default kitting BOM) in the order you walk past them, on screen, on A4 or Letter, or on your
  phone. Ticking a line moves that stock to Awaiting Orders.
- **Set the order you walk your locations in.** Click **Reorder** on the Locations page. Lists,
  pickers, labels and stock takes by location follow it. Untouched locations stay A to Z.

### Fixed

- **Fewer repeated "running low" alerts.** A material now raises one at most once in 7 days,
  and one at or below its reorder level no longer flips in and out of "low" when it has little
  sales history. "Critically low" alerts are not held back.
- You can now move Awaiting Orders inside another location. It still can't be renamed, archived or
  deleted, including by CSV import.

## [0.32.0] - 2026-12-28

### Added

- **Use StockSmith on a phone or tablet on your home network.** Turn on Settings → Connection →
  Allow access from my network, restart, and scan the code with your device. Off by default.
  Phones and tablets show a home screen with the jobs designed for touch.
- **Suggested stock takes.** Start a small count of what's due straight from your phone or tablet.
- **Tablet counting.** Categories down the side, and in landscape a number pad and item details.
- **Count stock from your phone.** An open stock take becomes a simple scrolling list on a
  phone, and each count saves as you type it.
- **Restore from a file.** Pick a backup zip from anywhere on your computer.
- **A daily top-up reminder** in your notification digest, and **Skip** on each suggested top-up,
  with **Remind me again** ticked by default.
- **Location limits and top-ups.** Say how much of an item a location holds and where to refill it
  from, and the new **Top-ups** list on the Locations page shows what to move. Set it with **Set a
  limit** in an item's Stored in section. Untick **Can be split** on materials that only move as whole
  packs.
- **Personalised products.** Set a product's Personalisation to None, Optional or Required. Record a
  build lets you choose which order you're building for, showing the order number, platform and
  buyer's text. Uploaded photos show as thumbnails on the order and in that list (click one to copy its link), and the copy button takes only the
  buyer's words. Optional products can also be personalised from blank stock, and finished units can
  be moved between orders.

### Changed

- **Putting new stock away** now comes filled in: waiting orders first (in a new **Awaiting Orders**
  location), then the usual place up to its limit, then overflow. You confirm it.
- **"Typical reorder qty" on a material is now called "Pack size".** It works as before and your
  values are kept. In the materials CSV the column is now `pack_size`; files exported earlier still
  import.
- **"Made to order" is now "Personalisation: Required".** Existing made-to-order products are
  switched over automatically. You now build them for a specific order.
- A personalised order is no longer filled from blank stock automatically, and a personalised item
  from a cancelled or returned order is written off instead of going back on sale.

### Fixed

- Etsy personalisation text is now picked up in the format Etsy's current documentation describes.
- **Listings no longer offer what's already promised to waiting orders.** An order that still had to
  be made didn't reduce the quantity sent to Etsy and eBay, so materials for 10 with 8 orders waiting
  could still be listed as 10. The materials and packaging those orders need are now taken off first,
  including for other products that share them. "Max buildable" still shows what your materials could
  make. Listings catch up as their products change or through the hourly background check; old orders you
  have already sent but never marked shipped will lower quantities, so tidy those up.
- You can no longer enter a negative quantity on a purchase line.

## [0.31.0] - 2026-12-20

### Changed

- **Your currency setting now applies everywhere.** Settings → Default currency used to change
  only the currency a new manual order started in, while every cost, price, profit and total
  showed `£` regardless. Costs, prices, margins, stock values, Insights and postage alerts now
  show your chosen currency's symbol. Nothing is converted: switching currency relabels your
  existing figures, so set it once at the start. Orders keep the currency they were entered in.
- Insights numbers (thousands separators) now follow your computer's regional settings.

### Fixed

- Two error messages when recording a build showed `â€”` instead of a dash.

### Added

- **Build and allocate from an order.** When an order is short of stock, each short row now has a
  **Build and allocate** button. It records the build and reserves the new units for that row, in one
  step, so an order the marketplace shows as shipped no longer means a trip to the product page and
  back. The quantity is pre-filled with what's short; the order is not shipped for you.
- **Substitute an order line for a different product.** Substituting used to offer only other
  variations of the same product. A new **Or swap for a different product…** step lets you move some
  or all of a line onto another product, such as a customer who ordered slate coasters and asks for
  ceramic. The line keeps its agreed price, cost follows the new product, and Undo works as before.
- **Choose whether made-to-order products raise order alerts.** Made-to-order products hold no stock,
  so every order for one used to trigger an "Order awaiting product" alert. Those alerts now skip them
  by default; tick **Also alert for made-to-order products** under Settings → Notifications → Alert
  types to get them.
- **Add a value to an existing variant attribute without retyping the others.** On a product's
  Variants tab, an attribute that already has variants (say Colour and Size) now shows the values
  it has and an **Add values** box. Type `Pink` and Generate variants creates Pink in every
  existing size; before, you had to re-enter every size or the request failed.
- **Tracking numbers on purchases.** Add one or more tracking numbers (and optionally the carrier)
  to a purchase order. When you record a delivery, choose which tracking number it arrived under:
  that number shows as **Delivered** with the date, and the delivery history shows which parcel it
  was. Undoing the delivery puts the number back to **Awaiting**.
- **Carrier suggested from the tracking number.** Typing a tracking number on a purchase fills in the
  carrier: the one you chose last time for that supplier and kind of number, or else an estimate
  from the number's format (Royal Mail, DHL, Evri, DPD, FedEx, UPS). Change it and your choice is
  remembered for next time.

## [0.30.0] - 2026-11-26

### Added

- **Locations: record where your stock is kept.** A new **Locations** page (under Stock) lets you
  build a tree of places as deep as you like — `Workshop › Oils rack › Bin 1`, or just `Box A1` —
  and say how much of each material and product is in each one. **Generate range** makes a run at
  once (`Box{01-05}`, `{A-D}{1-6}`) with a preview before anything is saved, and stock can be moved
  by item, by location, or by emptying one location into another. Materials and products get a
  **Stored in** section, and Materials gets a Location column and an Unplaced tab once you have
  locations. An item kept in exactly one place stays right on its own as you build, sell and
  receive. Setting up locations is an optional step on the Dashboard checklist, the sample data
  includes a layout, and there's a new help page.
- **Print location labels.** Each location gets a barcoded label with its name and where it sits,
  at 51 × 25 mm (the default), 6 × 4 in, or a size you choose. Print one, or tick several (or a
  whole branch) and print them a page each, straight after generating a range if you like. The
  size is under **Settings › Labels**. A scanner can type a location's code into the new box on
  the Locations page to jump straight to it.
- **Count one place in a stock take.** Press **Count** on a location, or pick **Only what is kept
  in** when you start a stock take, to count a shelf or box and everything inside it. The sheet has a
  line for each item in each place, in shelf order. Approving sets each place to your count, and your
  stock changes only by what the count proves: extra stock you find is taken from what you hadn't
  placed yet before it adds anything, so counting stock for the first time never doubles it. Items
  that turn up unexpectedly can be added to the sheet, and a line is held back for you to settle if
  the numbers moved while you were counting.
- **Stock kept in several places now follows builds and sales.** A decrease comes from the primary
  place first, then the fullest other, and manual adjustments can say **Taking from** which place.
  When the primary place runs out and another still has stock, the item offers to move it across.
  After you receive a purchase or record a build, StockSmith asks where items kept in several
  places (or none yet, unless you tell it not to) went. Order lines show where to pick each item
  from.
- **Print location labels several to a page on A4** for sticky label sheets, from the print screen.
- **Import and export locations as a spreadsheet.** **Export CSV** on the Locations page saves your
  whole layout, one row per location with its path (`Workshop > Oils rack > Bin 1`), and
  **Import CSV** reads one back, creating any missing parents along the way. A row with a problem
  is skipped and listed; the rest still import.

## [0.29.0] - 2026-11-24

### Changed

- **Recording a failed build can now scrap only part of it.** Each consumed material gets a
  **Units scrapped** box (fractions allowed) with the total shown beside it — so one failed
  coaster of a pair, or a print that died half way, no longer scraps the full count. New help
  page: Recording builds and failures.
- **The window opens larger and can't be shrunk past 820 × 600.** Below that size an open product
  or order panel covered the side menu, and the bottom of the menu (Settings) could be cut off.
- **Orders shipped on your store but still open in StockSmith are now flagged.** They get a red
  "Shipped on Etsy" (or eBay, Square) badge, and a new **Store mismatch** filter on the Orders
  page lists them. Their stock is still reserved until you finish shipping them here.
- **Export CSV asks where to save.** Every CSV export now opens a Save As box with the usual file
  name filled in, instead of dropping the file into Downloads. Cancel it and nothing is saved.
- **Sort Orders awaiting products by any column** on the Dashboard.

### Added

- **Supplier logos.** Enter a supplier's website and StockSmith fetches its icon; or upload your own
  under Settings › Lists › Suppliers. Logos show on the Purchases list and on each purchase.
- **A Dashboard card for orders shipped on your store but not recorded here**, so they can be
  reconciled. They no longer count as orders still to build.

### Fixed

- **Orders already shipped on your store no longer inflate the "to build" count** on the Dashboard.
- **The Shipped figure on an order line stays level** when a "never sent" note sits beneath it.
- **Confirming the boxes on an order your store already shipped now ships it.** Before, an order
  held for a box check stayed "Ready to ship" after you confirmed, with its stock still reserved.
  The box panel now tells you confirming will ship it, and the button reads "Confirm boxes and
  ship".

## [0.28.0] - 2026-11-19

### Changed

- **StockSmith is now open source under the MIT licence.** Free to use, change and share.
- **New store connections import orders from the day you connect.** Older orders have no costs
  recorded and would arrive as work already done. If you have orders still to send, move the store's
  "Import orders from" date back before your first sync. Reconnecting the same shop keeps your date.
- **Square's connect dialog starts on Production**, for your real shop, rather than Sandbox.
- **Units of measure are now a list you can edit.** Settings › Lists › Units holds g, ml and each to
  start with; add your own (metres, say) and choose how many decimal places each one shows. Quantities
  across Materials, the Dashboard, stock takes and deliveries follow each unit's rule.
- **New purchases fill in the expected delivery date** from the supplier's lead time once you pick an
  order date. Type a date to override it; clear the field to go back to the suggestion.
- **Quantity arrows on a new purchase step by the material's typical reorder quantity**, so one click
  adds a whole reorder. Typing still accepts any amount.

### Fixed

- **Due-date ranges read correctly outside the UK.** A span of orders on the Dashboard showed as
  "15–Aug 18" on computers set to US English; dates now follow your computer's own format.
- **Switching lists in Settings no longer leaves a row open** from the previous list, and asks before
  discarding unsaved changes.
- **The "background service version doesn't match" message** no longer has stray gaps in its text.

### Added

- **New installs ask what you make.** The first time StockSmith opens, it asks which kind of business
  you run — 3D printing & resin, candles & soap, jewellery & beading, sewing & textiles, paper goods &
  print, or something else — and sets up material categories, units and example material types to
  match. Everything it creates can be renamed or removed in Settings › Lists. Existing installs are
  not asked and keep their categories exactly as they are.
- **Look around with sample data.** From the first-launch screen or Help, StockSmith can restart into
  a made-up candle shop with three months of products, stock, orders and sales, kept entirely apart
  from your own data. A banner shows you're in it, and leaving deletes it.
- **Import a whole catalogue from spreadsheets.** Products › Import / export now takes variants and
  recipes (BOMs) as well as products: one row per variant, and one row per material in a recipe,
  including a variant's own quantities and material swaps. Importing a recipe replaces it as a whole,
  and a recipe with a mistake in it is left unchanged, with every bad row listed.
- **New installs start with Royal Mail postage options.** Three Royal Mail 2nd Class shipping profiles
  (large letter, small parcel, medium parcel) at Post Office prices, ready to edit to what you pay.
  Existing installs are unchanged.
- **Help, built in.** A new Help page at the bottom of the sidebar explains how StockSmith works and
  how to set it up: getting started, the ideas behind each page, what each material category setting
  does, connecting Square, Etsy and eBay, backups and moving to a new computer, and troubleshooting.
  It works offline, and the "Reconnecting" screen now links straight to the troubleshooting page.
- **A setup checklist on the Dashboard for new installs.** Seven steps in the order that works best —
  materials, an opening count, packaging, products, a store, an off-computer backup — each ticking
  itself off as you do it, with a link to where it's done and how. Hide it whenever you like and bring
  it back from Help. Existing installs don't see it unless they ask for it.
- **Empty pages say what to do next.** Materials, Products, Purchases, Orders and Stock takes now explain
  what they're for and how to get started when there's nothing in them yet, instead of a blank table.
- **A ? beside every page title** opens the help for that page.
- **Correct an order line that went out short.** If a shipped order line had fewer units sent than
  recorded, "Fewer sent" puts the missing units back into stock and notes the shortfall, while the order
  stays shipped.
- **Each material category setting is explained.** Hover the ⓘ beside any switch in Settings › Lists ›
  Material categories, or follow the link to the full explanation.

## [0.27.0] - 2026-11-16

### Fixed

- **Etsy personalization reads cleanly on orders.** Buyer-entered text no longer shows HTML codes
  (`Pippa&#39;s` now appears as `Pippa's`), uploaded-file answers show as short "file 1" links instead of
  long URLs, and the copy button copies the cleaned-up text.

### Changed

- Routine dependency updates.

## [0.26.0] - 2026-11-03

### Added

- **A new Insights page.** See how the business is performing: what sells, where the money goes after
  costs, and which products are worth making more of. Overview, Products, Costs and Data quality tabs
  cover sales and profit trends by channel, per-product and per-variant margins, a cost waterfall
  (fees, postage, packaging, materials, resends and failed builds), and orders whose financials
  haven't synced yet, which are reported separately rather than counted as zero.
- **Materials list shows time to stockout.** Each material shows how long its on-hand stock will last,
  and how long it will last once open orders are made.
- **Updates can be installed even if StockSmith can't start its background service.** The
  Reconnecting screen now has a Check for updates / Install and restart button, and the tray menu has a
  Check for updates entry.

### Changed

- **The product Stores tab is tidier.** The sync card shows a one-line summary, and only listings whose
  quantity differs from expected are spelled out, with Push corrections alongside.
- **The Attribute values panel is collapsed by default.**
- **Quantities for "each" materials show as whole numbers.** Variant quantity rules, order kitting, the box check and BOM editors no longer show `1.0000` for items counted individually, and round typed values to whole numbers.
- **The Variants tab on a product is denser and easier to scan.** Each collapsed variant is now a single line with
  its sellable count, stock and cost lined up in columns, and the list shows 12 variants before "Show all". Opening
  a variant groups its name and SKU into one card, and the BOM override tables highlight the lines you've changed.

### Fixed

- **Fixes variants showing every BOM line as a quantity override** when the base and variant quantities were the
  same number written differently (e.g. 45 and 45.0000).

## [0.25.1] - 2026-10-27

- **Fixes StockSmith getting stuck on "Reconnecting" after updating to 0.25.0.** The app window opened but
  never started its background service, so nothing loaded. If you're stuck on 0.25.0, install this update
  from the installer on the Releases page; your data is untouched.

## [0.25.0] - 2026-10-27

### Added

- **A new About page in Settings.** It shows the installed version, a link to the project on GitHub,
  the licence, and the open-source packages StockSmith is built on with their licences.
- **Updates are now checked while the app is open, not just at launch.** StockSmith looks for a new
  release shortly after it starts, every six hours after that, and when you return to the window. When
  one is found, Settings and its About entry show a dot, and the About page shows what's new and an
  Install and restart button. If you're several releases behind you see the newest release's notes, with
  a link to the full history on GitHub.
- **Ignore an update.** Choosing Ignore this version hides the notice, and it stays hidden across
  restarts. A newer release brings the notice back. An ignored version can still be installed from About.
- **Pick exactly which items to count.** Starting a stock take now has a Select items button next
  to Start counting. It lists everything the current filters match, with the date each item was
  last counted and whether it is due, so you can tick just the ones you want.
- **Stock take reminder.** Settings › Notifications can now send a daily or weekly reminder saying
  how many items in each category are due for counting. Nothing is sent when nothing is due.
- **Orders with more than one parcel box are held until you confirm which was used.** A multi-item
  order whose products need different box sizes used to keep every box and use them all up. In
  Settings > Lists > Material categories, tick **Kitting: check when an order has more than one** on
  your boxes category (keep labels and tape in a category of their own). It needs **Show in Kitting
  BOM list** and **Kitting: one per order** on first; those switches now unlock one another in that order,
  and turning one off turns off the ones after it. An order whose items then
  point at two or more different boxes from that category can't be shipped, by the Ship button or by a
  marketplace sync, until you pick the box(es) used in the new **Parcel box** section of the order.
  You can approve more than one. If the order's items change afterwards, it asks again. Orders waiting
  on a check show a **Box check** badge and a filter in the orders list.
- **Correct the boxes on an order that already shipped.** The same section fixes an order that went out
  with the wrong boxes recorded: boxes you remove go back into stock (or are written off if you untick
  that), and the order's packaging cost and net profit update. A preview shows the stock and profit
  effect before you save, and **Mark reviewed, no change** clears an order you've checked and found right.
- **Several Etsy listings can share one SKU.** For A/B tests or free-shipping variants, sync now finds
  every listing holding a SKU and keeps them on one shared stock pool: a stock change is pushed to all
  of them, and each listing's push status is tracked on its own, so one blocked listing no longer holds
  up the rest. The Etsy sync panel shows the extra listings as "also listed" rows. You can label a
  listing, or make an additional one the primary.
- **Etsy renewal and eBay handling time on listing profiles.** A profile can now say whether Etsy
  listings auto-renew, and store an eBay handling time. The eBay handling time is saved but not used yet.
- **Links straight to a Settings section.** The store page can open directly at Listing profiles,
  Profile suggestions or Listing limits.
- **Order lines show Etsy's listing id**, for telling apart orders from listings that share a SKU.

### Changed

- **The Add product form is restyled.** Store chips use each store's own colour, there is a Category
  field (a new category is created when you save), and Save sits in a footer next to a new Cancel button.
- **The made-to-order flag and Inactive badge sit under the product name** in the products list instead
  of wrapping beside it.
- **A new kitting line on an order defaults to a kitting material** rather than the first unused
  material, which was often filament.
- **eBay stock-push failures are readable.** Settings > eBay > Stock pushes shows eBay's reason in plain
  English, with each listing listed once and dropping off when a later push succeeds.
- **Etsy API limits come from Etsy.** StockSmith uses the daily quota Etsy reports, including calls made
  by anything else sharing the API key, instead of a fixed budget.
- **The Margin moved card is gone from the dashboard.**
- **The update prompt at launch has been removed.** Updates are now offered from Settings > About, so
  "Later" no longer asks again on every start.
- **"Only what's due for counting" is now on by default** when you start a stock take. Untick it
  to count everything.

## [0.24.0] - 2026-10-24

### Added

- **Orders with unmapped SKUs now show under "Orders awaiting products".** The dashboard lists them
  with a Map order action, so they no longer sit unnoticed until someone spots them in Orders.
- **Copy buttons in the order panel.** One next to the order number, and one on personalisation that
  copies only the value, not its label.
- **Non-filament materials can now drive variant substitutions**, not just filament.
- **See what a stock-take variance is worth.** The count sheet has a new Value column that prices each
  line's difference at today's unit cost (materials at their average cost, products and variants at
  their running average build cost, or their bill-of-materials cost if none), updating as you type. Items with no bill of materials show a hyphen
  rather than a zero.
- **Settle flagged lines without leaving the stock take.** On a closed take, lines held back for review
  now have Use count / Keep system / Recount buttons right in the sheet. The Unresolved variances page
  still shows them across every take.

### Changed

- **The sidebar collapses to icons when the window is narrow.** Below 1024px wide it shrinks to an icon rail so the page gets more room. Hovering an icon shows the page name and what it is for, and items with a count (orders awaiting shipment, low stock and so on) show a coloured dot instead of the number.
- **Builds that use a fallback material are now costed at what was actually used.** Recording a build
  with a fallback swapped in (e.g. a different box or filament) blends that build's real material
  cost into the product's, or variant's, running average cost. Orders placed against that stock take
  their cost of goods from the average, so margins reflect the pricier or cheaper fallback instead of
  the primary material's price. Products that have never used a fallback cost exactly as before.

### Fixed

- **An empty material no longer hides from the dashboard.** A material at zero stock that an active
  product's build or packaging list uses now always shows as critical in low stock, even with little
  sales history and no reorder threshold set. This matters most for primary materials with a fallback,
  which keep the product sellable and so used to run out unnoticed. Materials with stock already on
  order are unchanged.

## [0.23.0] - 2026-10-21

### Added

- **Etsy listing profiles can be assigned in bulk.** Products whose listings already match an existing
  Etsy listing profile are now offered for assignment to it (opt-in, unticked by default). Suggested
  new profiles skip combinations an existing profile already covers, get readable names built from
  the category name, and show the category path and plain-language making details.
- **Create a listing profile without leaving the product.** The Stores tab's profile picker now has a
  "create profile" option that reuses the Settings form inline and selects the new profile on save.
- **Placeholder icons for pictureless items.** Products show a parcel icon and materials a layers icon
  instead of a blank tile.
- Collapsed shipping profile rows now show per-channel prices.

### Changed

- Dashboard "Orders awaiting products" now shows one row per product variation (orders listed together, short-by summed) instead of one row per order line, and its "Placed" column is now "Due" — the same date as the Orders page's Due column, shown as a range (e.g. 15–18 Oct) when the orders differ.

### Fixed

- **Platform quantity ceiling now needs Save.** The ceiling and buildable-stock toggle used to save on
  blur or click, bypassing the slide-over's Save button and unsaved-changes warning.
- Buttons and the sync badge no longer wrap their text onto two lines.
- Navigation badges refresh when a background sync finishes, on any page.
- Low-stock notifications are marked read once the material recovers.
- **Batched phone notifications no longer get cut off.** When a lot of items ran low at once,
  iOS clipped the Pushover message mid-list. A batch now names each item while it all fits on
  the lock screen, and otherwise shows counts instead, such as "8 × Filament low", "2 × Hardware
  low", "1 × Packaging low". The full list is still in the in-app notification log. Batch
  titles now say what they are about ("Stock Alert: 7 items", "Order Alert: 2 items") instead of
  repeating the app name, which the phone already shows as the icon. Low-stock lines also drop
  the repeated "is running low", so more items can be named before it switches to counts.

## [0.22.0] - 2026-10-11

### Added
- **Switch a store off for a product.** A product can now be turned off for Etsy or eBay.
  Off drops that store's panels on the product page, its variant-limit warnings, its
  compatibility-scan entries and its bulk SKU checks, which also saves marketplace API calls;
  a product with a live listing stays on. Each store has a "turn on for new products by
  default" setting and a one-off all-on/all-off prompt on its settings page (reconnecting the
  same shop never asks again). Also new: `sold_on_etsy`/`sold_on_ebay` CSV columns, a "Sold
  on" filter on the products list, store chips on the new-product form, and a "Don't sell
  this on eBay" action in the variant-limit popup. The "shipping profile missing" alert now
  only counts products that are on for that store.
- **eBay refunds are recorded.** A refunded eBay order used to count the returned money as
  profit and never showed a Refunded figure. Refunds are now read from eBay and shown on the
  order, and a warning appears if a refund exceeds what the buyer paid.
- **Second Etsy parcels are picked up.** When Etsy lists more than one shipment on an order,
  each extra one now appears as a replacement parcel awaiting review, instead of never
  coming back for assignment. Completing a label-less placeholder parcel retires it and
  carries its tracking over.
- **Personalised order lines are flagged.** A small star badge on an orders-list line shows
  that the buyer supplied personalisation; hover it to read the text.

### Changed
- **Orders list no longer shows a margin for orders that haven't shipped.** Before shipping,
  postage cost is only the shipping profile's estimate (or missing), so the margin read as
  more certain than it was and was often overstated. Those rows now say "Before shipping"
  under the net profit figure; the margin appears once the order ships.
- **Hand-edited variant BOM lines survive bulk amend.** Lines you set in a variant's own BOM
  editor are now left alone by default; the preview lists what was skipped, and a checkbox
  ("Also overwrite lines set by hand") includes them. Edits made before this release aren't
  protected, because their origin wasn't recorded.
- **Same-coloured materials are easier to tell apart.** The variant colour picker shows the
  full material name where two materials of a type share a colour (previously ticking the
  second silently replaced the first), and the Materials page flags such pairs with a
  "Merge into first" shortcut.
- **Update dialog is shorter.** It lists one line per feature and has a "View on GitHub"
  button, so a long release no longer pushes the Yes/No buttons out of reach.

### Fixed
- **Reconnecting a store keeps auto-sync on.** Disconnecting and reconnecting the same shop
  used to switch auto-sync off silently. Connecting a different shop, or switching Square
  location, still starts with it off.
- **Late daily summary and backups.** The scheduler misread its last-run time as local time,
  so the daily summary and scheduled backups could go out hours late.

## [0.21.0] - 2026-09-29

### Added
- **Connect a Square store and sync its orders.** Square joins Etsy and eBay as a
  supported platform. Since Square has no OAuth app review flow worth going through for a
  single-seller install, connecting is a pasted personal access token plus a location
  picker (Square orders are scoped to a location) — reachable from the Stores hub or the
  store's own page, with a card to change location later without re-pasting the token.
  Orders sync on the same schedule as Etsy/eBay, with their own API usage budget and
  health/usage alerts. Square items are treated as StockSmith catalogue products, so
  there's no listing push, shipping-profile linking, or OAuth section on its store page.
  Orders also gain a Collect/Delivery tag next to the platform badge, driven by a new
  shared due-date rule (collect-by for a collect order, ship-by otherwise) used on both
  the orders list and detail view.
- **Margin per variant, and a price range for multi-variant products.** A variable-pricing
  group now shows its own margin summary, collapsing to a low-high range when variants in
  the group differ on price or cost. The price-history table's latest row also falls back
  to today's live variant sale price/margin range instead of a permanent "-" once a
  product is priced by variant.
- **Alert when a marketplace-reported cancellation is awaiting review.** A marketplace
  cancelling an order doesn't release its reserved stock until a person confirms a
  scrap/return-to-stock disposition — until now that pending state was only visible on the
  order's own detail page. A new notification (in-app and Pushover) fires the moment a
  sync first flags the order, and the order list now surfaces "Cancellation pending
  review" in the Fulfilment column with a Review action straight into the order detail.

### Changed
- **Daily and weekly order summaries.** Revenue and net profit figures are now prefixed
  with the shop's default currency symbol instead of a bare number, and a new summary
  auto-marks the previous one read so a superseded period doesn't linger in the unread
  badge. The in-app notification list now only keeps the last 2 days of history, except
  unread notifications, which never age out.

### Fixed
- **Packaged backend 500 on image-from-URL import.** Importing a product image from a URL,
  or anything else that generates a folder name from a title, crashed with a 500 in the
  installed app (never in dev). Fixed by bundling the transliteration module and data file
  it depends on into the packaged backend.
- **`cogs_pending` false positive on a line a substitution left at 0 quantity.** A
  whole-line variant substitution moves all quantity off the original order line onto a
  new one and leaves the original in place by design — that line was never going to be
  allocated or costed, so its missing cost snapshot no longer counts as a gap.

## [0.20.0] - 2026-09-22

### Added
- **Rename and merge variant attribute values.** The Variants tab has a new "Attribute
  values" panel listing each attribute's values. Rename one ("4 Stud Standard" → "4 Stud
  Std") and every variant carrying it is respelled, disabled ones included; no SKU
  changes, and the value keeps its SKU code so later generates stay in step. Merge one
  into another ("4 Stud Standard" → "4 Stud") and each variant is folded into the one
  that differs only by that value: stock is moved with a pair of stock adjustments so
  both histories reconcile, open order lines follow (as substitutions, so each can be
  undone), and the merged-away variant is disabled with its SKU remembered so a
  marketplace order still quoting it lands on the survivor. Where the two variants'
  BOM or kitting overrides differ, both are shown and you pick which survives. A
  variant that is live on Etsy or eBay asks first, then has its variation set to 0.
  Attribute *names* can now be renamed after variants exist, too.
- **Merge two variants directly.** "Merge into…" on any variant row does the same for
  a pair that isn't an attribute-value duplicate — one created twice by hand, say.
- **Merge two materials.** "Merge into…" on a material's Details tab folds a duplicate
  (a CSV import spelling "Brick 2x4 Red" and "2x4 Brick Red") into one: every BOM,
  kitting list, purchase, adjustment, substitute rule and stock-take line is repointed,
  and where a product already had a line for both the quantities are added together.
  Stock and average cost come out of replaying both purchase histories, so the cost is
  a true weighted average rather than a guess. Renaming a material to a name that's
  taken now offers the merge instead of failing. Materials on an open stock take, or
  counted in different units, can't be merged until that's resolved.
- **A build can draw a short line from a fallback material.** Recording a build used to
  fail with "Insufficient material stock" even when a substitute was sitting on the shelf
  — the pooled capacity figures counted that substitute as sellable, but nothing in the
  build path could actually use it. The Record-a-build form now works out what each line
  will draw against what's on hand and offers that material's active fallbacks for any
  line that comes up short. Picking one doesn't go through on Record alone: a confirmation
  spells out "28 g of PLA Ivory in place of PETG White" first, and the adjustment, the
  cost and the build history all name the material that actually left the shelf.

### Changed
- **Bulk BOM amend leaves blank fields alone.** Amending the BOM across a set of variants
  — "change the material for every White variant" — used to read a blank quantity or
  material as "back to the base BOM", so it flattened each size's own quantity override on
  the way past. A blank side now keeps whatever that variant already had. Going back to
  base is still available, as an explicit "Reset to base" choice rather than a side
  effect, and the modal no longer prefills from the first matching variant.
- **The fallback chip on the BOM override editor is gone.** It recorded that a substitute
  had been used without moving any stock, which was the only thing you could do about a
  short line until the build form learned to draw from a fallback properly. The
  dashboard's pack-time kitting shortfalls still suggest substitutes.
- **The product Stock tab no longer repeats itself.** Its Free stock / Reserved /
  Buildable rows said the same thing as the cards already shown above the tabs.

### Fixed
- **A retired material showed up as a second colour of the same name.** The colour picker
  on a product's Variants tab listed every material of that type, deactivated ones
  included — so a PETG product offered "White" twice, once for the spool still in use and
  once for one long since retired, with no way to tell them apart. Retired materials are
  no longer offered; one already chosen by an existing rule still is, so nothing set up
  earlier changes.
- **"One listing isn't receiving stock updates" on a product whose Stores tab showed
  everything synced.** A product linked to its listing *before* it was given variants
  kept that old product-level link. It was never shown again, but the hourly check kept
  pushing the parent SKU to a listing that only carries the variant SKUs, failing every
  time and lighting the sidebar warning. Links for units a product no longer sells as
  (the bare product once it has variants, a variant once it's deactivated) are now
  ignored by every stock push, cleared by the next Test Sync, and never counted as
  failing. Also applies to eBay.
- **Etsy sync checks only saw active listings.** A listing that had sold out, been
  deactivated, expired, or was created by StockSmith as a draft came back as "Not found"
  on Test Etsy Sync — which quietly unlinked it, so stock pushes stopped reaching it once
  it was restocked or relisted. The check now looks at every listing state, and reports
  such listings as "listing not active" instead. Unlinked listings in Tools sees them too.
- **Etsy stock pushes to a listing with per-variation processing profiles.** The write
  now sends the listing's processing-profile-by-variation setting back exactly as read,
  instead of dropping it.
- **Creating an Etsy draft listing for a product with many variants failed outright.** The
  draft's placeholder quantity was the sum of every variant's stock, and Etsy caps a
  quantity at 999 per offering — so a 392-variant product holding 15 each was refused
  before anything existed on Etsy. Quantities are now clamped to that cap on draft
  creation and on every later stock push, so a single variant with more than 999 on the
  shelf can't trip the same error later on.

## [0.19.0] - 2026-09-20

### Added
- **Stock take sheets now mark the quick ones.** A line is highlighted when nothing has
  moved that item since the last time you counted it — no adjustment, no delivery, no
  build, no order — so it should already be at the figure on the sheet and only needs a
  glance to confirm. Items that have moved, and items never counted before, are left
  plain: those are the ones worth your time. Two movements that cancel out still count as
  movement, and existing open takes won't show the marks — start a new take to see them.
  The exported CSV carries the same information in a `no_movement_since` column, so a
  printed sheet shows it too.

### Changed
- **"Set exact amount" is now called "Stock count".** On both the material and product
  stock forms, and in their history, where a set now reads "Counted 53" rather than "Set
  to 53". Nothing about it has changed — entering an exact figure has always recorded a
  physical count, dated the item and stopped it showing as due — but the old wording made
  it sound like a database edit rather than the count it is. It is also what decides
  whether a stock take line shows as low risk, which is worth being able to see.

### Fixed
- **The eBay postage policy picker no longer sends you round in circles.** Linking a
  shipping profile to an eBay postage policy asked you to reconnect eBay to grant the
  permission, but reconnecting never granted it, because StockSmith wasn't asking eBay for
  it. It now does. **Existing eBay connections need reconnecting once** (Settings →
  Stores & sync) before the picker will list your policies; order sync and listing pushes
  are unaffected until you do.

## [0.18.1] - 2026-09-19

### Fixed
- **eBay order sync stopped dead on a bulk label purchase.** When several labels are
  bought in one go, eBay reports that single purchase against every order in the batch.
  The sync recorded it on the first order and then failed with a database error on the
  next one — and because a failed sync never moves on, it failed the same way on every
  run after that. The other orders in the batch are now skipped for that label (with a
  note in the log) and the sync carries on. If your eBay sync has shown "Last order sync
  failed: UNIQUE constraint failed" since 19 September, this is the fix.
- **Deleting a replacement parcel no longer un-spends its shipping label.** The label
  the sync had matched to the parcel stayed on the order but silently dropped out of net
  profit. Resend labels that aren't attached to a parcel now count under "Replacement
  postage" until you attach them to one.
- **Etsy shipping labels can no longer be charged to the wrong order.** A ledger entry
  that only named the label itself (not the receipt) was being claimed by every order
  shipped in the following month. Such an entry is now left alone; only entries that
  reference the receipt or one of its transactions are recorded.
- **Deleting an order that still has replacement parcels is refused** until the parcels
  are deleted first, so the stock those parcels took is put back rather than lost.

## [0.18.0] - 2026-09-18

### Added
- **Search box on the Orders page.** Type an order number (with or without the "#"), part
  of a note, a product or variant name, or a SKU — including the raw SKU on a marketplace
  line that hasn't been mapped yet — and the list narrows to matching orders. Dashes,
  underscores, dots and slashes are ignored on both sides, so "hexrd" finds "HEX-RD".
- **A warning before a variant change takes a product past a store's limits.** Adding a
  variation attribute, generating variants, adding one by hand or reactivating a disabled
  one used to go through silently even when the result was more attributes or more
  variations than Etsy or eBay accept; the compatibility panel reported it afterwards and
  the push refused the listing later. Each of those actions now says what it would produce
  and which store objects ("This will result in 3 variation attributes; eBay supports only
  2") and asks before continuing.

### Changed
- **Listing profiles no longer have a default — each product picks its own.** A profile
  decides the category, processing profile and policies a listing goes out with, and
  those are the parts hardest to correct once a listing exists, so they should be a
  choice made for that product rather than whichever profile happened to carry the
  "default" flag. The "Use this profile by default" checkbox is gone from Settings, the
  product's listing setup asks you to choose a profile, and once chosen it shows what that
  profile commits the listing to — category, processing, who made it, when, returns — by
  name. Products that were relying on the old default are pointed at it explicitly when
  the app updates, so nothing changes for them until you choose otherwise.
- **Etsy's variation limits now default to 3 attributes and 400 variations**, matching
  Etsy's third-variation support. A product with three attributes can be drafted to Etsy,
  and pushes to a three-variation listing send what Etsy requires to accept them. The 400
  figure is Etsy's cap once every property carries a SKU, which is how StockSmith lists;
  the limits editor explains this in a tooltip. An override you have set is kept.
- The stock breakdown table on a product's Stores tab (Reserved / Max from free stock /
  Quantity that would push) is gone: it repeated the On hand, Buildable and Sellable cards
  shown above the tabs.

### Fixed
- **eBay labels bought in bulk no longer charge one order for the whole batch.** Buying
  several labels in one go from Seller Hub makes eBay book a single transaction for the
  batch total, and it reports that transaction against one of the orders in it — so that
  order's postage came through as the whole batch (£21.90 for a £3.65 label, on one
  order). Such a label is now recorded as "Not itemised" on the Shipping tab: it still
  counts as the original shipment, so a later label is correctly treated as a resend, but
  net profit keeps the shipping profile's estimate for it since eBay doesn't say what the
  order's own share cost. An order already carrying a batch total is corrected the next
  time its labels are synced (`scripts/backfill_postage_charges.py --all` forces this).
- **Etsy listings that can't take a stock update are now flagged instead of retried
  forever.** If an Etsy listing has several variations but its quantity isn't attached to
  one of them, every variation has to share a single number — so there is no stock update
  StockSmith can send it, and Etsy rejects every attempt. Until now those listings were
  treated as ordinary failures: retried on every hourly check, eating into the day's Etsy
  API allowance, and sitting permanently in the "listings not updating" count with Etsy's
  own unexplained error message attached. StockSmith now recognises the setup before it
  sends anything, tells you which listing needs changing and what to change ("tick
  quantity for the variation that should carry stock"), and stops retrying — it looks
  again once a week, or immediately if you use Push corrections after fixing the listing.
  These listings are counted and shown separately from genuine push failures, in amber
  rather than red, because nothing is broken: they're waiting on a change only you can
  make on Etsy.
- **Saving a variable-pricing group with hundreds of variants no longer fails with
  "Something went wrong."** Each variant was saved with its own request, all at once, and a
  product with a few hundred variants exhausted the backend's database connections part way
  through, leaving the group half-updated. The group is now saved in one request. When a
  request does fail on the way to the backend, the error banner shows the actual reason
  rather than a generic message.
- **Unsaved edits in a product's Etsy or eBay listing setup are no longer lost silently.**
  The profile, title and description on the Stores tab weren't part of the product's
  unsaved-changes tracking, so the footer said "No changes", and closing the panel,
  hiding the setup or navigating away dropped whatever had been typed. They now save with
  the footer's Save button like the rest of the product, and closing or hiding over unsaved
  edits asks first.

## [0.17.0] - 2026-09-18

### Added
- **Replacement parcels.** When something goes wrong with an order that has already
  shipped — a faulty item, something missing from the box, a parcel lost in the post — the
  second parcel you send can now be recorded against the order: what went in it (products
  and packaging, both deducted from stock the moment you save), why it went out, what the
  postage cost, and its tracking number. Replacement parcels sit in their own amber block
  on the order's Fulfilment tab, separate from the original order lines, and their postage
  and cost of goods are deducted from the order's net profit. Deleting a parcel puts
  everything back into stock.
- **Marketplace shipping labels are picked up automatically.** Every label bought through
  eBay or Etsy against an order is now recorded from the marketplace's own financials. The
  first label's real cost replaces the shipping profile's estimate in net profit (the
  Shipping tab shows both). A second label means a replacement went out: StockSmith
  creates the parcel with the label's cost, raises an alert ("Replacement parcel detected —
  needs completing", on by default under Settings → Notifications), lists the order under
  Awaiting shipment again until you've said what was sent, and the alert opens the order
  straight onto its Fulfilment tab. Etsy's ledger doesn't document how labels post, so
  Etsy detection is best-effort for now; a diagnostic line in the backend log records any
  ledger entry it couldn't classify.
- A one-off `scripts/backfill_postage_charges.py` fetches labels for orders that shipped
  before this release (dry run by default).

- **Generating variants now asks what to do when two attributes land on the same
  material.** A two-tone product whose Primary Colour and Accent Colour both pick "Apple"
  used to be refused outright ("a variant can only have one BOM line per material") with
  nothing to adjust, because the overlap is inherent to the combination. Generation now
  stops and lists every affected combination, and you choose: leave them out, or keep them.
  Kept variants carry both lines and their buildable quantity is worked out from the
  material's combined usage per unit. A substitution that landed on the product's own
  base line used to slip through silently and overstate how many could be built; it is
  now handled the same way.

### Changed
- **Net profit on marketplace orders now uses the actual postage label cost** where one has
  been synced, rather than the shipping profile's estimate. Orders synced before this
  release keep using the estimate until the backfill script is run.
- **Settings → Stores & sync is now a hub with a page per store.** The hub shows one card
  per marketplace with the same facts in the same places — connection status, when it last
  synced, what needs attention, and Sync now / Configure / Disconnect — above the
  background-syncing and field-mapping settings. Configure opens a single-column page for
  that store, ordered by how often each part is needed: health and connection at the top,
  then Order sync (auto-sync, interval and start date, saved together with one button, with
  the run log full-width underneath), Stock pushes (every failing listing named with its
  actual error, plus the API budget), Listing profiles, Tools, and finally the developer-app
  credentials, collapsed. The old two-column layout never lined up between Etsy and eBay,
  and the sync log always scrolled sideways.
- **The sidebar Orders badge is now the number of orders awaiting shipment** — the same
  figure as the Orders page's "Awaiting Shipment" tab. It used to count only lines short on
  stock or packaging, so it could read 1 while the tab read 2 whenever an order was waiting
  for another reason, such as an eBay line needing its SKU mapped. It also updates straight
  away after cancelling an order, running a store sync, or adding a manual order.
- **The Orders page refreshes itself when a background sync finishes.** Orders imported by
  the scheduled marketplace sync used to sit unseen until you left the page and came back.
- In a product's Variants tab, the colour checkboxes and material pickers for a BOM rule are
  now listed A→Z by the name shown, rather than by the material's internal name.

### Fixed
- **"Write SKUs & link" on an existing Etsy listing failed with "sku must be consistent
  across all products".** Any listing that had never carried SKUs was affected: Etsy was
  told the SKU did not vary by any option while being sent a different SKU per colour.
  StockSmith now tells Etsy which option the SKUs vary by, worked out from the SKUs
  themselves.
- **The Stores & sync page could show everything green while the sidebar said "Sync
  problem".** The sidebar counted every listing whose stock push was failing, but the page
  only looked at the last ten push-log entries — so a listing that had been failing for a
  while disappeared from the page and the two disagreed. Both now read the same figures,
  and the sidebar's "Sync problem" link opens the store page that has the problem.

## [0.16.2] - 2026-09-16

### Fixed
- **A product's Variants tab failed to load, and adding variants ended in "Internal
  Server Error".** Any product with a bill of materials was affected: the variants list
  (and the response after creating variants in bulk) stopped with a server error, so the
  tab stayed empty and new variants appeared not to save — they had in fact been created,
  and show up once this fix is installed. A change in 0.16.0 to how buildable quantities
  are calculated updated the single-variant screen but not the list, which was still
  reading the figures in their old shape. No data was affected.

## [0.16.1] - 2026-09-16

### Fixed
- **0.16.0 would not start after installing.** The app showed "The backend did not become
  ready in time" on every launch and never got past "Loading dashboard…". Two changes in
  0.16.0 each added a database migration from the same starting point, and the migration
  runner refused to pick between them, so it stopped before the app could open. This
  release joins the two back together; no data was touched by the failed starts, and
  installing 0.16.1 over 0.16.0 completes the upgrade normally.

## [0.16.0] - 2026-09-16

### Added
- **Shipping profiles can be linked to your Etsy shipping profiles and eBay postage
  policies, and take their buyer price from there.** Settings → Shipping & packaging →
  Shipping profiles gains an "Etsy shipping profile" and an "eBay postage policy" picker per
  profile (Etsy connections made before this release need reconnecting once to grant the
  extra permission). The price you charge for postage is now split per channel the same
  way the cost already was — "Price charged (Etsy)" / "(eBay)", with the default used
  wherever a channel figure is blank — because the same service genuinely sells at
  different postage prices on different marketplaces, and margin counts that price as
  income. Linking changes no number by itself: "Pull price from Etsy/eBay" writes what the
  marketplace actually charges the buyer into that channel's price, an amber "Etsy now
  £x.xx" marker shows when the stored figure has drifted, and neither the default price nor
  any seller cost is ever touched. Profiles whose postage the marketplace calculates at
  checkout are labelled as such and have nothing to import.
- **Linked prices refresh themselves.** After a successful background sync, StockSmith
  re-reads the marketplace's shipping profiles (at most once a day per marketplace — the
  interval is adjustable, and "Refresh from Etsy/eBay" runs it on demand) and rewrites
  any linked price that changed. Every change is written to a per-profile **Price history**
  (when, old → new, and whether the refresh, a manual pull or an edit made it), so a margin
  that moved has an explanation. Two new notification types cover it: "Postage price changed
  on a marketplace" lists every profile that moved (digest by default), and "Linked shipping
  profile missing on a marketplace" fires right away, once, when a linked profile has been
  deleted on Etsy or eBay — its last price is kept, but drafts sent with it would fail.
- **A product's shipping profile now decides how its draft listings ship.** When the
  product's shipping profile is linked to Etsy or eBay, that link is the shipping profile /
  postage policy the draft is created with; the listing profile's own shipping fields become
  a fallback ("used only when the product has none") for products whose profile isn't
  linked. The draft modal says which was used. The Pricing tab shows "→ Etsy: <profile>"
  under the chosen shipping profile, or an amber "not linked" note when the marketplace is
  connected and the profile isn't; the readiness check now says whether the problem is a
  missing shipping profile or one that isn't linked, and where to fix each.
- **"Suggest profiles from Etsy" proposes shipping profiles too.** Listing-profile
  suggestions no longer split into one per Etsy shipping profile — two products that differ
  only in postage are the same kind of listing. Instead, each Etsy shipping profile your
  listings use that no StockSmith profile is linked to yet is offered as its own suggestion:
  create one (named and priced from Etsy) or link an existing profile, and products with no
  shipping profile are pointed at it. Adopting an existing Etsy or eBay listing likewise
  sets the product's shipping profile from the listing's, if a linked one matches and the
  product had none — a profile you've already chosen is never replaced.
- **Linking an Etsy or eBay listing pre-fills the variation pairing.** When you link an
  existing marketplace listing to a product (Settings → Unlinked listings → Review), the
  variation picker now arrives already paired: StockSmith attributes are matched to the
  listing's by name ("Colour" / "Color") or, failing that, by the values they share, and
  each variant is pre-filled with the one variation whose values fit it. A section above
  the rows shows how each attribute was paired and lets you change it; every row can still
  be overridden by hand. Etsy pickers previously had to be filled in entirely by hand.
- **The dashboard values finished goods, and shows how long the shelf itself lasts.** The
  Inventory value tile now adds finished goods (at build cost) to materials, and shows the
  split. "Time to stockout" now shows cover from what is actually on hand — a material
  with 10 on the shelf and 200 on order reads *0.9 wk · 200 on order* instead of 19.7 wk —
  while the warning status still allows for the order arriving; hover the cell for the
  with-on-order figure.

### Changed
- **A material's fallback substitutes now count towards build and packaging capacity.**
  If a material or box is short but lists an active fallback (Materials → Details →
  Fallbacks) with stock on the shelf, the product's sellable, expected-sellable and
  build-to-order figures are no longer capped by the empty shelf — the fallback's free
  stock is pooled in. The buildable figure is shown both ways so nothing is hidden: "10
  buildable (20 incl. fallbacks)" on the product header, Stock tab, variant rows and the
  products list. A line whose own shelf is empty still shows its ranked fallback
  suggestions in the build BOM *and* kitting BOM override tables, even when a fallback is
  already carrying the number — someone still has to choose which one to reach for. This
  is only a number: nothing is reserved against the fallback. Fallbacks pool one level
  deep (a fallback's own fallbacks don't chain in).
- **The sidebar is grouped by workflow, with an icon on every row.** Dashboard, then
  *Sell* (Orders, Products) and *Stock* (Materials, Purchases, Stock Take). Badges are kept
  only where they mean something to act on: the Dashboard badge (which double-counted the
  Orders and Materials figures) and the Products count are gone. A failing sync now reads
  "Sync problem" rather than relying on colour alone.
- **New, never-stocked items no longer appear as due for a stock take.** A material or
  product that has never held stock has nothing to count; its detail page says "Nothing to
  count yet" instead of an amber "Never counted". Anything that has ever held stock — even
  if it's at zero now — still comes due as before, and once counted, its cadence applies
  regardless of stock level.
- **The fallback-materials picker only offers materials from the same category.** A
  filament's fallback list no longer wades through hardware, blanks and packaging.
  Cross-category fallbacks you already set up still work.

### Fixed
- **Product margin now counts the postage you charge as income.** A product's profit and
  margin (Pricing tab, product header, and the Etsy vs eBay comparison) were computed on the
  sale price alone, while still deducting what postage costs you — so a £20 item posted for
  £3.60 read as £3.60 worse off than its orders did. Revenue is now sale price + postage
  charged, the same base an order's net profit uses, and the platform fee is taken as a
  share of that whole amount (which is what the marketplaces charge it on). In calculated
  fee mode the fee £ is unchanged; the displayed fee % is now a share of the full amount
  rather than of the item price, so it reads lower. Manual fee %s are likewise applied to
  sale price + postage from now on. Margin history recorded before this change keeps its old
  figures.
- **Undoing an order-line substitution no longer leaves a blank row behind.** The
  replacement line the substitution created was left on the order at quantity 0, showing
  as an empty grey row; substituting, undoing and substituting again grew the order by a
  row each time. The emptied line is now removed (the substitution stays in the order's
  history), and existing blank rows are cleaned up on update.

## [0.15.0] - 2026-09-14

### Added
- **Routine phone alerts now clear themselves off your lock screen.** Settings →
  Notifications → Mobile push has a new "Clear routine alerts after" period in hours
  (default 24, 0 to keep everything). A shortfall waiting on a restock or a build, a material
  warning or a growing backlog deletes itself from your phone once that period is up, so
  alerts for orders you dealt with this morning stop piling up. Blockers and failures — an
  order with no BOM, a failed sync or backup, a critically low material — never expire, since
  those don't stop being true just because time passed. Pushover offers no way to clear an
  alert at the moment it's resolved, so this timer is the closest thing available.
- **Batched notifications now go out on a schedule you choose** (Settings → Notifications →
  Digest schedule, defaulting to 9am and 5pm). Previously a digest was sent as soon as the
  backend next checked in, so anything set to "Digest" arrived as a trickle of separate
  messages rather than one batch.

### Changed
- **Several items short on the same order now arrive as one notification**, listing the
  items, instead of one push per line. An order with five short variants used to mean five
  near-identical alerts.
- **Notification titles now say which order and how much is short** — "Order #242 — 3 items
  short" rather than a repeated "Order awaiting product", so a notification is readable
  without opening it. This also makes the digest roll-up useful, since it is built from
  those titles.

### Fixed
- **Alerts set to arrive right away are no longer sent a second time in the next digest.**
  Delivery was being decided partly by an alert's built-in importance rather than purely by
  the delivery setting chosen for it, which double-sent some alert types and — in the
  reverse case — meant an alert switched to "Digest" could reach the in-app list and never
  the phone at all. Affected "Order awaiting product", "Material running low (warning)",
  "Pending orders over threshold", "Marketplace API usage — approaching limit" and
  "Secondary backup location unreachable" on the double-send side, and the five
  right-away-by-default alert types on the never-sent side.
- **Reconnecting a marketplace no longer restarts order sync from your sync start date.**
  Disconnecting used to forget how far sync had got, so reconnecting the same shop
  re-fetched every order back to the start date with full fee lookups — on a two-month
  history that was an hour-long sync and over a thousand API calls to learn nothing. The
  position now survives a disconnect and is only reset if you reconnect as a *different*
  shop. A first-ever sync also skips fee lookups for orders it already has the breakdown for.
- **A sync that's still running now says so.** The sync panel and the menu-bar indicator
  show "still running" / "Syncing…" while a sync is in flight, instead of reporting the
  previous run as the latest — which made a long first sync look like nothing was
  happening (and tempted a restart, which threw its progress away). A sync interrupted by
  quitting the app is now logged as such.
- **"Sync now" can no longer hang forever.** A manual sync that stalls is abandoned and
  logged after the same 10-minute limit the background sync already had, rather than
  silently blocking every automatic sync behind it.
- **Sync times in Settings are now shown in your local time zone.** They were an hour off
  during British Summer Time.

## [0.14.1] - 2026-09-14

### Added
- **Order lines can now be substituted for a sibling variant** (e.g. green → blue) straight
  from the order detail panel, as either a partial split or a whole-line swap. It's
  reversible via Undo up until the substituted units ship, and correctly unwinds chained
  substitutions. The linked rows now show a connector bar and colour-coded chips instead of
  plain caption text.
- **Materials can now declare ranked fallback substitutes** for when they run short. A
  material's Details tab has a new fallbacks list (add, reorder, deactivate/reactivate), and
  when a build is blocked on a bottleneck material or an order is short at pack-time, the
  ranked suggestions now appear inline with a one-click "use this instead" that logs which
  substitute was picked.
- **Materials can now be deactivated and reactivated from their detail panel**, matching the
  existing Products slide-over — previously this required the materials list's filter/bulk
  tools.

### Changed
- The Products slide-over's Deactivate confirmation now uses the same styled dialog as
  everywhere else in the app, instead of a plain browser confirm popup.

## [0.14.0] - 2026-09-14

### Added
- **Ship-by dates and shipment tracking are now pulled in from Etsy and eBay.** Order sync
  now captures the marketplace's fulfillment deadline (Etsy's expected ship date, or the
  earliest eBay ship-by date across an order's line items) and, once the marketplace
  reports it, the shipment tracking number and carrier — shown with a copy-to-clipboard
  button in the orders table's Fulfilment column and the order slideover's Shipping tab.
  Etsy buyer personalization/customization text is also now captured per order line and
  shown under the relevant line item.
- **Product images can now be imported by pasting a URL**, matching the existing material
  image field — previously only drag-and-drop or local file upload were available.
- **Bulk BOM edit now covers the Kitting BOM**, supports selecting multiple BOM lines at
  once, and pre-fills "Substitute with" from each line's actual existing override instead
  of always defaulting to "Keep the base material".
- **The products list can now show or hide inactive products** (a "Show inactive (N)"
  checkbox, matching the materials list), and the products CSV now round-trips the
  active/inactive flag on import and export.

### Fixed
- **CSV downloads no longer occasionally fail to start.** The blob URL backing the
  download could be revoked before the browser had a chance to begin the download in some
  browsers; revocation is now deferred until after the download starts.
- **Disabled materials no longer appear as pickable options in BOM and Kitting BOM
  pickers** (Build BOM, Kitting BOM, the Default Kitting BOM, order kitting extras, and the
  override "extra material" picker). A BOM line already pointing at a since-disabled
  material still displays and keeps working.

## [0.13.1] - 2026-09-12

### Changed
- **The dashboard's "Blocked orders" is now "Orders awaiting products".** Waiting on stock
  or packaging you can still build/assemble more of is the normal, expected state for a
  maker — it no longer shows in red or pages you outside quiet hours. **"Blocked orders"**
  is now reserved for the rarer, genuinely stuck case: an order for a product with no BOM
  (or kitting BOM) at all, so the shortfall can never close on its own. That case gets its
  own dashboard table, nav badge colour, and notification type ("Order blocked — no BOM
  defined"), separate from the routine "Order awaiting product" alert.

### Fixed
- **Alerts now clear themselves once the condition they warned about is resolved.** An
  order-awaiting-inventory, material-forecast, or pending-order-backlog alert used to sit
  unread until someone dismissed it by hand, even after the order was fully allocated, the
  forecast recovered, or the backlog dropped back under threshold. Those alerts now mark
  themselves read automatically the moment the underlying condition clears.

## [0.13.0] - 2026-09-11

### Added
- **In-app, Windows-toast and Pushover notifications.** A bell-style **Alerts** item in
  the sidebar shows a live unread count and a dropdown of recent notifications, with
  mark-read and mark-all-read. A new **Notifications** settings page controls delivery
  channels (Windows toast; Pushover mobile push, with test/replace/remove), quiet hours,
  the daily/weekly shipped-order summary schedule, and per-alert-type delivery mode
  (right away, digest, or off). Alerts hook into existing conditions rather than
  duplicating their logic — platform auth/rate-limit errors, backup failures, low-stock
  and stockout forecasts, orders awaiting inventory, and a platform nearing its daily API
  call budget — plus a daily/weekly summary of shipped orders' profit and COGS.

## [0.12.1] - 2026-09-07

### Fixed
- **Auto-sync no longer stalls for hours when a marketplace hits its daily API limit.**
  A burst of listing-quantity pushes could spend the whole day's Etsy API budget by
  midday; the next order-sync tick then hit a "try again in ~2 hours" response and slept
  on it, freezing that platform's sync — no error, no log line — until the app was
  restarted. Sync now refuses to sleep on a multi-hour back-off, abandons any tick that
  runs too long, and treats a stuck connection as needing re-authorisation.

### Changed
- **Listing quantity pushes are deduplicated and rate-limited.** A stock change that
  touches a shared material (a box, a common filament) used to re-push every listing that
  uses it, even when the number was unchanged — thousands of needless marketplace calls.
  Now a push is sent only when the quantity StockSmith would send actually differs from
  what the marketplace already holds, and automatic pushes pause automatically as the
  day's API usage nears the platform's budget (order sync is never paused). Each platform's
  Sync panel shows calls-used-today against that budget.
- **A background sweep re-checks listing quantities and retries failed pushes.** Runs
  hourly, re-asserting any listing whose quantity hasn't been confirmed in a while and
  retrying pushes that previously errored — the periodic reconciliation the push path
  never had.
- **"Create draft purchase" on the dashboard now opens the full New purchase panel.**
  The dashboard's "Time to stockout" section gains a per-supplier **Create draft purchase**
  button that drafts every at-risk material from that supplier in one order; the existing
  per-material buttons (dashboard and material detail) use the same flow. Instead of the
  old stripped-down draft editor, they open the standard New purchase slideover with the
  supplier and lines pre-filled — each line's quantity set to the smallest whole multiple
  of the material's typical reorder qty that clears its warning threshold, priced at the
  last known unit cost.

## [0.12.0] - 2026-09-04

Composing a purchase order is now a forecasting check rather than a data-entry form, and
the materials panel matches the rest of the app. Plus supplier order numbers, CSV export
for the orders and purchases lists, and a batch of reliability fixes.

### Added
- **The New purchase panel is rebuilt around "will this order cover me?"** A header with
  three stat tiles — Lines, Order total, Cover on arrival — sits above a line editor that
  shows each material's last paid price (`last paid £4.20 · #PO-4521 · 12 Aug`) with an
  up/down percentage badge, and flags an input amber when the price has risen. The order
  total tints amber and reads "N lines above last price" when any line is over what the
  supplier last charged. A **Stock alerts** card lists every material below its reorder
  point — chosen supplier first — with a suggested quantity and one-click **Add**. The
  footer's **Raise purchase order** button explains, in three places, why it's disabled
  when it is.
- **Purchases carry a delivery & carriage charge.** A single figure per order, added to
  the displayed order total and shown on both purchase panels and the CSV export. It is
  informational — it is never apportioned into unit costs.
- **Purchases record the supplier's own order number.** Free text — their PO, order or
  invoice number — entered in the purchase slide-over. It leads the list's **Order**
  column as `PO-4521 (#12)`, falling back to `#12` when unset, because that's the number
  you quote when chasing a delivery. Included in the purchases CSV export.
- **CSV export for the Orders and Purchases lists**, matching the export already on
  Materials and Products.
- **The dashboard's Blocked orders table has a Channel column** — an Etsy / eBay / Manual
  pill beside the placed date.
- **Manual orders can be tagged with a source** — `Manual · direct sale`,
  `Etsy · keyed by hand`, `eBay · keyed by hand` — kept separate from the channel tag that
  marketplace sync applies automatically.

### Changed
- **The materials slide-over now works like the product slide-over.** One **Save / Revert**
  bar in the footer with a context summary, in place of the old per-form Save button. Tabs
  are reordered to **Details, Supplier, Stock** and open on Details; the former Counting
  tab is folded into the foot of Details under a "Stock counting" heading (old
  `?tab=counting` links still work). The Stock tab's adjustment form is unchanged.
- **Supplier lead times are set in business days, not weeks.** A supplier's default lead
  time and the shop-wide fallback (Settings → Forecast) now take a whole number of
  Mon–Fri business days. Existing values are converted on upgrade at 5 business
  days/week. A fresh install now defaults to 5 business days (one week) rather than the 20
  that a mechanical conversion of the old four-week default produced.
- **The stock takes list says how a closed take actually turned out.** The status column
  now reads **Completed** when every line was counted and applied, **Partially completed**
  when some lines applied but others were left blank or held for review, and **Closed**
  when the take was closed without a single line applied. Open takes still show
  **Open N days**. The progress column no longer snaps back to `0 / N` the moment a take
  closes — it keeps showing how many rows were counted (`37 / 40`), on the list and on the
  take's own summary.
- **Purchase line quantities read as whole numbers** — `30 g`, not `30.0000` — on the
  list and seeded into the line editor. The line editor drops the per-line Notes column
  (existing notes are still saved), narrows the Ordered box, and no longer scrolls
  sideways on a long material name.
- **Settings toggles render as switches** instead of bare checkboxes, across background
  sync, backups and the reference-data tables.
- **A material with no image falls back to its colour chip** in the slide-over hero, the
  way the list already does, and the **Colours** settings table shows a swatch next to
  each colour name.

### Fixed
- **"Create draft purchase" from the dashboard** returned "Internal server error" every
  time. Fixed.
- **Recording a delivery on a purchase that has a supplier** saved the delivery but then
  returned "Internal server error". Fixed.
- **New kitting-BOM lines listed filament by default**, and could show materials from
  categories not marked **Show in Kitting BOM list**. New lines now default to a material
  from a listed category. The "Material categories" reference table also no longer labels
  its add button "New material categorie".

## [0.11.0] - 2026-09-03

Reorder timing that knows how long each supplier takes, shorter kitting-BOM material
lists, and a round of speed and reliability fixes.

### Added
- **A supplier can carry its own lead time, and time-to-stockout uses it.** Set a
  **Default lead time (weeks)** on any supplier in Settings → Suppliers. A material bought
  from that supplier is then flagged for reorder that many weeks earlier — eight weeks of
  cover from a supplier that takes two weeks to deliver now reads the same urgency as six
  weeks from one that ships next day. The lead time shows next to the supplier on the
  dashboard's time-to-stockout list and under the supplier in the materials list. Leave it
  blank and the material falls back to the shop-wide default in Settings → Forecast, which
  now applies to the reorder point as well as to estimating when an on-order purchase lands.

### Changed
- **Kitting-BOM material pickers only list packaging by default.** Each material category
  now has a **Show in Kitting BOM list** switch (Settings → Material categories), on for
  Packaging and off for everything else. The kitting BOM on a product, the kitting
  overrides on a variant or an order, and the default kitting BOM in Settings now only
  offer materials from ticked categories — no more scrolling past filament and screws to
  find a box. Anything already on a kitting line stays selectable regardless.
- **Assigning a product to an unrecognised order line** now groups the product dropdown by
  category, sorted A–Z, instead of one long flat list.
- **Choosing a replacement material** for a variant no longer offers retired (inactive)
  materials.

### Fixed
- **Every screen loads faster.** Authenticating each API request was running a full
  password hash on the backend, one at a time, so a screen that fires a dozen requests as
  it opens spent several seconds waiting before any data arrived. Verified requests are now
  remembered for the life of the backend, cutting a typical navigation from around four
  seconds to a fraction of that.
- **Starting a stock take that covered a product with a category set** failed with
  "Internal server error". Fixed.
- **Migrating a multi-variation eBay listing** that had SKUs on its variations but none on
  the listing itself failed with "The listing SKU cannot be null or empty". StockSmith now
  sets the listing-level SKU as part of the migration, and the listing picker explains up
  front when a listing can't be migrated yet because it has no SKU to align.

## [0.10.0] - 2026-09-02

The second half of the redesign. 0.9.0 moved the furniture — sidebar, slide-over panels;
this pass restyles what's inside every screen so they read as one app, and rebuilds the
dashboard around what actually needs your attention.

### Changed
- **The dashboard is rebuilt around blocked work.** Four figures across the top —
  blocked orders, materials at risk, overdue counts, inventory value — each a link to the
  list it summarises. Below them, one **Blocked orders** table that merges "short on stock"
  and "short on packaging" into a single queue, oldest first, so nothing waiting on you is
  split across two panels. Then time-to-stockout grouped by supplier, a stock-take card
  with a progress bar and the items due for counting, and the products whose margin has
  moved most. The standalone "Lowest buildable products" and "Due for counting" tables are
  gone — the first was rarely acted on, the second now lives on the stock-take card.
- **The orders list splits into two groups instead of status tabs.** Everything still to
  fulfil sits in **Awaiting shipment**, oldest first, pinned above **Shipped & cancelled**.
  An order moves down only once it ships or is cancelled. The Fulfilment column already
  tells you *why* an order is waiting (short stock, needs a build, ready to ship), which is
  more useful than a Pending/Allocated tab.
- **Every list and detail panel picked up the same visual grammar** — stat tiles at the
  top of a detail view, denser tables, a single Save / Revert in the panel footer instead
  of a Save button on every section, and clicking anywhere on a row opens it.
- **The product panel's Bill of Materials, pricing and variant screens were reworked** for
  the new density: tighter BOM rows, right-aligned figures, and variant material
  substitutions shown as an inline swap rather than a second table.
- **Recording a build as failed now asks which materials to scrap.**
- **The stock-take approve step says what it will actually do.** Instead of implying
  nothing changes, it now reads "Of N counted lines, X adjust the recorded quantity and Y
  confirm it unchanged" and names how many blank lines are left alone. The separate Review
  tab is gone — lines held back for a decision are settled on the Unresolved variances
  page, linked from the stock-take when there are any.
- **Settings is one consistent surface.** Every section is the same card, every form the
  same label-left rows, and the Connection tab is a card like the rest. Editing a listing
  profile and navigating away now warns about unsaved changes, the same as everywhere else.

### Added
- **The materials list and each material's panel show time to stockout** — weeks of cover
  left at the current consumption rate, with finished-goods stock counted in, and a
  warning / critical badge. Grouped by supplier so one purchase order clears a set.
- **A material's panel lists what it's used in** — every product and variant whose recipe
  includes it, with the quantity per build.
- **Product images now record their pixel dimensions**, shown on the Assets tab, so you can
  see at a glance whether an image meets a marketplace's size minimum. Non-image files
  (design source, print files) list with a download link.

### Fixed
- **Starting a stock take that included a filament — any material with a material type set
  — failed with "Internal server error".** The count sheet needs each material's type to
  group it, and two of the code paths that build the sheet weren't loading it. Fixed; a
  filament stock take works.

## [0.9.0] - 2026-09-01

A new look for the whole app: navigation moves to a sidebar, and opening a product,
material, order, purchase or stock take no longer leaves the list behind for a new page —
it slides a panel over it instead.

### Changed
- **Navigation moved from a top bar to a sidebar**, and every screen picked up a denser,
  more consistent visual style — tabs, dialogs, buttons and status pills all restyled to
  match.
- **Clicking into a product, material, order, purchase or stock take now opens it in a
  panel over the list, instead of navigating to a full page.** The list stays put behind
  it, so closing the panel or stepping to the next/previous item never re-fetches or loses
  your place. Each one is still its own URL — a direct link or a bookmark opens straight to
  the right item — and leaving a panel with unsaved changes still asks first, the same as
  before.
- **Materials, orders and purchases now split their detail view into tabs**, matching
  products and stock takes: Materials into Details / Purchasing / Counting / Stock, Orders
  into Lines / Financials / Shipping, and Purchases into Lines / Receiving history.

## [0.8.0] - 2026-08-22

Two orders currently stuck out of sync — dispatched on the marketplace before StockSmith could allocate them — will now record a real postage cost once mapped and shipped, instead of silently reading as free. The products list can now show you this kind of gap before it reaches an order: sale price, materials, packaging and postage cost, together, with a filter for what's still missing.

### Fixed
- **Orders dispatched on the marketplace before they were allocated here shipped with no
  postage cost, making them look more profitable than they were.** When a marketplace SKU
  isn't recognised, the order line has no product attached — so there is nothing to allocate
  (which is the "shows as shipped, but no units are allocated" warning) and, less visibly,
  no shipping profile to take a postage cost from. Mapping the line by hand fixed the first
  problem but never the second, so the order shipped with postage counted as £0. It now
  resolves the shipping profile whenever a line is mapped, created or re-allocated. 26 of
  this shop's shipped orders are affected, overstating profit by about £95 between them.
- **A shipping profile assigned after an order had already shipped never took effect.** The
  order would show the profile's name against a blank postage cost, and because shipping
  can't be changed on a shipped order there was no way to correct it. The cost is now
  recorded at the point the profile is resolved. Four orders were in this state.
- **Multi-unit orders that got their stock from a build were charged for a box per unit.**
  Packaging is meant to be counted once per parcel. That default was applied when an order
  was allocated, but not when a build handed it stock — so an order whose packaging was set
  up after it arrived, then filled from a build, consumed three boxes and three labels for a
  single parcel. Two orders were affected.

  **Orders already shipped are not corrected automatically.** They keep the figures they
  shipped with; ask for them to be repaired if you want the history restated.
- **Creating an Etsy draft could fail with "A readiness_state_id is required for physical
  listings."** Etsy's own API documentation lists that field as optional, but the live
  endpoint refuses a physical draft without one. A listing profile now needs a processing
  profile picked, same as it already needs a shipping profile, and the draft panel says so
  up front instead of letting the create call fail.

### Added
- **Orders missing a postage cost now say so.** A shipped order that never recorded what
  postage cost is marked "No postage cost" on the orders list and explains itself on the
  order, instead of quietly reporting a profit that leaves it out. Separate from the
  existing "COGS pending" mark, which means something else and is fixed a different way.
- **The products list now shows what each product costs to sell.** Sale price, then
  materials, packaging and postage stacked in one column, with the shipping profile named
  underneath. For a product with variations each figure shows the range across them — the
  list previously showed the base recipe's cost, which for some products matched no
  variation actually sold.
- **Products with missing cost information can be found in one place.** A count beside the
  products list says how many are missing a shipping profile or a materials recipe, and
  filters down to exactly those. This shop has 9. Products genuinely sent without packaging
  are not counted — no packaging is a real answer, not a gap.
- **The product margin estimate no longer treats missing postage as free.** Where no
  shipping profile is set, the margin is marked as excluding postage rather than quietly
  reading £0.

## [0.7.2] - 2026-08-19

Deliveries can now be recorded as they actually turn up, line by line, instead of a
purchase order being all-or-nothing — and each one is costed at the date it arrived. Count
sheets are grouped the way your shelves are, and things there is no point counting can be
left off them.

### Added
- **Deliveries are recorded line by line, as they actually turn up.** A supplier who sends 6
  of 10 now and the rest next month can be recorded that way, instead of forcing a choice
  between two wrong stock figures. "Record a delivery" on the purchase order lists what's
  still outstanding, filled in with all of it, and you change only what differs.
- **Split deliveries cost correctly.** Each delivery is priced at the date it arrived, so a
  material's average cost reflects when the stock actually landed rather than pretending it
  all came at once. Leave the cost of a delivery blank and it takes its share of the order
  line; fill it in when the supplier billed that delivery separately.
- **A short delivery can be closed off.** When the rest of a line is never coming, close it:
  it stops counting as on order and the purchase can complete, without rewriting what you
  originally ordered. You're asked whether you were charged for the full quantity anyway.
- **One delivery can be undone without undoing the order.** Each is listed on the purchase
  with its own Undo, so a mis-keyed figure doesn't mean reversing everything and starting
  again.
- **Count sheets are grouped the way your shelves are.** Products by category, then by their
  parent SKU so a product's variations sit together; then materials, in the category order
  you've arranged under Settings. Before this it was one long alphabetical list with every
  kind of thing mixed in, which meant walking back and forth. The downloaded sheet is in the
  same order, and groups fold away so you can work through one shelf at a time.
- **Products that are made to order can be left out.** Tick "Made to Order" on a product and
  it stops appearing on count sheets and on the list of things due for counting, for all of
  its variations. There's nothing on a shelf to go and count, so there's no point being
  asked.
- **The first delivery of something new counts as having counted it.** Buy a material you've
  never had before, receive it, and StockSmith takes the delivered quantity as verified — it
  knew there were none, and now it knows exactly how many arrived. It won't do this for
  something that merely ran out and was restocked: that zero was a belief, not a count, and
  checking it is the whole point.

### Changed
- **An order's discount now reads as part of what was paid, not as another deduction.** The
  order page listed Order value paid, Postage paid and Discount side by side, which looked
  like the discount came off the total a second time — it doesn't, and never did, because
  the order value shown was already net of it. The discount now sits under the figure it
  explains, as "£6.99 − £1.40 discount", so the top row is simply the figures that add up to
  the net profit beneath it. The shipping profile moves under Postage cost for the same
  reason, instead of sitting in its heading.
- **The Products list is grouped by category**, matching how the Materials list has always
  worked, with a heading and a count for each. What 0.7.1 called a product "type" is now a
  product "category" throughout — it was the same idea as a material category under a
  different name, on two pages meant to read alike. Anything you'd already set is carried
  over.
- **"On order" now means what's still to come**, not the whole order, everywhere it appears:
  the materials list, buildability, packaging capacity and the stock forecast. A
  part-delivered order used to be counted twice — once as stock on the shelf and again as
  something still on its way.

### Fixed
- **eBay discounts were not being recorded, so those orders looked more profitable than they
  were.** eBay reports the item total before any discount and the discount separately;
  StockSmith was reading the discount from the wrong field name, which returned nothing
  without ever failing. Any eBay order with a multi-buy or volume discount therefore counted
  the discounted money as revenue. Ten of this shop's eBay orders were affected, overstating
  profit by £15.36 between them. New orders are now correct, and the figures are checked
  against what eBay says the buyer actually paid so a gap like this says so instead of
  sitting quietly. Etsy was never affected — it takes its discount off before StockSmith
  sees the order, which is why its net profit has always been right.

  **Orders already imported are not corrected automatically** — a sync only revisits recent
  orders, so the affected ones are exactly the ones it skips. Ask for them to be re-read if
  you want the history put right.
- **A material's history now adds up to its stock figure.** Purchases were listed against the
  date they were ordered, and orders that hadn't arrived were mixed in with things that had
  actually moved stock, so the rows never summed to the quantity shown above them.
  Deliveries and adjustments now account for it exactly, and what's still on order is shown
  separately.
- **Editing a purchase order no longer loses what's been received against it.** Saving any
  change to a purchase — even just its notes — used to rebuild all of its lines from
  scratch.

**Before updating, take a backup** (Settings → Backups). This release changes how material
stock and cost are worked out from your purchase history. The upgrade checks itself as it
runs and was verified against a copy of a real database, but a backup is the thing that
makes it reversible.

## [0.7.1] - 2026-08-18

StockSmith can now count stock properly. Say how often each thing is worth checking, and
it tells you what's come round, gives you a count sheet to work from — on screen or on
paper — and shows you every difference before it changes anything. Material categories
also stop being a fixed list of seven: add your own, and set what each one does.

### Added
- **StockSmith now tells you what needs counting.** Stock drifts from what the app thinks
  you have — a dropped print, a miscount, something used and never recorded — and until now
  the only way to find out was to check everything. You can now say how often each thing is
  worth counting, and the dashboard lists what's come round. Nothing is blocked or nagged
  about; it's a list to work from.
- **Set how often by group, not one item at a time.** Give a whole category a tier — resin
  every month, packaging every three — and everything in it follows, including any category
  you've added yourself. Anything unusual can be set on its own and overrides the group.
  Each item's page says which of the two it's currently getting, so it's clear where to go
  and change it.
- **Products can have a type.** Keyring, coaster, whatever you sell — products had no way of
  being grouped before, only a name and a SKU. Set one on the product page or manage the list
  under Settings > Reference data; the Products list gains a column and a filter for it.
  Types are also what lets products be scheduled for counting by group.
- Sensible counting intervals are set up already (30, 60 and 90 days by tier) so this is
  useful without configuring anything first. Change any of them under Settings > General.
- **Counting something by hand already counts.** Use "Set exact amount" on a material or
  product and StockSmith takes that as a physical count — it stops being listed as due and
  its count date moves to today, so you're not asked to do the same job twice. Adjusting
  by an amount doesn't do this: knowing two got broken isn't the same as having checked
  what's left.
- **Your existing counts are recognised.** Anything you've previously set an exact amount
  for starts out dated from when you did it, rather than the list arriving with your whole
  catalogue on it. Items you've never counted still say so.
- **Stock takes.** Pick what to count — materials, finished stock, or both, narrowed to a
  category or type, or just what's due — and StockSmith builds a count sheet and notes what
  it currently thinks you have. Fill it in on screen or export it, count with the sheet in
  your hand, and upload it back. Then it shows you every difference before anything is
  changed.
- **Differences it can't safely decide are handed to you, not applied.** Two cases: stock
  that moved while you were counting, and stock that's been picked for an order. The second
  matters more than it sounds — units boxed up ready to post have left the shelf but are
  still counted as stock until the order ships, so counting the shelf comes up short by
  exactly that much. Applying that would quietly write off goods sitting by the door.
  StockSmith flags them instead and tells you why, with three choices: use what you
  counted, keep the figure it has, or clear it and count again later. The count sheet also
  shows how many are already picked, so you can go and find the boxes and avoid the
  question.
- **A stock take can close with questions outstanding.** They don't hold it open — they
  move to an "unresolved variances" list, linked from the dashboard, so you can settle them
  whenever without having to remember which count they came from.
- **Uploads are shown to you first.** A spreadsheet with a typo in it doesn't half-apply:
  you see what read cleanly, what didn't and why, and choose between applying the good rows
  or fixing the file and starting again. Nothing is saved until you say so.
- **Rows left blank are left alone.** Not counted isn't the same as counted zero — a blank
  changes no quantity and doesn't mark the item as counted, so it stays on your list.
- **Material categories are yours to set up.** Settings → Reference data → Material categories
  lets you add, rename, reorder, merge and delete them, instead of being stuck with the seven
  that were built in. Your existing categories carry over exactly as they were, in the order
  they were already in.
- **Categories now carry their own behaviour.** The things StockSmith used to assume about
  filament and packaging are checkboxes on each category: whether a failed build still uses the
  material up, whether kitting counts it once per order rather than once per item, whether it
  has a colour and a material type, whether its cost reads per kilo, and which unit to default
  to. Set them on any category, including ones you add — so a new "Vinyl" can behave like
  filament, and resin can have a colour, which it never could before.

Counting is saved as you go, on the machine rather than in the window, so a stock take
survives closing StockSmith and picks up where you left it.

### Fixed
- **Clearing a field on a manufacturer, supplier or colour now sticks.** Emptying a website
  address or a hex code appeared to save and then came back the next time the row was opened.

## [0.7.0] - 2026-08-17

StockSmith now keeps syncing after you close the window, and can start with Windows —
so orders keep importing and stock keeps going out while you're doing something else.
Also fixes Etsy order syncing giving up when Etsy was slow to answer, which could leave
a shop unsynced for days.

### Added
- **StockSmith keeps syncing when you close the window.** Closing it now tucks it into the
  notification area at the right-hand end of the taskbar rather than shutting it down, so
  orders keep importing and stock keeps going out to Etsy and eBay while you get on with
  something else. Click its icon there to open it again, or use Quit on it to close
  StockSmith properly. The first time the window disappears you'll get a note explaining
  where it went, so it doesn't look like a crash.
- **It can start with Windows.** Settings → General → Background syncing. It starts straight
  into the notification area without opening a window. One thing worth knowing: this happens
  when you *sign in*, not when the PC powers on — so after an overnight Windows Update
  restart it only starts once somebody signs in, unless Windows is set to sign you back in
  automatically. The README explains how to turn that on.
- **You can see whether it actually stayed running.** The same panel lists any stretches in
  the last week where nothing synced at all — which is what a night the PC was off, or
  asleep, looks like. Before this, a quiet night and a night StockSmith wasn't running were
  impossible to tell apart.
- **It restarts its own engine if that stops.** The part of StockSmith that does the actual
  work used to be started once and never checked on again, so if it stopped, the app sat
  there looking fine and syncing nothing until somebody restarted it. It's now checked every
  half-minute and restarted if it has gone, backing off if it can't start.

### Changed
- **Closing the window no longer asks about unsaved work.** It doesn't need to — the window
  is still there with your half-finished form in it, waiting for you. Quitting from the
  notification area is the only thing that can lose anything now, and that asks first.

### Fixed
- **An engine left behind by a crash is cleared up instead of being left running.** If
  StockSmith was killed off — Task Manager, a power cut mid-shutdown — its engine could
  survive without it and quietly hold on to your database. The next launch now finds it and
  clears it away rather than starting a second one beside it.
- **Only one copy of StockSmith can run at a time.** Opening it again when it was already
  running in the notification area now brings the existing window back instead of starting a
  second copy competing for the same database.
- **Etsy order syncing no longer gives up when Etsy is slow to answer.** Part of each sync
  fetches the fee breakdown for an order. If Etsy didn't respond to one of those in time,
  the whole sync stopped — and because it stopped before recording its progress, the next
  attempt started from the same place and hit the same wall. A shop could sit like that for
  days. Now a slow fee lookup just means that order arrives without its fee breakdown yet,
  and everything else imports normally.
- **A failed sync now tells you why.** Some failures were recorded with no reason attached,
  so Settings → Integrations showed a sync marked as failed with nothing next to it. There
  is always a reason there now.
- **Automatic syncing can no longer stop without saying so.** A brief hiccup reading the
  database could switch off the background sync for a platform until the app was restarted,
  with nothing shown anywhere — it carried on reporting itself as connected while syncing
  nothing. It now rides out the hiccup and carries on with the next cycle.

## [0.6.3] - 2026-08-14

Fixes an update that could apply itself only halfway, and makes setting up listing profiles
possible without going and looking up id numbers by hand.

### Fixed
- **Updating no longer leaves you running half of the old version.** Windows can't replace
  a file that's in use, so if StockSmith was running when an update installed, the app
  updated but the part of it that does the actual work didn't — and the two carried on
  together looking almost fine. That's what made the Integrations page fail after updating
  to 0.6.2. StockSmith now notices and tells you to close it fully and run the installer
  again, rather than carrying on in a half-updated state. **If you're on 0.6.2 and the
  Integrations page is erroring, this is why — installing this version fixes it.**
- **The window closes when you click the X.** If StockSmith wanted to ask about unsaved
  work but couldn't show the question, the close was cancelled and nothing appeared, which
  left the X looking broken. It now closes rather than trapping you.

### Changed
- **Listing profiles are set up by name, not by id number.** Etsy identifies your category,
  shipping profile and return policy by numbers it never shows you anywhere in Etsy itself.
  Now you search for a category the way you would on Etsy, and pick your shipping profile
  and return policy from a list of your own. Return policies are described by what they do
  — "Returns and exchanges within 30 days" — because Etsy doesn't give them names.
- **Options read as words.** "I did" rather than `i_did`, and eBay's item condition is a
  list to choose from instead of something to type.
- **Etsy needs reconnecting once.** Reading your shipping profiles needs a permission
  StockSmith didn't previously ask for. Everything else works as before until you do.

## [0.6.2] - 2026-08-14

Groundwork for creating listings from StockSmith, plus the tool that makes it possible:
your Etsy listings already hold descriptions, prices and photos that StockSmith never
stored, and it can now read them back.

### Added
- **Fill in missing descriptions, prices and photos from Etsy.** Settings > Integrations >
  Check Etsy. It reads the listings your products are already linked to and offers what
  they hold: the description, the price of each variation, and the main photo. Tick what
  you want and it fills them in. It never overwrites anything you've already typed, so
  it's safe to run again later — the second time it simply finds less to do.
- **See which products won't fit Etsy's or eBay's rules before you try to list them.** The
  two stores cap things differently — a SKU can be 50 characters on eBay but only 32 on
  Etsy, a title 140 on Etsy and 80 on eBay — and StockSmith now checks your products
  against both and says which ones would be rejected, and by which store. It only appears
  when something needs attention.
- **Listing profiles.** Etsy and eBay both need details an inventory system never cared
  about: a category, who made the item, which postage policy applies. Most products answer
  these the same way, so a profile answers them once and products use it. StockSmith can
  suggest profiles by reading the listings you already have. On its own this doesn't do
  anything visible yet — it's the setup that lets StockSmith create a listing for you in a
  future update.
- **Separate listing titles from product names.** A product name is what you call it; a
  listing title is written for search and has a length limit. You can now keep both, and
  set a different one per store when Etsy's longer limit is worth using.
- **Correct a store's limits yourself.** If Etsy or eBay changes one — or one of
  StockSmith's built-in values turns out to be wrong — you can change it in Settings
  without waiting for an update.

### Fixed
- **Bulk-editing BOM overrides no longer quietly does nothing.** The "Value" box was free
  text, so a typo, a capital letter in the wrong place or a stray space matched no
  variants at all and the preview came back empty — which looked identical to there being
  nothing to change. It's now a list of the values actually in use.

## [0.6.1] - 2026-08-09

**Back up your data before updating.** This release changes the database and the app
applies that automatically on first launch. Nothing here is designed to lose data, but
this is the last update where you have to do that by hand — from now on StockSmith backs
itself up.

### Added
- **StockSmith now backs itself up.** Settings > Backup. One backup is a single zip
  holding your database and every product image. It runs automatically once a day while
  the app is open, keeps the last seven, and you can take one on demand at any time.
- **Copy each backup to a second folder.** Point it at OneDrive, Dropbox or anywhere that
  syncs, and your backups end up somewhere other than this computer — which is the copy
  that still helps if this computer is the thing that fails. If that folder ever stops
  working, StockSmith tells you instead of failing quietly.
- **Restore from a backup.** Choose one, confirm, and StockSmith restarts and puts your
  data back as it was. A snapshot of your current data is taken first, so a restore can
  itself be undone. Marketplace connections are deliberately not included in backups, so
  after restoring onto a different computer you'll need to reconnect Etsy and eBay —
  nothing else is lost. Restore runs on the computer hosting StockSmith; other devices
  wait and reconnect on their own.
- **Reference data can be edited.** Manufacturers, suppliers, material types and the new
  Colours list all live under Settings > Reference data, and open in place so you can
  correct several without leaving the page. Renaming one updates every material, purchase
  and order that uses it. Duplicates — the two spellings of one supplier that built up
  over time — can be merged into a single entry.
- **Colours are a real list now.** They used to be free text typed onto each material, so
  "Black", "black" and "BLACK" were three different colours. Existing values are merged
  automatically on first launch, keeping whichever spelling you used most.
- **Shipping profiles can be archived.** A profile you no longer offer disappears from the
  pickers while every past order it shipped under keeps its costs.
- **Unsaved changes are protected in Settings too.** Editing forecasting thresholds,
  marketplace credentials or backup settings and then navigating away now asks first,
  the same way the product and material pages already did.

### Changed
- **Products show one sellable figure instead of four raw numbers.** The list had three
  columns of buildable/sellable counts and the product page repeated them. There is now a
  single headline — what you can actually sell right now, which is also what's pushed to
  your marketplaces — with the breakdown in words underneath: how many are built and free,
  how many more you could build, and what open purchase orders would add.
- **Settings is reorganised.** General comes first and Connection last. Each marketplace's
  fee components moved onto that marketplace's own card under Integrations, and shipping
  profiles moved to Reference data. The Pricing tab keeps the one setting that really is
  shop-wide — which channel your margins are estimated for — and now shows which fees that
  choice actually applies.
- Copy buttons on product names and SKUs.

### Fixed
- **A quantity limit was reported as "nothing built" even when units were on the shelf.**
  The label only appears now when something genuinely external — packaging, or a platform
  quantity cap — is holding the figure down.
- **Deleting a shipping profile silently changed past orders.** It removed the profile from
  every product, variant and completed order that referenced it, quietly altering what those
  orders recorded being shipped under. Profiles in use can no longer be deleted; archive
  them instead.
- **StockSmith stopped writing its own log file after startup.** Applying database updates
  switched off the logging configured moments earlier, so `backend.log` was missing almost
  everything that happened after launch — which is exactly what's needed when diagnosing a
  problem.
- Reference data lists could never be corrected: there was no way to rename, merge or remove
  an entry once created, so a typo introduced by an import was permanent.

## [0.6.0] - 2026-08-06

**Back up your data before updating.** This release changes the database, the app
applies that automatically on first launch, and it cannot be undone.

**Two figures will move, on existing orders as well as new ones.** Net profit goes
**up** on any order with more than one item — packaging was charged per unit when only
one box was ever used. Product and variant margins read slightly **lower** — packaging
is now counted against them. Your stock, prices and orders are untouched; only the
arithmetic changed.

Orders shipped before this update need a one-off repair before their packaging cost
shows up — run `scripts/backfill_order_kitting_ledger.py` (dry run first, then
`--apply`). It moves no stock.

### Added
- **Fee reporting signature** for eBay, in Settings > Integrations. eBay requires UK and
  EU sellers to digitally sign requests for financial data; setting this up once is what
  lets StockSmith read your eBay fees. See
  [docs/ebay-fee-reporting.md](docs/ebay-fee-reporting.md).
- **Bill of Materials and Kitting BOM are now one tab**, with the two tables stacked and their
  columns lined up so you can read a product's build cost and packaging cost together.
- **Both tables now show cost.** Each line shows what its quantity costs at the material's
  current price and what share of the total that is, with a total under each table — so it's
  obvious at a glance which material is driving a product's cost.
- **Save buttons stay greyed out until there's something to save**, everywhere on the product
  page. Previously every Save button was always clickable, so it never told you anything.
- **You're now warned before losing unsaved edits** — switching tabs, collapsing a variant,
  changing the pricing mode, leaving the page, or closing the app window all ask first, and
  name what's unsaved. This covers the Materials pages too: editing a material's details, a
  half-typed stock adjustment, or a part-filled new-material form.
- **Save buttons on the Materials pages** follow the same rule as products — greyed until
  there's something to save, and stock adjustments stay disabled until they have both a value
  and a reason.

### Fixed
- **eBay platform fees were never imported.** Every eBay order showed its fees as "Not
  yet settled" indefinitely, even after eBay had taken them and made the payout
  available — because eBay was rejecting StockSmith's request for the fee breakdown and
  the failure was never reported anywhere. Net profit on every eBay order was overstated
  by the missing fee as a result. Fixing this needs a one-off setup step: Settings >
  Integrations > eBay > **Fee reporting signature**. Orders already imported keep their
  blank fees until backfilled — see
  [docs/ebay-fee-reporting.md](docs/ebay-fee-reporting.md).
- eBay fee data was also being requested from the wrong address (`api.ebay.com` rather
  than `apiz.ebay.com`), and the amount eBay pays out per order was being reduced by the
  fee a second time. Both were masked by the rejection above and are fixed together.
- An order with no fee figure now reads "Not reported yet" rather than "Not yet settled",
  which claimed to know something the app had no way of knowing.
- **Editing a product could silently discard your changes.** Saving anything on a product page
  refreshed the whole product, which wiped out unsaved edits in every other section — so typing
  a BOM quantity while a background refresh landed could lose it with no warning. Every editor
  on the page now keeps your edits until you save or discard them yourself.
- **A variant's name could show out of date.** Renaming a variant elsewhere never reached an
  open variant row, which kept displaying the old name until the page was reloaded.
- **Packaging was over-charged on every multi-unit order.** StockSmith has always known
  that an order shipping several units needs one box, not one per unit — the Kitting
  section showed exactly that — but cost of goods charged for a box per unit anyway. A
  three-unit order using a £1 box was charged £3 for packaging, so net profit was
  understated on every order with more than one item. Packaging cost is now taken from
  what the order actually consumed, and it moves when you change an override.
- **Cancelling a shipped order put back too much packaging.** The same per-unit assumption
  ran on returns, so cancelling a three-unit order returned three boxes to stock when only
  one had been used — and an order with two items returned the shared box twice.

### Changed
- **"Max theoretical" is now "Max from free stock"** in both BOM tables, and both count only
  material that isn't already reserved against an order. The build BOM previously counted all
  stock on hand, which read higher than what you could actually build today.
- **Cost of goods is now split into Materials and Kitting** on the order page, instead of
  one combined figure. A line's Cost is the materials to make it; packaging is shown once
  for the order, because that is how it is bought and used. The order's Kitting section
  now shows what each material costs and what the whole order's packaging comes to.
- **Product and variant margins now include packaging**, so they agree with the net profit
  shown on orders. Margins will read slightly lower than before — the packaging was always
  being paid for, it just wasn't counted here.
- **"Packaging" on the order page is now called "Kitting"**, matching the name used
  everywhere else.

### Notes
- Packaging cost is now frozen when an order ships, so a past order's profit no longer
  drifts as you re-buy boxes at new prices. Orders shipped before this update are valued
  at today's material cost, since their historical cost isn't recoverable.

## [0.5.0] - 2026-08-04

### Added
- Products list now has a **Stores** column showing a colour-coded badge per connected
  marketplace, so it's glanceable which stores each product is listed on.
- The menu bar now shows how long ago your stores last synced, with an alert badge when
  a sync failed or when stock updates aren't reaching a marketplace.
- Testing a store sync now flags any listing whose quantity has drifted from StockSmith's,
  with a **Push corrections** button to set the marketplace back to StockSmith's numbers.
  Testing itself stays read-only — nothing is pushed until you click.
- **Bulk-edit BOM overrides** on the Variants tab corrects a BOM line across every variant
  sharing an attribute value (e.g. every "Large"), instead of editing each one by hand. It
  previews exactly what would change before anything is written.

### Fixed
- Generating variants with conflicting BOM rules now explains the conflict and names the
  attribute value responsible, instead of failing with "Internal server error".
- Editing a variant's BOM now pushes the new stock figure to your marketplaces. Previously
  the corrected number stayed local until some other stock change happened to trigger a push.
- The **eBay variation** column on the Platform Sync tab is no longer always blank — it now
  shows each SKU's variation (e.g. "Model: Button Dual") in the same format as Etsy's.
- eBay listing status is now read from the actual listing rather than assumed active, so a
  listing that's ended, inactive or not yet published is reported as such. A sold-out
  listing still counts as active, since eBay keeps it live at quantity 0.
- Transient eBay server errors (`errorId 25001`, "Dependent service failure") are now
  retried automatically instead of failing immediately — this most often showed up when
  migrating a listing with **Migrate & link**.
- Products whose eBay listing has no title no longer render a blank cell on the Platform
  Sync tab; they show the same "—" placeholder as any other missing value.
- Platform Sync tables for Etsy and eBay now line up column-for-column regardless of how
  long either listing title is.

## [0.4.2] - 2026-08-03

### Fixed
- Migrating a multi-variation eBay listing no longer times out partway through.

## [0.4.1] - 2026-08-02

### Fixed
- The eBay reconnect banner could get stuck on screen with no way to clear it.

## [0.4.0] - 2026-08-01

### Added
- Listing adoption: link existing eBay listings that were never migrated to the Inventory
  API, and Etsy listings that aren't linked to a StockSmith product yet.

## [0.3.5] - 2026-07-31

### Added
- Materials now show a Weeks-of-Supply forecast in place of the old static reorder
  threshold.

## [0.3.4] - 2026-07-30

### Changed
- The auto-created shipping label was replaced with a configurable default kitting BOM.

## [0.3.3] - 2026-07-29

### Added
- Builds, adjustments and order fulfilment are now unified into a single Stock history.

### Changed
- Order-line COGS is snapshotted at first allocation and costed by shipped quantity.
- New products automatically get the default shipping label on their kitting BOM.
- Packaging kitting defaults to qty 1 for multi-unit orders.

## [0.3.2] - 2026-07-28

### Fixed
- Marketplace orders are only imported once payment has settled.
- SQLite foreign-key enforcement is on, so deleting an order cascades correctly.

## [0.3.1] - 2026-07-27

### Added
- Delete-order and deactivate-product buttons.

### Fixed
- Dashboard boot race and Orders connection-pool exhaustion.
- Orders and Products lists are paginated, with an index on order placement date.
