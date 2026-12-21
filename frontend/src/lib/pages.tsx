// Pages whose code is loaded on demand.
import React, { lazy, useState } from 'react';

/**
 * A page that renders at once when its code is already here. React.lazy alone would still show the loading placeholder
 * first, and React keeps a placeholder on screen for at least 300 ms.
 */
export function onDemand<P extends object>(load: () => Promise<React.ComponentType<P>>): React.FC<P> & { preload: () => Promise<unknown> } {
  let ready: React.ComponentType<P> | undefined;
  const fetchPage = () => load().then((page) => { ready = page; return { default: page }; });
  const Waiting = lazy(fetchPage) as unknown as React.ComponentType<P>;
  const Page: React.FC<P> = (props) => {
    const [Chosen] = useState(() => ready ?? Waiting);                 // fixed at mount, so that the page keeps its state
    return <Chosen {...props} />;
  };
  return Object.assign(Page, { preload: () => (ready ? Promise.resolve() : fetchPage()) });
}
