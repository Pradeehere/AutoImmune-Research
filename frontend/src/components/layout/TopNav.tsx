import React, { useState } from 'react';
import {
  GitBranch,
  Terminal,
  LayoutDashboard,
  Workflow,
  FileDiff,
  FlaskConical,
  ShieldAlert,
  Timer,
  Activity,
  type LucideIcon,
} from 'lucide-react';
import { AppLiquidNav } from './AppLiquidNav';
import { SiteHeader } from './SiteHeader';
import { Dialog } from '../common/Dialog';
import { UNKNOWN, analyseCheck, gitInfo, snapshotCurrency, str } from '../../lib/evidence';
import { linkTo } from '../../lib/router';
import { consolePath, type NavTab } from '../../lib/routes';

export type { NavTab };

interface TopNavProps {
  activeTab: NavTab;
  onTabChange: (tab: NavTab) => void;
  onNavigateHome?: () => void;
  /** The snapshot's metadata block; every field may be missing and then reads "unknown". */
  metadata?: Record<string, unknown> | null;
  /** Render with the analyse-status dialog already open (used by the component tests). */
  initialAnalyseOpen?: boolean;
}

/**
 * The two regenerate steps, shown as separate commands on separate lines. They are not joined with a
 * shell operator: `&&` is a parse error in Windows PowerShell 5.1, the shell reproduce.ps1 targets.
 */
const REGENERATE_COMMANDS: Array<{ what: string; command: string }> = [
  {
    what: 'Rebuild the derived tables (the previous outputs are archived under results/archive/ first):',
    command: 'python analyse.py',
  },
  { what: 'Re-export the snapshot this console reads:', command: 'python tools/export_ui_data.py' },
];

export const TopNav: React.FC<TopNavProps> = ({
  activeTab,
  onTabChange,
  onNavigateHome,
  metadata,
  initialAnalyseOpen = false,
}) => {
  const [showAnalyseModal, setShowAnalyseModal] = useState(initialAnalyseOpen);

  const tabs = ([
    { id: 'overview', label: 'Overview', icon: LayoutDashboard },
    { id: 'explorer', label: 'Pipeline Explorer', icon: Workflow },
    { id: 'inspector', label: 'Patch Inspector', icon: FileDiff },
    { id: 'results', label: 'Research Results', icon: FlaskConical },
    { id: 'risk-estimation', label: 'Risk Estimation', icon: ShieldAlert },
    { id: 'validation-cost', label: 'Validation Cost', icon: Timer },
  ] satisfies Array<{ id: NavTab; label: string; icon: LucideIcon }>).map((t) => ({ ...t, href: consolePath(t.id) }));

  const check = analyseCheck(metadata);
  const analyseStatus = check.status;
  const isAnalyseStale = analyseStatus === 'STALE';
  const currency = snapshotCurrency(metadata);
  const isPass = analyseStatus === 'PASS';
  // The recorded PASS is about the moment of the export. It is shown as a pass only while nothing has changed since.
  const attention = isAnalyseStale || (isPass && currency.state === 'outdated');
  const good = isPass && currency.state === 'current';
  const badge = !isPass ? analyseStatus : currency.state === 'outdated' ? 'OUTDATED' : 'PASS';
  const git = metadata ? gitInfo(metadata) : null;
  const asOf = str(metadata?.acceptance_as_of) ?? UNKNOWN;
  const exportedAt = str(metadata?.exported_at);

  return (
    <>
      <SiteHeader
        area="Research Console"
        onHome={onNavigateHome}
        menuHidden="min-[1340px]:hidden"
        menu={[
          ...tabs.map((t) => ({ label: t.label, href: t.href, current: t.id === activeTab })),
          { label: 'Operations Console', href: '/operations' },
          { label: 'Project Home', href: '/' },
        ]}
        controls={(
          <>
            {git && (
              <div className="hidden items-center gap-1.5 2xl:flex" title={`Git commit: ${git.head}`}>
                <GitBranch size={14} strokeWidth={1.75} aria-hidden="true" />
                <span>{git.branch}</span>
                <code>({git.head === UNKNOWN ? UNKNOWN : git.head.slice(0, 7)})</code>
              </div>
            )}
            <a {...linkTo('/operations')} aria-label="Operations Console" title="Operations Console"
              className="hidden h-9 items-center gap-1.5 rounded px-2 font-medium text-text-2 hover:bg-surface-2 hover:text-text min-[1340px]:flex">
              <Activity size={16} strokeWidth={1.75} aria-hidden="true" /><span className="hidden 2xl:inline">Operations</span>
            </a>
            <button
              type="button"
              onClick={() => setShowAnalyseModal(true)}
              className={`flex h-11 items-center gap-1.5 rounded border px-2.5 text-left text-sm font-medium leading-tight transition-colors max-[359px]:px-1.5 sm:h-9 ${
                attention
                  ? 'border-warning-line/60 bg-warning-tint text-warning-ink'
                  : good
                  ? 'border-success-line/60 bg-success-tint text-success-ink'
                  : 'border-line bg-surface-2 text-text-2 hover:bg-surface'
              }`}
              title="What analyse.py --check reported when the snapshot was exported, and whether anything changed since"
              aria-haspopup="dialog"
              aria-expanded={showAnalyseModal}
            >
              <Terminal size={14} strokeWidth={1.75} aria-hidden="true" className="hidden sm:block" />
              {/* A phone has room for the result with "at export" below it, not for the word before it; that stays in the name read aloud. */}
              <span className="max-sm:w-min"><span className="max-sm:sr-only">ANALYSE: </span>{badge}{badge === 'PASS' && <>{' '}<span className="whitespace-nowrap">at export</span></>}</span>
            </button>
          </>
        )}
      >
        <div className="hidden items-center md:flex">
          <AppLiquidNav items={tabs} active={tabs.findIndex((t) => t.id === activeTab)} onSelect={(i) => onTabChange(tabs[i].id)} labelsFrom={1340} />
        </div>
      </SiteHeader>

      {showAnalyseModal && (
        <Dialog title="Analysis status of this snapshot" onClose={() => setShowAnalyseModal(false)}>
            <div className="flex flex-col gap-3">
              <p className="text-text-2">
                When this snapshot was exported, <code>analyse.py --check</code> reported{' '}
                <strong className={isAnalyseStale ? 'text-warning-ink' : 'text-text'}>ANALYSE: {analyseStatus}</strong>
                {analyseStatus === 'UNKNOWN' ? ' (the snapshot does not record the check).' : '.'}
              </p>
              <dl className="grid grid-cols-1 gap-3 rounded border border-line bg-surface p-3 sm:grid-cols-2">
                <div><dt className="text-text-3">Exported</dt><dd className="font-medium">{exportedAt ? `${exportedAt.slice(0, 16).replace('T', ' ')} UTC` : UNKNOWN}</dd></div>
                <div><dt className="text-text-3">Commit</dt><dd className="font-medium">{git ? `${git.short} (${git.branch})` : UNKNOWN}</dd></div>
                <div className="sm:col-span-2"><dt className="text-text-3">Acceptance figures as of</dt><dd className="font-medium">{asOf}</dd></div>
                <div className="sm:col-span-2"><dt className="text-text-3">Since the export</dt>
                  <dd className={currency.state === 'outdated' ? 'font-medium text-warning-ink' : 'font-medium'}>
                    {currency.state === 'outdated' ? 'Outdated: ' : currency.state === 'current' ? 'Current: ' : 'Not verified: '}{currency.detail}.
                  </dd></div>
              </dl>

              <div className="bg-surface p-3 rounded border border-line font-mono text-sm text-text-2">
                <span className="text-text-3 block mb-1">Recorded message:</span>
                <span className={isAnalyseStale ? 'text-danger-ink' : 'text-text'}>{check.message ?? 'not recorded'}</span>
                {check.staleFiles && check.staleFiles.length > 0 && (
                  <>
                    <span className="text-text-3 block mt-2 mb-1">Files that differed:</span>
                    <ul className="list-disc list-inside mt-1 text-text space-y-0.5">
                      {check.staleFiles.map((f) => (
                        <li key={f}>{f}</li>
                      ))}
                    </ul>
                  </>
                )}
              </div>

              <div className="bg-surface-2 p-3 rounded border border-line">
                <span className="font-semibold text-text block mb-1">How to regenerate outputs:</span>
                <p className="text-text-2 mb-2">
                  From the repository root, run these two commands one after the other, the second only if the first
                  succeeded. They are two separate commands on purpose: Windows PowerShell 5.1 has no operator for
                  chaining them on one line.
                </p>
                <ol className="flex flex-col gap-1.5 list-none">
                  {REGENERATE_COMMANDS.map((step, i) => (
                    <li key={step.command} className="flex flex-col gap-0.5">
                      <span className="text-text-3">
                        {i + 1}. {step.what}
                      </span>
                      <code className="block break-all rounded border border-line bg-page px-2 py-1 font-mono text-sm text-text">{step.command}</code>
                    </li>
                  ))}
                </ol>
                <p className="text-text-2 mt-2">
                  Both commands overwrite published files (<code>results/</code> and the snapshot this console reads).
                  Regenerated results replace the published ones only after human approval of the Phase 1 comparison of
                  published and regenerated results. Before that approval, run the commands only in a separate copy or
                  with a separate output directory.
                </p>
              </div>
            </div>

            <div className="flex justify-end pt-2">
              <button type="button" onClick={() => setShowAnalyseModal(false)} className="h-11 rounded bg-action px-4 font-medium text-on-action hover:bg-action-hover">
                Dismiss
              </button>
            </div>
        </Dialog>
      )}
    </>
  );
};
