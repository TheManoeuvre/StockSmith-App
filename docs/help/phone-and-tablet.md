# Using StockSmith on a phone or tablet

You can open StockSmith in the browser on a phone or tablet while it keeps running on your
computer. Your data stays on the computer.

Phones and tablets show a simple home screen with only the jobs designed for touch:
[picking orders](picking.md), [counting stock](#count-stock-on-your-phone),
[receiving deliveries](#receive-a-delivery) and [checking what to reorder](#check-what-to-reorder). The full app stays on your computer (and in a browser
you use with a mouse).

## Before you start

- The computer must be switched on, awake, and running StockSmith (the tray is enough).
- Both devices must be on the same network, such as your home Wi-Fi.
- Only use this on a network you trust. The connection is not encrypted, so someone else on the
  same network could read your password.

## Connect a device

1. On the computer, open **Settings**, then **Connection**.
2. Turn on **Allow access from my network**, then click **Restart now**.
3. If Windows Firewall asks, allow StockSmith on **private** networks.
4. Open the camera on your phone or tablet, point it at the code, and tap the link.

The code contains your password, so don't share a picture of it.

## Add StockSmith to your home screen

Connect the device first, then, with StockSmith open:

- **iPhone or iPad:** in Safari, tap **Share**, then **Add to Home Screen**.
- **Android:** in Chrome, open the menu, then tap **Add to Home screen**.

On an iPhone or iPad, if **Open as Web App** is on, the icon opens without Safari's toolbars but
starts unconnected, because it doesn't share Safari's saved settings. Connect it once:

1. In Safari, open StockSmith and tap **Copy connection link** at the bottom of the home screen.
2. Open StockSmith from your home screen icon.
3. Paste the link into the box and tap **Connect**.

The link contains your password, so don't share it. If you'd rather not do this, turn **Open as Web
App** off when adding the icon, and it opens in Safari, already connected.

## Count stock on your phone

1. Start a stock take: on the computer, open **Stock Take** and click **Start stock take**, or use a
   [suggested one](#suggested-stock-takes) from your phone.
2. On your phone, tap the stock take on the home screen.
3. Walk the shelves. Type what you find in the box beside each item. **Expected** is what
   StockSmith thinks is there.
4. When everything is counted, the top of the screen turns green.
5. Back on the computer, click **Review and approve**. Nothing changes your stock until then.

A **✓** and green box mean your count matches. An amber box with **▲** or **▼** shows how many more or
fewer you found than expected.

Each count saves as you type, so you can lock your phone or stop halfway and carry on later.
A box left empty means "not counted" and leaves that item alone; type **0** if there's none.
If a count shows **Not saved**, check your Wi-Fi and tap **Try again**.

Use **Not counted** to see what's left, and **Differences** to check anything that didn't match.

## Check what to reorder

Tap **Materials** on the home screen. You can look, but not change anything.

**To reorder** groups materials, most urgent first:

- **Order now**: running out, or out of stock.
- **Order soon**: getting low.
- **Already on order**: low on the shelf, with more on the way.

The label on the right is how many weeks your stock will last. A material without enough sales
history shows **Below level** instead, and is only listed once it drops to its reorder level.

Anything at or below its reorder level is listed, even if the stock would last a long time. If that
happens, lower its reorder level on the computer.

Use **Search**, the category list, or **All** to find anything else. Tap a material for its stock,
reorder level and supplier. Tap the supplier card to open the material's product page, or the
supplier's website if it has none. Add either address on the computer.

## Receive a delivery

Tap **Purchases** on the home screen to see orders you're still waiting for, grouped into
**Overdue**, **Due soon** (the next week), **Later** and **No date**. Search by supplier, order
number or tracking number. Add new purchases and tracking numbers on the computer.

1. Tap an order, then **Receive delivery**.
2. Choose the parcel, if the order has tracking numbers.
3. Every line starts with everything outstanding. Change anything that's different.
4. If a line is short, say whether the rest is **Still coming** (it stays on order) or **Not
   coming** (the line is closed).
5. Tap **Review delivery**, check it, then tap **Confirm delivery**. Nothing changes until then.

### Put it away

If StockSmith needs to know where something went, it asks straight after you confirm. The places
are filled in as on the computer (see [Putting away new stock](locations.md#putting-away-new-stock)).
Change any place or amount, then tap **Put away**. **Not now** leaves it Unassigned, to put away
later on the computer. Items that are kept in one place update themselves.

There are no costs to enter: each delivery takes its share of the order's cost. Do these on the
computer instead:

- **More arrived than you ordered:** change the order first.
- **Charged in full but sent short:** receive it there and close the line with the cost carried
  onto what arrived. Or choose **Still coming** on the phone and close it on the computer later.
- **Undo a delivery** or reopen a closed line.
- **Put stock away later**, if you tapped **Not now**.

## Suggested stock takes

The home screen offers a small stock take you can start there and then, to get through counting a bit
at a time. It picks:

1. **What's due**, grouped by shelf where an item is all kept in one place, otherwise by category.
2. If nothing is due, stock on **open orders** and materials **running out soonest**, leaving out
   anything counted in the last week.
3. Failing that, **whatever is due next**.

Change **How many items** (10 to start with), or tap **Suggest something else**. Items already on an
open stock take are left out, so you don't have to approve one before starting another. A red flag
reminds you when finished takes are waiting for approval and more is still due. How often items fall
due is set under **Settings**, **Stock counts**.

## Counting on a tablet

A tablet has the same screens with more on them: a list of categories down the side with your
progress, and on the home screen a summary of what's due. Turn it **sideways** and you also get:

- a **number pad**, so the keyboard never covers the list;
- details of the selected item: where it's kept, when it was last counted and how fast you use it;
- **Same as expected**, to fill in the expected figure with one tap, and **Next** to move on.

## If your device asks you to connect again

Scan the code again. This happens if the computer's network address changes, or if the browser
clears its saved data (Safari on iPhone can do this after a week without visiting).

To stop the address changing, set a "DHCP reservation" for the computer in your router's settings.

## If the page doesn't load

- Check the computer is awake and StockSmith is running.
- Check the phone is on your Wi-Fi, not mobile data or a guest network.
- In Windows, check your network is set to **Private**, and that Windows Firewall allows
  StockSmith. If you once clicked **Cancel** on the firewall question, it stays blocked until you
  change it under *Allow an app through Windows Firewall*.

## Lost a phone?

Under **Settings**, **Connection**, click **Disconnect all devices**. This changes the password, so
every phone and tablet has to scan the new code.

## What only works on the computer

Turning network access on or off, restoring a backup, updates, and adding photos or files.
