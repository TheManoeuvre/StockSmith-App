import type { BuildTarget } from "../api/orders";
import type { OrderLine } from "../api/types";
import { decodeHtmlEntities } from "./personalization";

/** A line generic stock never fills: it needs a unit built or personalised for it. */
export function needsCustomUnit(line: Pick<OrderLine, "personalisation" | "personalised">): boolean {
  return line.personalisation === "required" || (line.personalisation === "optional" && line.personalised);
}

const CHANNELS: Record<string, string> = { etsy: "Etsy", ebay: "eBay", square: "Square" };

/** One order in a "Build for" or "Move to" list: platform, order number, buyer text, qty. */
export function buildTargetLabel(t: BuildTarget): string {
  const channel = t.platform ?? t.manual_channel;
  const who = `${channel ? (CHANNELS[channel] ?? channel) : "Manual"} #${t.external_order_id ?? t.order_id}`;
  const text = t.variation_text
    ? ` · ${decodeHtmlEntities(t.variation_text).replace(/https?:\/\/[^\s;]+/g, "file")}`
    : "";
  return `${who}${text} · ${t.shortfall} to make`;
}
