import React from 'react';
import { AlertTriangle } from 'lucide-react';

interface FirstStopNoticeProps {
  /** `firstStops(snapshot).problems`: nothing is rendered when it is empty. */
  problems: string[];
  className?: string;
}

/**
 * Shown wherever first-stop figures are displayed when the snapshot's first-stop data failed a
 * consistency check or holds a count that cannot be read. The affected figures then read "unknown";
 * this notice says why, so that an inconsistent snapshot is never shown as plain numbers.
 */
export const FirstStopNotice: React.FC<FirstStopNoticeProps> = ({ problems, className = '' }) => {
  if (problems.length === 0) return null;
  return (
    <div role="alert" className={`p-4 bg-danger-tint/30 border border-danger-line/50 rounded-xl flex items-start gap-3 text-sm ${className}`}>
      <AlertTriangle size={18} strokeWidth={1.75} className="text-danger-ink flex-shrink-0 mt-0.5" aria-hidden="true" />
      <div className="flex-1 min-w-0">
        <span className="font-semibold text-danger-ink block">Data inconsistency in the evidence snapshot: first-stop counts</span>
        <p className="text-text-2 mt-1 leading-relaxed">
          The first-stop counts of this snapshot did not pass a consistency check, so the figures that depend on them read
          "unknown". No value was substituted.
        </p>
        <ul className="list-disc list-inside mt-1.5 text-text-2 space-y-0.5">
          {problems.map((p) => (
            <li key={p} className="break-words">
              {p}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
};
