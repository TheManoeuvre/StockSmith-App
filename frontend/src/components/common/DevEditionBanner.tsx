import { useEffect } from "react";

/**
 * Marks "StockSmith Dev" so it can't be mistaken for the real app: a banner, and an orange frame
 * with a "DEV" tab drawn above everything else, because slide-over panels and dialogs cover the
 * banner. The frame never takes clicks.
 */
export function DevEditionMarkers() {
  useEffect(() => {
    document.title = "StockSmith Dev";
  }, []);
  return (
    <div aria-hidden="true" className="pointer-events-none fixed inset-0 z-[1000] border-4 border-orange-500">
      <span className="absolute right-20 top-0 rounded-b-md bg-orange-500 px-3 pb-0.5 text-[11px] font-bold tracking-widest text-white">
        DEV
      </span>
    </div>
  );
}

export function DevEditionBanner() {
  return (
    <div role="status" className="border-b border-orange-300 bg-orange-100 px-6 pb-2 pt-5 text-sm text-orange-900">
      <strong>StockSmith Dev:</strong> a test copy. Stores are disconnected, so nothing here reaches your shops.
    </div>
  );
}
