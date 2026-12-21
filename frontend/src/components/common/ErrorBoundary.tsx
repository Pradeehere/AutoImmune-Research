import React from 'react';
import { AlertCircle, RotateCcw } from 'lucide-react';

interface ErrorBoundaryProps {
  children: React.ReactNode;
  /** What failed, in plain words ("This page", "The console"). */
  label?: string;
  /** Changing this value clears a caught error (e.g. the active page). */
  resetKey?: unknown;
  /**
   * Rendered instead of the error block when the children cannot render. For chrome that must stay
   * usable (the navigation bar): the fallback is the same control without the data it could not read.
   */
  fallback?: (error: Error) => React.ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
}

/**
 * Catches a render error (for example a snapshot field of an unexpected shape) and shows what
 * failed instead of a blank page. It never substitutes data.
 */
export class ErrorBoundary extends React.Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error('Render error caught by ErrorBoundary:', error, info.componentStack);
  }

  componentDidUpdate(prev: ErrorBoundaryProps) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    if (this.props.fallback) return this.props.fallback(error);
    // A page's code is a separate download; after a failed one only a reload fetches it again.
    const download = /dynamically imported module|importing a module script|unable to preload/i.test(String(error?.message));
    return (
      <div role="alert" className="min-h-[50dvh] flex-1 bg-page flex flex-col items-center justify-center p-6 text-sm">
        <div className="max-w-lg p-6 bg-surface border border-danger-line/40 rounded flex flex-col gap-4">
          <div className="flex items-center gap-2 text-danger-ink font-semibold text-base">
            <AlertCircle size={18} aria-hidden="true" />
            <span>{this.props.label ?? 'This page'} could not be displayed</span>
          </div>
          <p className="text-text-2 leading-relaxed">
            {download
              ? 'The code of this page could not be downloaded. The connection may be down, or the site was updated since you opened it.'
              : 'Rendering failed, most likely because the data has a field of an unexpected shape. No value was substituted. Other pages may still work.'}
          </p>
          <code className="text-sm text-text-3 font-mono bg-surface-2 p-2.5 rounded break-all">{String(error.message || error)}</code>
          <button
            type="button"
            onClick={() => (download ? window.location.reload() : this.setState({ error: null }))}
            className="self-start min-h-11 px-4 bg-action text-on-action rounded text-sm font-medium hover:bg-action-hover transition-colors flex items-center gap-2"
          >
            <RotateCcw size={14} aria-hidden="true" />
            <span>Try again</span>
          </button>
        </div>
      </div>
    );
  }
}
