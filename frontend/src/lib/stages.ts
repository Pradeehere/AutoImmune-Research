/** The ten stages every recorded run has, with the exporter's ids and names. stages.test.tsx compares them with the snapshot. */
export type StageActor = 'rules' | 'model' | 'person';
export interface PipelineStage { id: string; name: string; what: string; actor: StageActor }

export const PIPELINE_STAGES: PipelineStage[] = [
  { id: 'detection', name: 'Fault Detection', actor: 'rules', what: 'Probes check the running service. Repeated failed checks raise an incident.' },
  { id: 'incident_evidence', name: 'Incident Evidence', actor: 'rules', what: 'Responses, latencies and logs of the failing checks are saved.' },
  { id: 'diagnosis', name: 'Root-Cause Diagnosis', actor: 'model', what: 'The most likely source files are ranked from the evidence.' },
  { id: 'candidate_generation', name: 'Candidate Generation', actor: 'model', what: 'Candidate patches are drafted for the diagnosed file.' },
  { id: 'validation', name: 'Sandbox Validation (V0–V3)', actor: 'rules', what: 'Each candidate runs through four gates in a container without network.' },
  { id: 'decision', name: 'Deterministic Risk Decision', actor: 'rules', what: 'Fixed rules choose REJECT, ESCALATE or AUTO_APPLY and record the reasons.' },
  { id: 'approval', name: 'Human Approval', actor: 'person', what: 'An escalated patch deploys only after a person approves it.' },
  { id: 'deployment', name: 'Deployment', actor: 'rules', what: 'A new image replaces the running one. The previous image is kept.' },
  { id: 'recovery', name: 'Health Window & Recovery', actor: 'rules', what: 'Health, latency and answers are watched. A breach restores the previous image.' },
  { id: 'evidence', name: 'Evidence Recording', actor: 'rules', what: 'Every step is written to the run directory and the evidence file.' },
];

export const ACTOR_LABEL: Record<StageActor, string> = { rules: 'Fixed rules', model: 'AI model in live runs', person: 'Person' };

export const GATES_EXPLAINED = [
  { gate: 'V0', name: 'Compiles', stops: 'Patches that do not apply or do not build', how: 'git apply --check, then mvn compile' },
  { gate: 'V1', name: 'Fixes the fault', stops: 'Patches that leave the fault in place', how: 'the visible test that reproduces the fault' },
  { gate: 'V2', name: 'Breaks nothing', stops: 'Patches that damage working behaviour', how: 'the full existing test suite' },
  { gate: 'V3', name: 'Adds no known risk', stops: 'Patches that bring a new security finding', how: 'Semgrep, compared with the unpatched code' },
] as const;
