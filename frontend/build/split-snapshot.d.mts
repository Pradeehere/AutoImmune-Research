import type { Plugin } from 'vite';

export function splitSnapshot(snapshot: object): { core: object; details: Map<string, string> };
export function compareWithCheckout(snapshot: object, repo: string): { unexported_runs: string[] | null; evidence_matches: boolean | null };
export function evidencePlugin(options: { root: string }): Plugin;
