import { useState } from "react";
import type { PickLine } from "../../api/pickRuns";
import { lineQty } from "../../lib/pickList";

/** "Not all there?": how many were found, so the rest can be looked for elsewhere. */
export function ShortPick({
  line,
  busy,
  large = false,
  onConfirm,
}: {
  line: PickLine;
  busy: boolean;
  large?: boolean;
  onConfirm: (found: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [found, setFound] = useState("");
  const size = large ? "min-h-11 text-sm" : "py-1 text-xs";

  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)} className={`${size} text-blue-700 hover:underline`}>
        Not all there?
      </button>
    );
  }
  const valid = found !== "" && Number(found) >= 0 && Number(found) <= Number(line.qty);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (!valid) return;
        onConfirm(found);
        setOpen(false);
        setFound("");
      }}
      className="flex items-center justify-end gap-2"
    >
      <label className={`flex items-center gap-2 ${size}`}>
        Found
        <input
          autoFocus
          inputMode="decimal"
          value={found}
          onChange={(e) => setFound(e.target.value)}
          aria-label={`How many ${line.name} did you find?`}
          className={`w-16 rounded border border-slate-300 px-2 ${size}`}
        />
        of {lineQty(line)}
      </label>
      <button type="submit" disabled={!valid || busy} className={`${size} rounded-md bg-slate-900 px-3 text-white`}>
        OK
      </button>
      <button type="button" onClick={() => setOpen(false)} className={`${size} text-slate-600`}>
        Cancel
      </button>
    </form>
  );
}
