import { useCallback, useMemo, useSyncExternalStore } from 'react';

/** A small path router: every view, filter and selection lives in the URL, so it can be shared and survives a reload. */
const CHANGE = 'autoimmune:navigate';

function subscribe(listener: () => void) {
  window.addEventListener('popstate', listener);
  window.addEventListener(CHANGE, listener);
  return () => {
    window.removeEventListener('popstate', listener);
    window.removeEventListener(CHANGE, listener);
  };
}
const read = () => window.location.pathname + window.location.search;

export function navigate(to: string, { replace = false }: { replace?: boolean } = {}) {
  if (to === read()) return;
  const samePage = to.split('?')[0] === window.location.pathname;
  window.history[replace ? 'replaceState' : 'pushState'](null, '', to);
  window.dispatchEvent(new Event(CHANGE));
  if (!replace && !samePage) window.scrollTo({ top: 0, behavior: 'instant' });
}

export interface Location { path: string; query: URLSearchParams }

export function useLocation(): Location {
  const url = useSyncExternalStore(subscribe, read, () => '/');
  return useMemo(() => {
    const [path, query = ''] = url.split('?');
    return { path: path.length > 1 ? path.replace(/\/+$/, '') : path, query: new URLSearchParams(query) };
  }, [url]);
}

/** Query parameters as state. An empty value removes the parameter. push adds a history entry, for opening an item. */
export function useQuery(): [URLSearchParams, (change: Record<string, string | null | undefined>, push?: boolean) => void] {
  const { query } = useLocation();
  const update = useCallback((change: Record<string, string | null | undefined>, push = false) => {
    const next = new URLSearchParams(window.location.search);
    for (const [key, value] of Object.entries(change)) {
      if (value) next.set(key, value); else next.delete(key);
    }
    const text = next.toString();
    navigate(window.location.pathname + (text ? `?${text}` : ''), { replace: !push });
  }, []);
  return [query, update];
}

/** Props of a link that navigates without a reload; modified clicks keep the browser's behaviour. */
export function linkTo(to: string) {
  return {
    href: to,
    onClick: (event: React.MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate(to);
    },
  };
}
