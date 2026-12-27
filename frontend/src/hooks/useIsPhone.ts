import { useEffect, useState } from "react";

// Narrower than any tablet: the full tables work from about 640px up.
const QUERY = "(max-width: 639px)";

/** Whether the window is phone-sized. False where the browser can't say (tests). */
export function useIsPhone(): boolean {
  const [isPhone, setIsPhone] = useState(() => window.matchMedia?.(QUERY).matches ?? false);
  useEffect(() => {
    const media = window.matchMedia?.(QUERY);
    if (!media) return;
    const onChange = () => setIsPhone(media.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);
  return isPhone;
}
