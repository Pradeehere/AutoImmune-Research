// Minimal browser globals so that page components can be rendered to static HTML in Node.
// Only what the components read while rendering (not in effects) is provided; nothing here
// is used by the application bundle.
const g = globalThis as Record<string, unknown>;

if (typeof g.window === 'undefined') {
  const mediaQuery = () => ({
    matches: false,
    media: '',
    addEventListener() {},
    removeEventListener() {},
    addListener() {},
    removeListener() {},
  });
  g.window = globalThis;
  g.location = new URL('http://localhost/console');
  g.matchMedia = mediaQuery;
  g.history = { state: null, replaceState() {}, pushState() {} };
  g.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
  // Animation libraries probe the DOM when they load; an inert element is enough for that.
  const element = (): Record<string, unknown> => ({
    style: {},
    setAttribute() {},
    getAttribute: () => null,
    appendChild() {},
    removeChild() {},
    addEventListener() {},
    removeEventListener() {},
    getBoundingClientRect: () => ({ top: 0, left: 0, width: 0, height: 0, right: 0, bottom: 0 }),
    getContext: () => null,
    children: [],
    childNodes: [],
  });
  const root = { ...element(), getAttribute: () => 'light' };
  g.document = {
    documentElement: root,
    body: element(),
    head: element(),
    createElement: element,
    createElementNS: element,
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {},
    removeEventListener() {},
    readyState: 'complete',
  };
  g.getComputedStyle = () => ({ getPropertyValue: () => '' });
  // React and some components check node types with instanceof.
  g.SVGElement = class SVGElement {};
  g.HTMLElement = class HTMLElement {};
  g.Element = class Element {};
  g.requestAnimationFrame = (cb: (t: number) => void) => setTimeout(() => cb(0), 0);
  g.cancelAnimationFrame = (id: ReturnType<typeof setTimeout>) => clearTimeout(id);
  g.innerWidth = 1366;
  g.innerHeight = 900;
  g.addEventListener = () => {};
  g.removeEventListener = () => {};
}

export {};
