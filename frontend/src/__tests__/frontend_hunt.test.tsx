// Defects found by the frontend bug hunt of 22 December 2026.
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { markup } from './render';
import { OperationsContext } from '../pages/Operations/client';
import { AuditView, EventsView } from '../pages/Operations/Workspace';
import type { PlatformEvent, Session } from '../pages/Operations/model';

type Json = Record<string, any>;
const g = globalThis as Json;
function at<T>(path: string, run: () => T): T {
  const before = g.location;
  g.location = new URL(path, 'http://localhost');
  try { return run(); } finally { g.location = before; }
}
const session: Session = { tenant: 't', role: 'admin', subject: 'ada' };
const imported: PlatformEvent = { sequence: 7, kind: 'evidence.imported', subject_id: null, recorded_at: '2026-12-22T10:00:00Z', severity: 'info',
  body: { sha256: 'a'.repeat(64), valid_rows: 3, rejected_rows: 0 } };
const inConsole = (el: React.ReactElement) => markup(
  <OperationsContext.Provider value={{ session, notify: () => {}, events: [imported], connection: 'live', latest: {} }}>{el}</OperationsContext.Provider>);

describe('the event filters of the operations console', () => {
  // pipeline/persistence.py records evidence.imported and /v1/events/history accepts area=evidence; the filter lacked it.
  it('offer the evidence imports by name on the live events page', () => {
    const html = at('/operations/events?area=evidence', () => inConsole(<EventsView />));
    assert.match(html, /<option value="evidence"[^>]*>Evidence imports<\/option>/, 'the area is one of the named choices');
    assert.ok(!/<option value="evidence"[^>]*>evidence<\/option>/.test(html), 'not the fallback for an unknown value');
    assert.match(html, /Evidence imported/, 'the import is listed under its own filter');
  });
  it('offer them on the audit history page too', () => {
    const html = at('/operations/audit', () => inConsole(<AuditView />));
    assert.match(html, /<option value="evidence"[^>]*>Evidence imports<\/option>/);
  });
});
