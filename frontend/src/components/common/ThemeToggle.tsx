import React, { useEffect, useState } from 'react';
import { Moon, Sun } from 'lucide-react';

type Theme = 'light' | 'dark';
const STORAGE_KEY = 'theme';

function readStored(): Theme | null {
  try {
    const v = localStorage.getItem(STORAGE_KEY);
    return v === 'light' || v === 'dark' ? v : null;
  } catch {
    return null;
  }
}

/** AutoImmune's identity is dark; light is only ever the visitor's own choice. */
const DEFAULT_THEME: Theme = 'dark';

function currentTheme(): Theme {
  return document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
}

/** The theme currently applied to <html>, kept in sync with the toggle (for components that need it in JS). */
export function useResolvedTheme(): Theme {
  const [theme, setTheme] = useState<Theme>(currentTheme);
  useEffect(() => {
    const mo = new MutationObserver(() => setTheme(currentTheme()));
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    return () => mo.disconnect();
  }, []);
  return theme;
}

/**
 * Light/dark switch. public/theme.js sets data-theme before first paint (dark unless the visitor chose light);
 * this keeps it in sync and saves an explicit choice.
 */
export const ThemeToggle: React.FC = () => {
  const [theme, setTheme] = useState<Theme>(currentTheme);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  // Keep every toggle on the page (and other tabs) in step.
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === STORAGE_KEY) setTheme(readStored() ?? DEFAULT_THEME);
    };
    const onLocal = () => setTheme(currentTheme());
    window.addEventListener('storage', onStorage);
    window.addEventListener('themechange', onLocal);
    return () => {
      window.removeEventListener('storage', onStorage);
      window.removeEventListener('themechange', onLocal);
    };
  }, []);

  const toggle = () => {
    const next: Theme = theme === 'dark' ? 'light' : 'dark';
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch {
      /* storage unavailable: the choice lasts for this page view only */
    }
    document.documentElement.setAttribute('data-theme', next);
    setTheme(next);
    window.dispatchEvent(new Event('themechange'));
  };

  const isDark = theme === 'dark';
  const label = isDark ? 'Switch to light theme' : 'Switch to dark theme';

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={label}
      title={label}
      className="h-11 w-11 lg:h-9 lg:w-9 rounded-lg flex items-center justify-center text-text-2 hover:text-text hover:bg-surface-2 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
    >
      {isDark ? <Sun size={16} strokeWidth={1.75} aria-hidden="true" /> : <Moon size={16} strokeWidth={1.75} aria-hidden="true" />}
    </button>
  );
};
