/**
 * Scene 1, awakening. The figure stands large beside the title and follows the cursor; it assembles from dust the
 * first time it is drawn (the engine does that). On wide screens the scene is a little taller than the window and
 * stays in place while the visitor starts to scroll: the figure shrinks and drifts toward the story, the title eases
 * up (landing.css, driven by --p; nothing moves on its own and nothing moves with reduced motion).
 */
import { ArrowRight } from 'lucide-react';
import { AgentAnchor, illustrate } from '../../../components/agent';
import { linkTo } from '../../../lib/router';
import { Scene, WRAP } from './Scene';
import type { EnterConsole } from '../research';

const HERO_CUE = illustrate('quiet', 'Acts out each step; nothing here is live');

export function HeroScene({ onEnterConsole }: { onEnterConsole: EnterConsole }) {
  return (
    <Scene id="awakening" mode="sticky" labelledBy="landing-title" className="l-hero">
      <div className="l-hero-stick flex flex-col justify-center">
        <div className={`${WRAP} relative grid grid-cols-1 items-center gap-6 pb-14 pt-6 lg:grid-cols-12 lg:gap-10 lg:py-0`}>
          <div className="l-hero-text order-2 flex flex-col gap-6 lg:order-1 lg:col-span-6">
            <p className="eyebrow">AutoImmune · self-healing pipeline · research prototype</p>
            <h1 id="landing-title" className="text-[40px] font-semibold leading-[1.02] tracking-tight text-text min-[400px]:text-[46px] sm:text-[60px] xl:text-[76px]">
              Software That Learns to Heal.
            </h1>
            <p className="max-w-xl text-lg leading-relaxed text-text-2 sm:text-xl">
              Detect failures. Understand their causes. Validate repairs. Recover safely.
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button type="button" onClick={() => onEnterConsole('overview')}
                className="flex min-h-12 items-center gap-2.5 rounded-lg bg-action px-5 text-base font-semibold text-on-action hover:bg-action-hover">
                Explore the research <ArrowRight size={18} aria-hidden="true" />
              </button>
              <a {...linkTo('/operations')}
                className="flex min-h-12 items-center gap-2 rounded-lg border border-line-strong px-5 text-base font-medium text-text hover:bg-surface-2">
                Operations console
              </a>
            </div>
            <p className="max-w-md text-sm leading-relaxed text-text-3">
              Scroll to follow one repair of a Spring Boot service, from the first failed check to a safe recovery. Where a
              recorded run is shown, it says so.
            </p>
          </div>
          <div className="order-1 lg:order-2 lg:col-span-6">
            <AgentAnchor cue={HERO_CUE} fill={0.9}
              className="l-hero-figure relative mx-auto h-[250px] w-full max-w-[360px] sm:h-[340px] sm:max-w-[440px] lg:h-[min(620px,68svh)] lg:max-w-none" />
          </div>
        </div>
        <p aria-hidden className="l-hero-hint pointer-events-none absolute inset-x-0 bottom-6 hidden justify-center lg:flex">
          <span className="flex flex-col items-center gap-2 font-mono text-[10px] uppercase tracking-[0.2em] text-text-3">
            Scroll
            <span className="h-10 w-px bg-line-strong" />
          </span>
        </p>
      </div>
    </Scene>
  );
}
