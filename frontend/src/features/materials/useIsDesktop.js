import { useSyncExternalStore } from "react";

// Same breakpoint as the app's sidebar (Tailwind `lg`): below it the phone
// layout and bottom navigation are used.
const QUERY = "(min-width: 1024px)";

function subscribe(onChange) {
  const media = window.matchMedia?.(QUERY);
  media?.addEventListener?.("change", onChange);
  return () => media?.removeEventListener?.("change", onChange);
}

export function useIsDesktop() {
  return useSyncExternalStore(subscribe, () => Boolean(window.matchMedia?.(QUERY).matches), () => false);
}
