import { useEffect, useState } from "react";
import { isDesktopApp } from "../lib/tauri";

// Narrow (a phone held upright) or short and touch-driven (the same phone on its side).
const QUERY = "(max-width: 639px), (max-height: 500px) and (pointer: coarse)";

/**
 * Whether to show the phone layout. Only ever in a browser: the desktop window keeps its sidebar
 * however small it is made. False where the browser can't say (tests).
 */
export function useIsPhone(): boolean {
  const [matches, setMatches] = useState(() => window.matchMedia?.(QUERY).matches ?? false);
  useEffect(() => {
    const media = window.matchMedia?.(QUERY);
    if (!media) return;
    const onChange = () => setMatches(media.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);
  return matches && !isDesktopApp();
}
