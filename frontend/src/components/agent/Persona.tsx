/**
 * The character of a slide: one of the landing hero's people, standing on a slowly turning ring in the
 * colour of the state, acting out what an anchor's cue says (agentStates.ts). It replaces the particle figure: one
 * drawing, no canvas, no WebGL; everything moves with CSS (globals.css .persona), and nothing moves with reduced
 * motion. It turns a little toward the pointer (lib/depth.tsx writes --look).
 *
 *  idle       rests; a green check when the tone is success (recovered, healthy)
 *  research   a dashed ring scans around the head (detecting)
 *  thinking   thought dots rise (diagnosing)
 *  streaming  a patch card circles the person in 3D (drafting, deploying)
 *  reading    holds a page (inspecting)
 *  review     holds a page; the ring waits (reviewing)
 *  analyse    the four gates circle the person in 3D (validating)
 *  asleep     dozes; an amber "!" when a person is needed (waiting, awaiting approval)
 *  error      a red ring, a shake and a cross (failure)
 *
 * Decorative: the anchor around it is aria-hidden and carries the words (its caption).
 */
import type { CSSProperties } from 'react';
import type { AgentCue } from './agentStates';

/** The landing hero's walker (components/ui/crowd-hero): the first slide's character. */
export const PERSON_SRC = '/landing/peeps/peep-03.svg';

/**
 * The drawings (public/landing/peeps, Open Peeps, CC0) and the row of their 324 where each drawing ends: the floor
 * and the shadow sit there, so every character stands in the middle of the ring.
 */
export const PEOPLE = {
  '01': 291, '02': 285, '03': 293, '04': 292, '05': 292, '06': 286, '07': 287, '08': 288, '09': 288, '10': 282,
  '11': 292, '12': 285, '13': 282, '14': 290, '15': 287, '16': 292, '17': 286, '18': 292, '19': 287, '20': 289,
} as const;
export type PersonId = keyof typeof PEOPLE;
export const personSrc = (id: PersonId) => `/landing/peeps/peep-${id}.svg`;

/**
 * Who stands in each slide: every scene of the landing page and every page has its own character (the hero walker
 * is 03). Near-twins among the drawings (10 and 13, 02 and 12, 06 and 17) are not both cast.
 */
export const CAST = {
  observation: '04', failure: '07', diagnosis: '18', patches: '05', validation: '14', decision: '11', recovery: '16', consoles: '08',
  overview: '01', explorer: '15', inspector: '19', results: '20', risk: '09', cost: '06', operations: '02', missing: '13',
} as const satisfies Record<string, PersonId>;

const BADGE: Partial<Record<AgentCue['tone'], string>> = { success: '✓', danger: '✕', warning: '!' };
const GATES = ['V0', 'V1', 'V2', 'V3'];

export function Persona({ cue, fill = 0.82, person = '03' }: { cue: AgentCue; fill?: number; person?: PersonId }) {
  const s = cue.state;
  const badge = BADGE[cue.tone];
  const holds = s === 'reading' || s === 'review';
  return (
    <div className="persona" data-state={s} data-tone={cue.tone} style={{ '--fill': Math.min(1, Math.max(0.3, fill)), '--foot': `${(((324 - PEOPLE[person]) / 324) * 100).toFixed(2)}%` } as CSSProperties}>
      <div className="persona-stage">
        <span className="persona-floor"><i /><b /></span>
        <span className="persona-shadow" />
        <div className="persona-body">
          <div className="persona-bob">
            <img src={personSrc(person)} alt="" draggable={false} decoding="async" />
            <span className="persona-ring" />
            {badge && <span className="persona-badge">{badge}</span>}
            {s === 'thinking' && <span className="persona-dots"><i /><i /><i /></span>}
            {s === 'asleep' && <span className="persona-z"><i>z</i><i>z</i></span>}
            {holds && <span className="persona-doc"><i /><i /><i /></span>}
          </div>
        </div>
        {s === 'streaming' && <span className="persona-orbit"><b className="persona-card"><i /><i /><i /></b></span>}
        {s === 'analyse' && (
          <span className="persona-orbit persona-gates">
            {GATES.map((g, i) => <b key={g} style={{ '--i': i } as CSSProperties}>{g}</b>)}
          </span>
        )}
      </div>
    </div>
  );
}
