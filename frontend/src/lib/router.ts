import { useSyncExternalStore } from "react";

const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
window.addEventListener("popstate", emit);

export function go(to: string) {
  history.pushState(null, "", to);
  emit();
  document.querySelector("main")?.scrollTo(0, 0);
}
/** Change the query string without adding a step to the Back button. */
export function replace(to: string) {
  history.replaceState(null, "", to);
  emit();
}
export function useLocation() {
  const href = useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, () => location.pathname + location.search);
  const url = new URL(href, location.origin);
  return { path: url.pathname, params: url.searchParams };
}
