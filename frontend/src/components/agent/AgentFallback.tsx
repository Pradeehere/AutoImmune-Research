import type { ParticleAgentState } from '../ui/particle-agent';
import type { AgentTone } from './agentStates';

/**
 * The figure as a still picture: where WebGL is missing, or drawn in
 * software (too slow for ~100,000 grains). A head and shoulders of dots in
 * the same proportions, computed once.
 */
const DOTS: Array<[number, number, number]> = (() => {
  const out: Array<[number, number, number]> = [];
  let seed = 11;
  const rand = () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
  // Head: an ellipse, brighter toward its front.
  for (let i = 0; i < 520; i++) {
    const a = rand() * Math.PI * 2;
    const r = Math.sqrt(rand());
    const x = 50 + Math.cos(a) * r * 17;
    const y = 34 + Math.sin(a) * r * 21;
    out.push([x, y, 0.35 + 0.65 * (1 - r) ** 0.6]);
  }
  // Neck.
  for (let i = 0; i < 80; i++) out.push([50 + (rand() - 0.5) * 14, 54 + rand() * 9, 0.4 + rand() * 0.3]);
  // Shoulders: a wide arch that fades out at the bottom.
  for (let i = 0; i < 900; i++) {
    const t = rand() * 2 - 1;
    const x = 50 + t * 44;
    const top = 64 + Math.abs(t) ** 1.6 * 14;
    const y = top + rand() * (98 - top);
    out.push([x, y, (0.25 + 0.6 * (1 - (y - top) / (98 - top + 1))) * (1 - Math.abs(t) * 0.4)]);
  }
  return out;
})();

const TONE_RING: Record<AgentTone, string> = {
  neutral: 'stroke-line-strong',
  info: 'stroke-info',
  warning: 'stroke-warning',
  danger: 'stroke-danger',
  success: 'stroke-success',
};

export function AgentFallback({ tone, state }: { tone: AgentTone; state: ParticleAgentState }) {
  const dim = state === 'asleep' ? 0.45 : 1;
  return (
    <svg
      viewBox="0 0 100 100"
      className="pointer-events-none absolute inset-0 m-auto h-[82%] w-auto max-w-full"
      data-agent-fallback=""
      aria-hidden
    >
      <circle cx="50" cy="34" r="27" fill="none" strokeWidth="0.3" className={TONE_RING[tone]} opacity={tone === 'neutral' ? 0.4 : 0.8} />
      {DOTS.map(([x, y, o], i) => (
        <circle key={i} cx={x.toFixed(2)} cy={y.toFixed(2)} r="0.42" fill="var(--text)" opacity={(o * dim).toFixed(2)} />
      ))}
    </svg>
  );
}
