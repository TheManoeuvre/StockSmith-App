import type { PickLine, PickRun } from "../api/pickRuns";
import type { MaterialUnit } from "../api/types";
import { roundQty } from "./format";
import { pathLabel } from "./locations";
import { decodeHtmlEntities } from "./personalization";

export const NO_LOCATION = "No location recorded";

export interface PickGroup {
  title: string;
  lines: PickLine[];
}

/** The lines to walk to, under their places. The server has already put them in walk order. */
export function pickGroups(run: PickRun): PickGroup[] {
  const groups: PickGroup[] = [];
  for (const line of run.lines) {
    if (line.state === "already") continue;
    const title = line.location_path ? pathLabel(line.location_path) : NO_LOCATION;
    const last = groups[groups.length - 1];
    if (last && last.title === title) last.lines.push(line);
    else groups.push({ title, lines: [line] });
  }
  return groups;
}

export function pickProgress(run: PickRun): { done: number; total: number } {
  const walk = run.lines.filter((l) => l.state !== "already");
  return { done: walk.filter((l) => l.state === "picked").length, total: walk.length };
}

export function orderShares(line: PickLine): string {
  return line.orders.map((o) => `#${o.ref} ×${roundQty(o.qty, line.unit as MaterialUnit)}`).join(", ");
}

/** One row of the "Already in Awaiting Orders" note. */
export function alreadyText(line: PickLine): string {
  const buyer = line.note ? `: “${decodeHtmlEntities(line.note)}”` : "";
  return `${line.name} ×${roundQty(line.qty, line.unit as MaterialUnit)} for ${line.orders.map((o) => `#${o.ref}`).join(", ")}${buyer}`;
}

export function lineKind(line: PickLine): string {
  return [line.sku, line.material_id != null ? "Packaging" : "Product"].filter(Boolean).join(" · ");
}

export function lineQty(line: PickLine, value: string | number = line.qty): string {
  return roundQty(value, line.unit as MaterialUnit);
}
