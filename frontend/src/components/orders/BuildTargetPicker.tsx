import type { BuildTarget } from "../../api/orders";
import { buildTargetLabel } from "../../lib/personalisation";
import { PersonalisationText } from "./PersonalisationText";

/** One order to choose, as a list rather than a dropdown so buyers' pictures can be seen. */
export function BuildTargetPicker({
  label,
  targets,
  value,
  onChange,
  noneLabel,
  emptyText,
}: {
  label: string;
  targets: BuildTarget[];
  value: number | "";
  onChange: (lineId: number | "") => void;
  /** Offers "no order" as a choice, with this wording. */
  noneLabel?: string;
  emptyText?: string;
}) {
  const option = (lineId: number | "", content: React.ReactNode) => (
    <label key={lineId} className="flex cursor-pointer items-center gap-2 px-2 py-1.5 hover:bg-slate-50">
      <input type="radio" name={label} checked={value === lineId} onChange={() => onChange(lineId)} />
      {content}
    </label>
  );
  return (
    <fieldset className="flex w-full flex-col gap-1">
      <legend className="text-sm">{label}</legend>
      <div className="max-h-56 divide-y divide-slate-100 overflow-y-auto rounded border border-slate-300 text-sm">
        {noneLabel && option("", <span>{noneLabel}</span>)}
        {targets.map((t) =>
          option(
            t.line_id,
            <span className="flex flex-col gap-0.5">
              <span>{buildTargetLabel(t)}</span>
              {t.variation_text && (
                <span className="text-xs text-slate-500">
                  <PersonalisationText text={t.variation_text} linked={false} />
                </span>
              )}
            </span>,
          ),
        )}
        {targets.length === 0 && emptyText && <p className="px-2 py-1.5 text-slate-500">{emptyText}</p>}
      </div>
    </fieldset>
  );
}
