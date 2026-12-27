import type { LineItemInfo, StockTakeLine } from "../../api/types";
import { useAssetUrl } from "../../hooks/useAssetUrl";
import { useMaterialImageUrl } from "../../hooks/useMaterialImageUrl";
import { displayQty, roundQty, wholeNumberStepFor } from "../../lib/format";

const KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "⌫"];

/**
 * The landscape tablet's side panel: what the selected item is, and a number pad, so the
 * system keyboard never has to cover the list.
 */
export function ItemPanel({
  line,
  info,
  onKey,
  onMatch,
  onNext,
}: {
  line: StockTakeLine | undefined;
  info: LineItemInfo | undefined;
  onKey: (key: string) => void;
  onMatch: () => void;
  onNext: () => void;
}) {
  const materialImage = useMaterialImageUrl(
    info?.material_image_at ? (line?.material_id ?? null) : null,
    info?.material_image_at ?? null,
  );
  const productImage = useAssetUrl(info?.product_asset_id ?? null);
  const image = materialImage ?? productImage;
  const wholeOnly = line ? wholeNumberStepFor(line.unit) === "1" : false;

  return (
    <aside aria-label="Selected item" className="flex w-80 flex-none flex-col gap-3 overflow-y-auto border-l border-slate-200 bg-slate-50 p-3">
      {line ? (
        <>
          <div className="flex gap-3">
            {image && <img src={image} alt="" className="h-[72px] w-[72px] flex-none rounded-lg object-cover" />}
            <div className="min-w-0">
              <p className="font-semibold leading-snug">{line.name}</p>
              <p className="text-[13px] text-slate-500">
                Expected {roundQty(line.expected_qty, line.unit)} {line.unit}
              </p>
            </div>
          </div>
          <dl className="text-[13px]">
            <Fact label="Kept in" value={info?.kept_in ?? "No location"} />
            <Fact
              label="Last counted"
              value={info?.last_counted_at ? new Date(info.last_counted_at).toLocaleDateString() : "Never"}
            />
            {info?.weekly_use != null && (
              <Fact label="Used per week" value={`about ${displayQty(Math.round(Number(info.weekly_use)))} ${line.unit}`} />
            )}
          </dl>
        </>
      ) : (
        <p className="text-sm text-slate-500">Tap an item to count it.</p>
      )}
      {/* preventDefault keeps the list's box focused while the pad is used. */}
      <div className="mt-auto grid grid-cols-3 gap-2" onPointerDown={(e) => e.preventDefault()}>
        {KEYS.map((key) => (
          <button
            key={key}
            type="button"
            aria-label={key === "⌫" ? "Delete" : key === "." ? "Decimal point" : key}
            disabled={!line || (key === "." && wholeOnly)}
            onClick={() => onKey(key)}
            className="h-[52px] rounded-lg border border-slate-300 bg-white text-xl active:bg-slate-200 disabled:opacity-35"
          >
            {key}
          </button>
        ))}
      </div>
      <div className="grid grid-cols-2 gap-2" onPointerDown={(e) => e.preventDefault()}>
        <button
          type="button"
          disabled={!line}
          onClick={onMatch}
          className="h-[52px] rounded-lg border-2 border-green-600 bg-green-50 px-1 text-[13px] font-semibold leading-tight text-green-800 disabled:opacity-35"
        >
          ✓ Same as expected
        </button>
        <button
          type="button"
          disabled={!line}
          onClick={onNext}
          className="h-[52px] rounded-lg bg-slate-900 font-semibold text-white disabled:opacity-35"
        >
          Next ›
        </button>
      </div>
    </aside>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-3 border-b border-slate-200 py-1.5">
      <dt className="flex-none text-slate-500">{label}</dt>
      <dd className="text-right">{value}</dd>
    </div>
  );
}
