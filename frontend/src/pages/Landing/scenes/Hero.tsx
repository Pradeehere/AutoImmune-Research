/**
 * Scene 1, awakening: the crowd hero (components/ui/crowd-hero) with one person walking past. A failure surfaces over
 * them, a patch flies from the pipeline's beacon and the outcome comes back: promoted, rolled back, sent to a person
 * or rejected; each pass acts out the next one. "Software" lights as a patch is thrown, "Learns to Heal." as an outcome arrives.
 *
 * The picture is an illustration and says so; its examples come from the fault catalogue. The particle figure is not
 * here: it joins the story from the next scene on. The hero plays on its own, so it carries a Pause button; it stops
 * off screen and holds one still frame with reduced motion.
 */
import { ArrowRight } from 'lucide-react';
import { CrowdHero } from '../../../components/ui/crowd-hero';
import { BrandMark } from '../../../components/layout/SiteHeader';
import { linkTo } from '../../../lib/router';
import { Scene } from './Scene';
import type { EnterConsole } from '../research';

export function HeroScene({ onEnterConsole }: { onEnterConsole: EnterConsole }) {
  return (
    <Scene id="awakening" labelledBy="landing-title">
      <CrowdHero walkers={1} mark={<BrandMark className="h-[30px] w-[30px]" />}>
        <p className="kick"><i aria-hidden="true" />AutoImmune · self-healing pipeline · research prototype</p>
        <h1 id="landing-title">
          <span className="ph p1"><span className="w">Software</span></span>{' '}
          <span className="w">That</span>{' '}
          <span className="ph p2"><em><span className="w">Learns</span>{' '}<span className="w">to</span>{' '}<span className="w">Heal.</span></em></span>
        </h1>
        <p className="lead">
          Detect failures. Understand their causes. Validate repairs. Recover safely. Scroll to follow one repair of a
          Spring Boot service, from the first failed check to a safe recovery.
        </p>
        <div className="ctas">
          <button type="button" className="btn pri" onClick={() => onEnterConsole('overview')}>
            Explore the research <ArrowRight size={18} aria-hidden="true" />
          </button>
          <a {...linkTo('/operations')} className="btn">Operations console</a>
        </div>
      </CrowdHero>
    </Scene>
  );
}
