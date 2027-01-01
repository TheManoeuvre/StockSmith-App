import type { ReactNode } from "react";
import type { PackLine } from "../../api/packing";

/** Lines to tick off as they go in the parcel. The ticks are a memory aid and aren't saved. */
export function PackLines({
  lines,
  personalisation,
  touch = false,
}: {
  lines: PackLine[];
  personalisation: (text: string) => ReactNode;
  touch?: boolean;
}) {
  return (
    <ul className="flex flex-col gap-1.5">
      {lines.map((line) => (
        <li key={line.id} className="rounded-xl border border-slate-200 bg-white">
          <label className={`flex cursor-pointer items-center gap-3 px-3 ${touch ? "min-h-16 py-3" : "py-2"}`}>
            <input type="checkbox" className={touch ? "h-7 w-7 flex-none" : "h-4 w-4 flex-none"} />
            <span className="min-w-0 flex-1">
              <span className={`block font-semibold ${touch ? "text-[15px]" : "text-[13px]"}`}>{line.name}</span>
              {line.sku && <span className="block text-xs text-slate-600">SKU {line.sku}</span>}
              {line.personalisation && (
                <span className="block text-xs font-semibold text-violet-700">
                  {personalisation(line.personalisation)}
                </span>
              )}
            </span>
            <span
              className={`font-extrabold tabular-nums ${touch ? "text-2xl" : "text-lg"} ${line.qty > 1 ? "rounded bg-slate-900 px-2 text-white" : ""}`}
            >
              ×{line.qty}
            </span>
          </label>
        </li>
      ))}
    </ul>
  );
}
