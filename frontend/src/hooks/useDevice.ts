import { useEffect, useState } from "react";
import { isDesktopApp } from "../lib/tauri";

// Narrow (a phone held upright) or short and touch-driven (the same phone on its side).
const PHONE = "(max-width: 639px), (max-height: 500px) and (pointer: coarse)";
const TOUCH = "(pointer: coarse)";
// Room for a side panel: an iPad mini on its side is 1133 wide, upright 744.
const WIDE = "(min-width: 1000px)";

export interface Device {
  /** "desktop" is the full app: the desktop window, or a browser with a mouse. */
  kind: "phone" | "tablet" | "desktop";
  /** A tablet with room for a side panel. */
  wide: boolean;
}

function matches(query: string): boolean {
  // False where the browser can't say (tests).
  return window.matchMedia?.(query).matches ?? false;
}

function read(): Device {
  const phone = matches(PHONE);
  if ((!phone && !matches(TOUCH)) || isDesktopApp()) return { kind: "desktop", wide: false };
  if (phone) return { kind: "phone", wide: false };
  return { kind: "tablet", wide: matches(WIDE) };
}

/** Which layout to show. The desktop window keeps its sidebar however small it is made. */
export function useDevice(): Device {
  const [device, setDevice] = useState<Device>(() => (typeof window.matchMedia === "function" ? read() : { kind: "desktop", wide: false }));
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const media = [PHONE, TOUCH, WIDE].map((q) => window.matchMedia(q));
    const onChange = () => setDevice(read());
    media.forEach((m) => m.addEventListener("change", onChange));
    return () => media.forEach((m) => m.removeEventListener("change", onChange));
  }, []);
  return device;
}
