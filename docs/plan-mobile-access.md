# StockSmith — Phone and tablet access on the home network (research spike)

## Question

Can a phone or tablet on the same network use StockSmith, for jobs like checking open orders,
doing a stock take and checking stock levels, with features added as we go?

## Answer

Yes, and cheaply. **Have the desktop app's backend serve the existing web UI to the local
network**, and open it in the phone's browser. No app store, no second codebase, no cloud.
The PC stays the only place data lives, and has to be on.

This reopens `plan-stock-take.md` flag 1, which ruled out responsive work because no second
device could reach the app. This spike is how one could.

## What was tested

The current web build, served by the current backend on one port, with sample data, in
Chromium at iPhone 13 and 820px tablet sizes. Loopback only: **not tested** on a real device,
real Wi-Fi, iOS Safari, or behind Windows Firewall. No app code was changed.

| Screen | Tablet | Phone |
|---|---|---|
| Orders list | Good | Readable, but columns are cut off to the right |
| Materials list | Good | Same; "On hand" is barely visible |
| Stock take list | Good | Good |
| Count sheet | **Good, usable now** | Poor: the "Counted" box fits, but rows are very tall, and the footer's "Save counts" is cut off |
| Dashboard | Not reviewed | Mostly fine, some overflow |

No page errors on the pages loaded. Saving data from a second device was not exercised.

## What is already in place

- The UI already runs in a plain browser (`lib/tauri.ts`, `api/client.ts` fall back).
- Every `/api/v1` data route checks the shared password, apart from the marketplace OAuth
  callback.
- Restore is already refused from any device but the PC (`require_host`).
- Stock take drafts are saved on the server, so a count can move between devices.
- The app already stays running in the tray.

## What needs building

1. **Serve the UI from the backend.** Bundle the web build into the packaged backend.
2. **An opt-in "Allow access from my network" setting**, off by default. Today the backend
   binds `127.0.0.1` only (`backend/app/__main__.py`). Needs a restart to apply.
3. **Pairing.** Settings shows a QR code holding the address and password, so nobody types
   either on a phone.
4. **Lock down before opening up** (see below).
5. **Phone layout**, one screen at a time: navigation, then count sheet, stock levels, orders.

## Risks

| Risk | Handling |
|---|---|
| `/bootstrap-info` hands out the password with no login, once. On a network, another device could get there first | Restrict to the PC itself. **Must ship with item 2** |
| Traffic is plain HTTP, so someone on the same Wi-Fi could read the password | Accept for a trusted home network and say so in the setting; Tailscale for HTTPS |
| A lost phone keeps access. There is no "change password" or per-device sign-out that this spike found | Add "disconnect all devices" with pairing |
| API docs pages (`/docs`, `/openapi.json`) are open | Turn off in the packaged app |
| Windows Firewall may block it, especially on a network marked Public | Help page; test on the real PC |
| The PC's address can change | Show the current address in Settings; suggest a DHCP reservation |
| PC asleep means no access | Already covered in README's always-on advice |

## What won't work in the browser

- Uploading photos and files (uses the desktop file picker). A phone file input would fix
  this, and could use the camera.
- Live camera barcode scanning needs HTTPS.
- Desktop-only settings (updates, start with Windows) don't apply.

## Options not recommended

- **Native iOS/Android app** (Tauri mobile): store accounts, signing and a second release
  train, for little gain at this stage.
- **Hosted cloud backend**: see `plan-always-on-sync.md` option D.
- **Tailscale only**: gives reach and HTTPS but still needs items 1 and 5. A good later
  add-on for access away from home.

## Decisions (2026-12-27)

- Primary screen: iPhone 13 Pro (390 × 844).
- Stock take first.
- Home Wi-Fi only. No Tailscale or HTTPS for now.
- One user. The shared password is enough; no accounts.

## Build order

| Slice | Contents | Size | You can then |
|---|---|---|---|
| 1 | Items 1–4 | Medium | Open StockSmith on your iPhone |
| 2 | Phone count screen (and the navigation it needs) | Medium | Do a stock take walking the shelves |
| 3 | Phone stock levels | Small | Check inventory |
| 4 | Phone order list and detail | Medium | Review and pick open orders |

### Notes for slice 2

- Save each count as it is entered (`PATCH /stock-takes/{id}/lines/{line_id}` exists). Today
  counts are only stored on "Save counts", and a locked phone may drop the page.
- The desktop "Save counts" sends every line, so a sheet left open on the PC could overwrite
  phone counts. Change it to send only the lines edited there.

## Progress

- ✅ Slice 1 (2026-12-27): built. Not yet tried on a real PC and iPhone.
- ✅ StockSmith Dev edition (2026-12-27): test builds install beside the real app, cut off from
  stores, so later slices can be tried on a copy of real data.
- ✅ Slice 1 confirmed on a real PC and iPhone (2026-12-27).
- ✅ Slice 2: phone count screen, saving each count as typed; the desktop sheet now saves only
  the lines edited there.
- ✅ Phone home screen (2026-12-27): phones see only phone-designed screens (stock take so far).
  Add later screens to `components/phone/PhoneShell.tsx`.
- ✅ Tablet layout and suggested stock takes (2026-12-27). Tablets now mirror the phone's screens,
  with extras the space allows (`hooks/useDevice.ts` decides which layout).

- ✅ Phone materials (slice 3): what to reorder, view only, with a link to the supplier. Tablets use
  the same screen, centred.

- ✅ Phone purchases: open orders, and receiving a delivery with a confirm step. Camera scanning is
  to be investigated (#369).

## Onboarding and docs impact (when built)

New setting (off by default, no seed needed), a help page for connecting a device, and an
optional onboarding step. Update README's "Known limitation" and `plan-stock-take.md` flag 1.
