import type { AgentPhase } from '../../../components/agent';

export interface LandingScene {
  /** The section's id (and its #address). */
  id: string;
  /** Its name in the sequence, shown as the small label above the heading. */
  title: string;
  /** What the figure acts out there (agentStates.ts). */
  phase: AgentPhase;
}

/**
 * The nine scenes of the landing page, in the order they scroll past: one repair of order-service, from the
 * figure waking up to the consoles. Tests compare the page with this list.
 */
export const LANDING_SCENES: readonly LandingScene[] = [
  { id: 'awakening', title: 'Awakening', phase: 'quiet' },
  { id: 'observation', title: 'Observation', phase: 'detecting' },
  { id: 'failure', title: 'Failure', phase: 'failure' },
  { id: 'diagnosis', title: 'Diagnosis', phase: 'diagnosing' },
  { id: 'patches', title: 'Patch generation', phase: 'drafting' },
  { id: 'validation', title: 'Validation chamber', phase: 'validating' },
  { id: 'decision', title: 'Decision', phase: 'reviewing' },
  { id: 'recovery', title: 'Recovery', phase: 'recovered' },
  { id: 'consoles', title: 'Enter the system', phase: 'quiet' },
];

export const sceneNumber = (id: string) => String(LANDING_SCENES.findIndex((s) => s.id === id) + 1).padStart(2, '0');
