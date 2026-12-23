/**
 * A crowd hero: order-service's traffic walks past as a crowd; a failure surfaces over one request, a diagnosis or
 * patch line is typed under the pipeline's beacon, the patch flies along an arc to that request, and the outcome
 * (promoted, rolled back, sent to a person, rejected) comes back. Adapted from a signal-led outbound hero: Open
 * Peeps crowd (CC0, kept in public/landing/peeps because the site's Content-Security-Policy allows only its own
 * images) and canvas beams, with the `motion` package for the springs.
 *
 * It is an illustration. The beats are drawn from the fault catalogue (faults/), not from a live or recorded run, and
 * the component says so on screen.
 *
 * Motion: it plays on its own, so it has a Pause button; it also stops off screen and in a hidden tab. With reduced
 * motion (and under browser automation, so screenshots are stable) it draws one still frame and nothing moves.
 * Positions are measured from the page (the beacon, the crowd band), so the hero works from phones to wide screens.
 * It always uses its own light palette (the original look), whichever theme the rest of the site is in.
 */
import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { animate, stagger } from 'motion';
import { Pause, Play } from 'lucide-react';

export type Tone = 'ok' | 'fail' | 'risk' | 'plain';

/** One repair acted out over one walker: what was seen, what the pipeline wrote, and how it ended. */
export interface RepairBeat {
  /** Short label of the symptom, e.g. "HTTP 500". */
  tag: string;
  tone: Tone;
  /** The symptom, shown over the walker. */
  signal: string;
  /** Which step wrote the typed line, e.g. "AI · Diagnosis". */
  lab: string;
  /** The typed line. */
  line: string;
  /** The outcome's label, e.g. "Promoted". */
  rtag: string;
  rtone: Tone;
  /** The outcome, shown when it comes back. */
  reply: string;
}

/** Examples from the fault catalogue (F01, F04, F06, F13), each ending the way the decision rules would end it. */
export const REPAIR_BEATS: readonly RepairBeat[] = [
  { tag: 'HTTP 500', tone: 'fail', signal: 'GET /api/orders/search → 500', lab: 'AI · Diagnosis', line: 'customer.trim() runs on a null customer —', rtag: 'Promoted', rtone: 'ok', reply: 'Gates V0–V3 passed · health window UP' },
  { tag: 'DOWN', tone: 'fail', signal: '/actuator/health reports DOWN', lab: 'AI · Diagnosis', line: 'orders.catalog.enabled was switched off —', rtag: 'Needs approval', rtone: 'risk', reply: 'Config path changed · sent to a person' },
  { tag: 'Wrong total', tone: 'risk', signal: 'Order 2 discount returns 1000.00, not 900.00', lab: 'AI · Patch', line: 'total > 1000  →  total >= 1000', rtag: 'Rolled back', rtone: 'fail', reply: 'Probe mismatch · previous image restored' },
  { tag: 'HTTP 500', tone: 'fail', signal: 'GET /api/orders/99 → 500, expected 404', lab: 'AI · Patch', line: 'findById(id).orElseThrow(OrderNotFound)', rtag: 'Rejected', rtone: 'fail', reply: 'V2 failed · never deployed' },
];

const PEEPS = Array.from({ length: 20 }, (_, i) => `/landing/peeps/peep-${String(i + 1).padStart(2, '0')}.svg`);
const TONE_RGB: Record<Exclude<Tone, 'ok' | 'plain'>, string> = { fail: '214,64,64', risk: '205,140,30' };
const BADGE: Record<Tone, string> = {
  ok: '<svg viewBox="0 0 24 24"><path fill="none" stroke="#fff" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round" d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  fail: '<svg viewBox="0 0 24 24"><path fill="none" stroke="#fff" stroke-width="3.2" stroke-linecap="round" d="M7 7l10 10M17 7L7 17"/></svg>',
  risk: '<svg viewBox="0 0 24 24"><path fill="none" stroke="#fff" stroke-width="3.2" stroke-linecap="round" d="M12 6v8M12 18.5v.01"/></svg>',
  plain: '<svg viewBox="0 0 24 24"><path fill="none" stroke="#fff" stroke-width="3.2" stroke-linecap="round" d="M7 12h10"/></svg>',
};

const CSS = `
.rch{--base:#f5f9f4;--c1:#b5d98c;--c2:#8cc5a6;--c3:#c6e4f1;--c4:#eef5e2;--ac:46,125,91;--route2:#256b4c;--tint:#e6f1eb;--rline:#cfe4d8;--route:rgb(var(--ac));--panel:#fff;--ink:#37352f;--ink2:#504e49;--muted:#6b6a65;--dome:255,255,255;--edge:rgba(55,53,47,.1);--glass:rgba(255,255,255,.72);--glass2:#fff;--ring:rgba(255,255,255,.6);--grain:.06;--blob:.18}
.rch,.rch *{box-sizing:border-box}
.rch{position:relative;display:flex;flex-direction:column;width:100%;height:calc(100svh - 3.5rem);min-height:520px;overflow:hidden;background:var(--base);color:var(--ink);font-family:"Inter Variable",Inter,ui-sans-serif,system-ui,sans-serif;-webkit-font-smoothing:antialiased;isolation:isolate}
.rch a{color:inherit;text-decoration:none}
.rch .bg{position:absolute;inset:0;z-index:0;overflow:hidden;background:var(--base)}
.rch .bg i{position:absolute;border-radius:50%;filter:blur(80px);opacity:var(--blob);will-change:transform}
.rch .b1{left:-14%;top:48%;width:58%;height:84%;background:var(--c1);animation:rch-d1 24s ease-in-out infinite alternate}
.rch .b2{left:24%;top:58%;width:54%;height:76%;background:var(--c2);animation:rch-d2 28s ease-in-out infinite alternate}
.rch .b3{right:-16%;top:42%;width:56%;height:88%;background:var(--c3);animation:rch-d3 26s ease-in-out infinite alternate}
.rch .b4{left:52%;top:52%;width:26%;height:36%;background:var(--c4);animation:rch-d2 20s ease-in-out infinite alternate-reverse}
.rch .dome{position:absolute;left:-28%;right:-28%;top:-52%;height:112%;border-radius:50%;background:radial-gradient(closest-side,rgb(var(--dome)) 64%,rgba(var(--dome),.86) 78%,rgba(var(--dome),0) 100%)}
.rch .grain{position:absolute;inset:0;width:100%;height:100%;opacity:var(--grain)}
.rch.rch-still .bg i,.rch.rch-still .caret{animation-play-state:paused}
@keyframes rch-d1{to{transform:translate(9%,-7%) scale(1.08)}}
@keyframes rch-d2{to{transform:translate(-8%,-5%) scale(1.1)}}
@keyframes rch-d3{to{transform:translate(-7%,6%) scale(1.06)}}
.rch .fx{position:absolute;z-index:3;left:0;top:0;width:100%;height:100%;pointer-events:none}
.rch .btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;padding:0 16px;border-radius:10px;border:1px solid var(--edge);background:var(--glass);-webkit-backdrop-filter:blur(10px);backdrop-filter:blur(10px);color:var(--ink);font-size:14.5px;font-weight:500;cursor:pointer;transition:background .2s,transform .35s cubic-bezier(.3,1.6,.5,1),box-shadow .3s}
.rch .btn:hover{background:var(--glass2)}
.rch .btn.pri{border-color:transparent;background:var(--route);color:#fff;box-shadow:inset 0 1px 0 rgba(255,255,255,.28),0 10px 24px -10px rgba(var(--ac),.75)}
.rch .btn.pri:hover{background:var(--route2);transform:translateY(-1px);box-shadow:inset 0 1px 0 rgba(255,255,255,.28),0 16px 30px -10px rgba(var(--ac),.8)}
.rch .btn:focus-visible{outline:2px solid var(--route);outline-offset:3px}
.rch .hero{position:relative;z-index:6;padding:clamp(14px,3.5svh,36px) 20px 0;text-align:center;perspective:1100px}
.rch .kick{display:inline-flex;align-items:center;gap:10px;font-size:12px;font-weight:600;letter-spacing:.14em;text-transform:uppercase;color:var(--ink2)}
.rch .kick i{flex:none;width:6px;height:6px;border-radius:50%;background:var(--route);box-shadow:0 0 0 4px rgba(var(--ac),.16)}
.rch h1{margin:clamp(4px,2svh,18px) 0 0;font-family:"Source Serif 4 Variable","Source Serif 4","Source Serif Pro",ui-serif,Georgia,"Times New Roman",serif;font-size:clamp(34px,min(7.4vw,10.5svh),88px);line-height:1.05;letter-spacing:-.03em;font-weight:400;color:var(--ink)}
.rch h1 .w{display:inline-block}
.rch h1{transform-origin:50% 60%;will-change:transform}
.rch h1 em{font-style:italic;color:var(--route)}
.rch .ph{position:relative;white-space:nowrap}
.rch .ph::after{content:"";position:absolute;z-index:-1;left:-.04em;right:-.04em;bottom:.09em;height:.3em;border-radius:.08em;background:var(--rline);transform:scaleX(0);transform-origin:0 50%;opacity:0}
.rch .ph.hit::after{animation:rch-mark 1.8s cubic-bezier(.5,0,.2,1)}
.rch .ph.lit::after{transform:none;opacity:1}
@keyframes rch-mark{0%{transform:scaleX(0);opacity:1}28%{transform:scaleX(1);opacity:1}76%{transform:scaleX(1);opacity:1}100%{transform:scaleX(1);opacity:0}}
.rch .lead{max-width:760px;margin:22px auto 0;font-size:clamp(16px,1.6vw,18px);line-height:1.6;color:var(--muted)}
.rch .ctas{display:flex;flex-wrap:wrap;justify-content:center;gap:10px;margin-top:clamp(14px,3.5svh,34px)}
.rch .ctas .btn{min-height:48px;padding:0 22px;border-radius:12px;font-size:15.5px;font-weight:600}
.rch .beacon{position:relative;z-index:5;flex:none;align-self:center;width:60px;height:60px;margin:clamp(12px,3.5svh,34px) 0 clamp(40px,8svh,72px);perspective:420px}
.rch .btile{width:100%;height:100%;border-radius:18px;background:var(--route);color:#fff;display:grid;place-items:center;box-shadow:inset 0 1px 0 rgba(255,255,255,.3),0 0 0 6px var(--ring),0 0 0 7px rgba(var(--ac),.16),0 18px 34px -12px rgba(var(--ac),.75)}
.rch .btile svg{width:30px;height:30px;display:block}
.rch .compose{position:absolute;left:50%;top:74px;pointer-events:none}
.rch .cen{position:absolute;left:0;top:0;transform:translateX(-50%);width:max-content}
.rch .cbox{display:flex;align-items:center;gap:8px;height:30px;padding:0 13px 0 5px;border-radius:999px;background:var(--glass);border:1px solid var(--edge);box-shadow:0 14px 30px -14px rgba(30,40,35,.4);font-size:13px;white-space:nowrap;transform:scale(0);transform-origin:50% 0}
.rch .cbox .lab{height:20px;padding:0 8px;border-radius:999px;background:var(--tint);color:var(--route2);font:500 11px/20px "JetBrains Mono Variable","JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.rch .cbox .txt{font-family:"JetBrains Mono Variable","JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px}
.rch .caret{width:1.5px;height:14px;margin-left:-6px;background:var(--route);animation:rch-blink 1s steps(1) infinite}
@keyframes rch-blink{50%{opacity:0}}
.rch .crowd{position:relative;z-index:2;flex:none;margin-top:auto;height:clamp(180px,40svh,350px);pointer-events:none}
.rch .pw{position:absolute;left:0}
.rch .pe{width:100%;height:100%;will-change:transform;transform-origin:50% 88%}
.rch .hp{position:relative;width:100%;height:100%}
.rch .pw img{display:block;width:100%;height:100%;transition:filter .45s,transform .5s cubic-bezier(.3,1.6,.5,1)}
.rch .ok{position:absolute;left:64%;top:8%;width:24px;height:24px;border-radius:50%;background:var(--route);box-shadow:0 0 0 2.5px var(--panel),0 6px 12px -4px rgba(var(--ac),.6);display:grid;place-items:center;transform:scale(0);transition:transform .45s cubic-bezier(.3,1.7,.5,1)}
.rch .ok[data-tone="fail"]{background:rgb(${TONE_RGB.fail})}
.rch .ok[data-tone="risk"]{background:rgb(${TONE_RGB.risk})}
.rch .ok[data-tone="plain"]{background:#6b6a65}
.rch .ok svg{width:13px;height:13px}
.rch .pw.done .ok{transform:scale(1)}
.rch .tip{position:absolute;z-index:4;left:0;top:0;pointer-events:none;will-change:transform}
.rch .tip .cen{top:auto;bottom:0}
.rch .tbox{position:relative;display:flex;align-items:center;gap:8px;height:36px;padding:0 13px 0 7px;border-radius:12px;background:var(--panel);color:var(--ink);border:1px solid var(--edge);box-shadow:0 18px 40px -16px rgba(30,40,35,.42),0 2px 6px -2px rgba(30,40,35,.12);font-size:13px;font-weight:600;white-space:nowrap;transform:scale(0);transform-origin:50% 100%}
.rch .tbox::after{content:"";position:absolute;left:calc(50% + var(--ax,0px));bottom:-5px;width:9px;height:9px;margin-left:-5px;background:var(--panel);border-right:1px solid var(--edge);border-bottom:1px solid var(--edge);transform:rotate(45deg)}
.rch .tbox.reply{font-weight:500}
.rch .tg{display:inline-flex;align-items:center;height:22px;padding:0 7px;border-radius:6px;font-size:12px;font-weight:500}
.rch .tg.risk{color:#7a5a12;background:#fbf3db}
.rch .tg.ok{color:rgb(28,107,58);background:rgb(219,237,219)}
.rch .tg.fail{color:#8f1f1f;background:#fbe2e0}
.rch .tg.plain{color:rgb(75,74,71);background:rgb(239,239,237)}
.rch .foot{position:absolute;z-index:7;left:0;right:0;bottom:0;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:0 16px 14px;pointer-events:none}
.rch .note{margin:0;padding:4px 10px;border-radius:999px;background:var(--glass);border:1px solid var(--edge);font:500 11px/1.4 "JetBrains Mono Variable","JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.06em;text-transform:uppercase;color:var(--ink2)}
.rch .pause{pointer-events:auto;min-height:36px;padding:0 12px;border-radius:999px;font-size:13px}
.rch .pause[aria-pressed="true"]{background:var(--tint);border-color:rgba(var(--ac),.4)}
.rch .pause svg{width:14px;height:14px}
@media (max-width:767px){
  .rch{height:calc(100svh - 3.5rem);min-height:600px}
  .rch .hero{padding-top:clamp(12px,3svh,32px)}
  .rch .kick i{display:none}
  .rch .beacon{margin:clamp(12px,3svh,30px) 0 clamp(40px,7svh,70px);width:52px;height:52px}
  .rch .compose{top:66px}
  .rch .crowd{height:clamp(190px,32svh,270px)}
  .rch .tbox{font-size:12px;height:auto;min-height:32px;padding:6px 12px 6px 7px;white-space:normal;max-width:calc(100vw - 24px);line-height:1.35}
  .rch .tg{flex:none}
  .rch .cbox{height:auto;min-height:30px;padding:5px 12px 5px 5px;border-radius:14px;white-space:normal;max-width:calc(100vw - 24px);line-height:1.35}
  .rch .cbox .lab{flex:none}
  .rch .cbox .txt{font-size:11.5px}
}
@media (prefers-reduced-motion:reduce){.rch *{animation:none!important;transition:none!important}.rch .pause{display:none}}
`;

type Walk = 'walk' | 'locked' | 'read';
interface Peep {
  el: HTMLDivElement; pe: HTMLElement; hp: HTMLElement; img: HTMLImageElement; ok: HTMLElement;
  t: number; depth: number; w: number; h: number; dir: number; speed: number; x: number; v: number;
  state: Walk; reached: boolean; ph: number; f: number; bob: number; px: number; lit: 'fade' | 'lock' | 'glow';
  /** Who this walker is: kept for good, so a walker who leaves comes back as the same character. */
  who: string;
}
interface Slot { tip: HTMLDivElement; box: HTMLElement; p: Peep | null; d: RepairBeat; t0: number; st: number; ly: number; hx: number; ty: number; bw: number }

/** True when nothing may move: reduced motion, or a browser driven by automation (stable screenshots). */
function holdsStill(): boolean {
  if (typeof window === 'undefined') return true;
  return !!navigator.webdriver || !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
}

export interface CrowdHeroProps {
  /** The hero's words: an h1 (words in `.w`, the phrases lit by the story in `.ph.p1` and `.ph.p2`) and `.ctas`; a `.kick` line and a `.lead` are optional. */
  children: React.ReactNode;
  /** The mark in the beacon. */
  mark?: React.ReactNode;
  data?: readonly RepairBeat[];
  /** Shown at the foot, so nobody takes the picture for a live view. */
  note?: string;
  /** How many people walk past. With one, that person is drawn large and sharp and each pass acts out one repair.
   *  The crowd deals the twenty characters in turn, so with twenty or more every one of them is on screen. */
  walkers?: number;
  /** Always draw this person (an image address) instead of picking from the crowd. */
  person?: string;
  className?: string;
}

export function CrowdHero({ children, mark, data = REPAIR_BEATS, note = 'Illustration · nothing here is live', walkers = 42, person, className = '' }: CrowdHeroProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [paused, setPaused] = useState(false);
  const [still, setStill] = useState(false);
  const control = useRef<((paused: boolean) => void) | null>(null);

  // The words rise in before the first paint, so they never show and then vanish.
  useLayoutEffect(() => {
    const root = ref.current;
    if (!root || holdsStill()) return;
    const ease = [0.2, 0.7, 0.2, 1] as const;
    animate(root.querySelectorAll('h1 .w'), { opacity: [0, 1], y: [28, 0], filter: ['blur(10px)', 'blur(0px)'] }, { duration: 0.9, ease, delay: stagger(0.08) });
    animate(root.querySelectorAll('.kick,.lead,.ctas'), { opacity: [0, 1], y: [16, 0] }, { duration: 0.8, ease, delay: stagger(0.1, { startDelay: 0.25 }) });
    animate(root.querySelector('.btile')!, { scale: [0, 1] }, { type: 'spring', stiffness: 300, damping: 16, delay: 0.6 });
    animate(root.querySelector('.crowd')!, { opacity: [0, 1] }, { duration: 0.9 });
  }, []);

  useEffect(() => {
    const root = ref.current!;
    const $ = <T extends Element = HTMLElement>(s: string) => root.querySelector(s) as T;
    const frozen = holdsStill();
    setStill(frozen);
    const A = frozen ? null : animate;
    let seed = frozen ? 11 : (Math.random() * 1e9) | 0;
    const rnd = () => { seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
    const ease = (k: number) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);

    const fx = $<HTMLCanvasElement>('.fx'), g0 = fx.getContext('2d');
    if (!g0) return;
    const g: CanvasRenderingContext2D = g0;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const btile = $('.btile'), crowd = $('.crowd'), cbox = $('.cbox'), clab = $('.cbox .lab'), ctxt = $('.cbox .txt');

    // The accent and panel colour come from the style sheet, so the beams match the background.
    let AC = '46,125,91', PANEL = '#fff';
    const al = (o: number, rgb = AC) => `rgba(${rgb},${o})`;
    const toneRgb = (t: Tone) => (t === 'fail' || t === 'risk' ? TONE_RGB[t] : AC);
    const readTheme = () => {
      const cs = getComputedStyle(root);
      AC = cs.getPropertyValue('--ac').trim() || AC;
      PANEL = cs.getPropertyValue('--panel').trim() || PANEL;
    };
    readTheme();

    // The crowd: requests nobody is repairing stay faded; farther away = fainter. A single walker is never faded.
    const SOLO = walkers <= 1;
    const P: Peep[] = [];
    let W = 0, H = 0, BX = 0, BY = 0, TOP = 0, BH = 360, K = 1;
    const fade = (p: Peep) => {
      if (SOLO) return 'none';
      return `blur(${Math.max(0, (74 - p.t) * 0.045).toFixed(2)}px) contrast(${(0.36 + 0.3 * p.depth).toFixed(2)}) brightness(${(1 / (0.68 + 0.15 * p.depth)).toFixed(2)})`;
    };
    const paint = (p: Peep) => {
      p.img.style.filter = p.lit === 'fade' ? fade(p) : p.lit === 'lock' ? 'none' : `drop-shadow(0 0 ${p.state === 'read' ? 14 : 8}px ${al(p.state === 'read' ? 0.6 : 0.45)})`;
    };
    const sizePeep = (p: Peep) => {
      p.w = (146 + (p.t - 31.8) * 2.62) * K * (SOLO ? 1.3 : 1); p.h = p.w * 1.35;
      p.el.style.width = `${p.w.toFixed(1)}px`; p.el.style.height = `${p.h.toFixed(1)}px`;
    };
    function place(p: Peep, anywhere: boolean) {
      p.t = 31 + rnd() * 54; p.depth = (p.t - 31) / 54;
      p.dir = rnd() < 0.5 ? 1 : -1; p.speed = 108 / (12 + rnd() * 26); p.x = anywhere ? -4 + rnd() * 108 : p.dir > 0 ? -10 : 110;
      if (SOLO) { p.t = 60; p.depth = 1; p.speed = 11; if (anywhere) p.x = p.dir > 0 ? 4 : 96; } // in front, steady, walking in from a side
      p.v = 1; p.state = 'walk'; p.reached = false; p.ph = rnd() * 6.283; p.f = 1.5 + p.speed * 0.22; p.bob = 0; p.px = (p.x / 100) * W; p.lit = 'fade';
      p.el.className = 'pw'; p.el.style.top = `${p.t.toFixed(2)}%`; p.el.style.zIndex = String(p.t | 0);
      sizePeep(p);
      p.img.src = person ?? p.who; p.img.style.transform = `scaleX(${p.dir})`; paint(p);
    }
    const measure = () => {
      const r = root.getBoundingClientRect(), b = btile.getBoundingClientRect(), c = crowd.getBoundingClientRect();
      W = root.clientWidth; H = root.clientHeight;
      BX = b.left - r.left + b.width / 2; BY = b.top - r.top + b.height / 2; TOP = c.top - r.top; BH = c.height || BH;
      const k = Math.min(1, Math.max(0.5, Math.min(W / 1240, BH / 350)));
      if (k !== K) { K = k; P.forEach(sizePeep); }
      fx.width = Math.round(W * dpr); fx.height = Math.round(H * dpr); g.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    measure();
    crowd.replaceChildren();
    for (let i = 0; i < Math.max(1, walkers); i++) {
      const el = document.createElement('div');
      el.innerHTML = '<div class="pe"><div class="hp"><img alt="" draggable="false" decoding="async"><i class="ok"></i></div></div>';
      crowd.appendChild(el);
      const pe = el.firstChild as HTMLElement, hp = pe.firstChild as HTMLElement;
      const p = { el, pe, hp, img: el.querySelector('img')!, ok: el.querySelector('.ok') as HTMLElement, who: PEEPS[i % PEEPS.length] } as Peep;
      place(p, true); P.push(p);
    }
    const head = (p: Peep): [number, number] => [p.px, TOP + (BH * p.t) / 100 - p.h / 2 + p.h * 0.3 + p.bob];

    // Up to three repairs can be in the air at once.
    const S: Slot[] = [0, 1, 2].map(() => {
      const tip = document.createElement('div'); tip.className = 'tip'; tip.innerHTML = '<div class="cen"><div class="tbox"></div></div>'; root.appendChild(tip);
      return { tip, box: tip.querySelector('.tbox') as HTMLElement, p: null, d: data[0], t0: 0, st: 0, ly: 0, hx: 0, ty: 0, bw: 0 };
    });
    let comp: { d: RepairBeat; t0: number; n: number } | null = null;
    const fill = (box: HTMLElement, tag: string, tone: Tone, text: string) => {
      const t = document.createElement('span'); t.className = `tg ${tone}`; t.textContent = tag;
      box.replaceChildren(t, document.createTextNode(text));
      const s = S.find((x) => x.box === box); if (s) s.bw = box.offsetWidth; // read once per text, not per frame
    };
    const pop = (el: HTMLElement, on: boolean) => {
      if (A) A(el, { scale: on ? [0, 1] : [1, 0], opacity: on ? [0, 1] : [1, 0] }, on ? { type: 'spring', stiffness: 420, damping: 22 } : { duration: 0.2 });
      else { el.style.transform = `scale(${on ? 1 : 0})`; el.style.opacity = on ? '1' : '0'; }
    };
    const flip = (s: Slot) => {
      const d = s.d, set = () => { s.box.className = 'tbox reply'; fill(s.box, d.rtag, d.rtone, d.reply); };
      if (A) A(s.box, { rotateX: [0, 90] }, { duration: 0.14, ease: 'easeIn' }).then(() => { set(); A(s.box, { rotateX: [-90, 0] }, { type: 'spring', stiffness: 480, damping: 20 }); });
      else set();
    };
    const hop = (p: Peep) => { if (A) A(p.hp, { y: [0, -26, 0], scale: [1, 1.06, 1], rotateY: [0, p.dir * 32, 0] }, { duration: 0.7, ease: [0.3, 0, 0.3, 1] }); };
    const bump = (k: number, flip = false) => { if (!A) return; A(btile, { scale: [1, k, 1] }, { duration: 0.45, ease: [0.3, 0, 0.2, 1] }); if (flip) A(btile, { rotateY: [0, 360] }, { duration: 0.9, ease: [0.3, 0, 0.2, 1] }); };
    const hit = (c: string) => { if (frozen) return; const e = root.querySelector('.' + c); if (!e) return; e.classList.remove('hit'); void (e as HTMLElement).offsetWidth; e.classList.add('hit'); };

    let side = 1, di = 0, nextAt = 0.6;
    function pick(): Peep | null {
      const act = S.filter((s) => s.p).map((s) => s.p!.px), gap = 400 * K;
      const ok = (p: Peep) => {
        if (p.state !== 'walk' || p.reached || p.t < 47) return false;
        const f = p.px + ((p.dir * p.speed) / 100) * W * 2.4;
        return p.px > W * 0.13 && p.px < W * 0.87 && f > W * 0.1 && f < W * 0.9 && Math.abs(p.px - BX) > 120 * K && act.every((a) => Math.abs(a - p.px) > gap);
      };
      let c = P.filter(ok); const pref = c.filter((p) => (p.px - BX) * side > 0); if (pref.length) c = pref;
      if (!c.length) return null; side = -side; return c[(rnd() * c.length) | 0];
    }
    function start(now: number) {
      const s = S.find((x) => !x.p); if (!s) { nextAt = now + 0.2; return; }
      const p = pick(); if (!p) { nextAt = now + 0.3; return; }
      s.p = p; s.d = data[di++ % data.length]; s.t0 = now; s.st = 0; s.ly = 0; nextAt = now + 2.4;
      p.state = 'locked'; p.lit = 'lock'; p.el.style.zIndex = '200'; paint(p); p.img.style.transform = `scaleX(${p.dir}) scale(1.07)`;
    }
    /** The patch in flight: a small diff card. */
    const card = (x: number, y: number, rot: number, sc: number) => {
      g.save(); g.translate(x, y); g.rotate(rot); g.scale(sc, sc); g.globalAlpha = 1; g.setLineDash([]); g.shadowColor = al(0.55); g.shadowBlur = 16;
      g.fillStyle = PANEL; g.strokeStyle = `rgb(${AC})`; g.lineWidth = 2; g.lineJoin = 'round'; g.lineCap = 'round';
      g.beginPath(); if (g.roundRect) g.roundRect(-12, -15, 24, 30, 4); else g.rect(-12, -15, 24, 30); g.fill(); g.shadowBlur = 0; g.stroke();
      g.globalAlpha = 0.45; g.beginPath(); g.moveTo(-6, -7); g.lineTo(6, -7); g.stroke();
      g.globalAlpha = 1; g.beginPath(); g.moveTo(-6, 0); g.lineTo(6, 0); g.moveTo(-6, 7); g.lineTo(2, 7); g.stroke();
      g.restore();
    };

    function drawReach(s: Slot, a: number, now: number, hx: number, hy: number) {
      const p = s.p!, COL = `rgb(${AC})`, P0 = [BX, BY], P1 = [(P0[0] + hx) / 2, Math.min(BY, hy) - (26 + Math.abs(hx - P0[0]) * 0.07)];
      const B = (u: number) => { const v = 1 - u; return [v * v * P0[0] + 2 * v * u * P1[0] + u * u * hx, v * v * P0[1] + 2 * v * u * P1[1] + u * u * hy]; };
      const seg = (u0: number, u1: number, n: number) => { g.beginPath(); for (let i = 0; i <= n; i++) { const q = B(u0 + ((u1 - u0) * i) / n); if (i) g.lineTo(q[0], q[1]); else g.moveTo(q[0], q[1]); } g.stroke(); };
      g.strokeStyle = COL; g.lineCap = 'round';
      if (a < 3.75) { // the ring locks onto the failing request
        const R = p.w * 0.27, k = Math.min(1, a / 0.5), e = 1 - Math.pow(1 - k, 3);
        g.save(); g.strokeStyle = `rgb(${toneRgb(s.d.tone)})`; g.translate(hx, hy); g.rotate(now * 1.2); g.globalAlpha = 0.9 * k; g.lineWidth = 2; g.setLineDash([R * 0.5, R * 0.285]); g.beginPath(); g.arc(0, 0, R * (2.2 - 1.2 * e), 0, 6.2832); g.stroke(); g.restore();
      }
      if (a < 6.2) { // the thread: dashed while aiming, solid while the outcome comes back
        g.save(); g.lineWidth = 1.2;
        if (a < 3.75) { g.globalAlpha = 0.55; g.setLineDash([3, 6]); g.lineDashOffset = -now * 24; seg(0, Math.min(1, a / 0.6), 28); }
        else { g.globalAlpha = 0.35 * Math.min(1, (6.2 - a) / 0.4); seg(0, 1, 28); }
        g.restore();
      }
      if (a >= 2.9 && a < 3.75) { // the patch is thrown along the arc
        const u = ease((a - 2.9) / 0.85); g.save(); g.shadowColor = al(0.8); g.shadowBlur = 14;
        for (let i = 0; i < 14; i++) { const u1 = u - (0.46 * i) / 14, u0 = u - (0.46 * (i + 1)) / 14; if (u1 <= 0) break; const f = 1 - i / 14; g.globalAlpha = f * 0.22; g.lineWidth = 16 * f; seg(Math.max(0, u0), u1, 3); g.globalAlpha = f * 0.95; g.lineWidth = 6 * f + 1; seg(Math.max(0, u0), u1, 3); }
        g.restore(); const q = B(u), q2 = B(Math.min(1, u + 0.02)), dx = q2[0] - q[0];
        card(q[0], q[1], Math.atan2(q2[1] - q[1], Math.abs(dx) || 1e-6) * (dx >= 0 ? 1 : -1) * 0.6, Math.min(1, (a - 2.9) / 0.15));
      }
      if (a >= 3.75 && a < 4.4) { // it lands
        const k = (a - 3.75) / 0.65, e = 1 - Math.pow(1 - k, 3); g.save(); g.globalAlpha = 1 - k; g.lineWidth = 2.5; g.beginPath(); g.arc(hx, hy, p.w * 0.2 + e * p.w * 0.32, 0, 6.2832); g.stroke(); g.lineWidth = 2;
        for (let i = 0; i < 10; i++) { const an = (i / 10) * 6.2832 + s.t0, r0 = p.w * 0.3 + e * p.w * 0.22, r1 = r0 + 12 * (1 - k); g.beginPath(); g.moveTo(hx + Math.cos(an) * r0, hy + Math.sin(an) * r0); g.lineTo(hx + Math.cos(an) * r1, hy + Math.sin(an) * r1); g.stroke(); }
        g.restore();
      }
      if (a >= 5.3 && a < 6) { // the outcome travels back to the pipeline, in its own colour
        const u = 1 - ease((a - 5.3) / 0.7), rgb = toneRgb(s.d.rtone); g.save(); g.strokeStyle = `rgb(${rgb})`;
        for (let i = 0; i < 8; i++) { const u0 = u + (0.22 * i) / 8, u1 = u + (0.22 * (i + 1)) / 8; if (u0 >= 1) break; g.globalAlpha = (1 - i / 8) * 0.7; g.lineWidth = 3 * (1 - i / 10); seg(u0, Math.min(1, u1), 3); }
        const q = B(u); g.globalAlpha = 1; g.shadowColor = al(0.8, rgb); g.shadowBlur = 12; g.fillStyle = `rgb(${rgb})`; g.beginPath(); g.arc(q[0], q[1], 6, 0, 6.2832); g.fill(); g.shadowBlur = 0; g.fillStyle = '#fff'; g.beginPath(); g.arc(q[0], q[1], 2.4, 0, 6.2832); g.fill(); g.restore();
      }
    }

    let mx = 0, tmx = 0, my = 0, tmy = 0, clock = 0, inked = true;
    const h1 = root.querySelector<HTMLElement>('h1');
    // A style is written only when it changes, and the canvas cleared only after something was drawn on it: a frame
    // in which nothing moves then costs the page no style or paint work.
    const shown = new WeakMap<HTMLElement, string>();
    const put = (el: HTMLElement, prop: string, v: string) => { const k = `${prop}:${v}`; if (shown.get(el) !== k) { shown.set(el, k); el.style.setProperty(prop, v); } };
    const onMove = (e: PointerEvent) => { const r = root.getBoundingClientRect(); tmx = (e.clientX - r.left) / (W || 1) - 0.5; tmy = (e.clientY - r.top) / (H || 1) - 0.5; };
    window.addEventListener('pointermove', onMove, { passive: true });
    function tick(now: number, dt: number, draw: boolean) {
      clock = now;
      mx += (tmx - mx) * Math.min(1, dt * 4);
      my += (tmy - my) * Math.min(1, dt * 4);
      if (draw && h1 && !frozen) put(h1, 'transform', `rotateX(${(-my * 7).toFixed(2)}deg) rotateY(${(mx * 9).toFixed(2)}deg)`);
      for (const p of P) {
        const tv = p.state === 'walk' ? 1 : p.state === 'locked' ? 0.45 : 0; p.v += (tv - p.v) * Math.min(1, dt * 5);
        p.x += p.dir * p.speed * p.v * dt; if ((p.x > 111 || p.x < -11) && p.state === 'walk') place(p, false);
        const s = Math.sin(now * Math.PI * p.f + p.ph); p.bob = -Math.abs(s) * (1.5 + 2.5 * p.depth) * p.v; p.px = (p.x / 100) * W - mx * p.depth * W * 0.02;
        if (draw) put(p.pe, 'transform', `translate3d(${(p.px - p.w / 2).toFixed(1)}px,${(-p.h / 2 + p.bob).toFixed(1)}px,0) rotate(${(s * 0.7 * p.v).toFixed(2)}deg)`);
      }
      if (now >= nextAt) start(now);
      if (draw && inked) { g.clearRect(0, 0, W, H); inked = false; }
      for (const s of S) {
        if (!s.p) continue; const a = now - s.t0, p = s.p, d = s.d;
        if (s.st < 1 && a >= 0.9) { s.st = 1; s.box.className = 'tbox'; fill(s.box, d.tag, d.tone, d.signal); pop(s.box, true); }
        if (s.st < 2 && a >= 1.8) { s.st = 2; comp = { d, t0: now, n: -1 }; clab.textContent = d.lab; ctxt.textContent = ''; pop(cbox, true); }
        if (s.st < 3 && a >= 2.9) { s.st = 3; if (comp && comp.d === d) { pop(cbox, false); comp = null; } bump(1.16, true); hit('p1'); } // the first phrase lights as the patch is thrown
        if (s.st < 4 && a >= 3.75) { s.st = 4; p.state = 'read'; p.reached = true; p.lit = 'glow'; paint(p); hop(p); }
        if (s.st < 5 && a >= 4.45) { s.st = 5; flip(s); hit('p2'); } // the second as the outcome arrives
        if (s.st < 6 && a >= 6) { s.st = 6; bump(1.1); p.ok.dataset.tone = d.rtone; p.ok.innerHTML = BADGE[d.rtone]; p.el.classList.add('done'); }
        if (s.st < 7 && a >= 6.7) { s.st = 7; pop(s.box, false); p.state = 'walk'; if (SOLO) p.speed = 22; /* done: hurries off for the next */ p.el.style.zIndex = String(p.t | 0); p.img.style.transform = `scaleX(${p.dir})`; paint(p); }
        if (a >= 7.1) { s.p = null; continue; }
        if (draw) {
          const [hx, hy] = head(p); s.hx = hx; s.ty = hy - p.h * 0.21 - 14;
          let lift = 0; for (const o of S) if (o !== s && o.p && o.t0 < s.t0 && Math.abs(o.hx - hx) < 350 && Math.abs(o.ty - s.ty) < 46) lift = -46; // two bubbles never sit on each other
          s.ly += (lift - s.ly) * Math.min(1, dt * 8); const half = s.bw / 2, bx = s.bw && W > s.bw + 16 ? Math.min(W - 8 - half, Math.max(8 + half, hx)) : hx;
          put(s.box, '--ax', `${(hx - bx).toFixed(1)}px`); put(s.tip, 'transform', `translate(${bx.toFixed(1)}px,${(s.ty + s.ly).toFixed(1)}px)`); drawReach(s, a, now, hx, hy); inked = true;
        }
      }
      if (comp) { const L = comp.d.line, n = Math.ceil(Math.min(1, (now - comp.t0) / 0.8) * L.length); if (n !== comp.n) { comp.n = n; ctxt.textContent = L.slice(0, n); } }
    }

    // Running: only on screen, in a visible tab, and when the visitor has not paused it.
    let raf = 0, last = 0, onScreen = true, userPaused = false;
    const loop = (ms: number) => { const dt = Math.min(0.25, Math.max(0, (ms - last) / 1000)); last = ms; tick(clock + dt, dt, true); raf = requestAnimationFrame(loop); };
    const sync = () => {
      const run = !frozen && onScreen && !document.hidden && !userPaused;
      if (run && !raf) { last = performance.now(); raf = requestAnimationFrame(loop); }
      else if (!run && raf) { cancelAnimationFrame(raf); raf = 0; }
      root.classList.toggle('rch-still', !run);
    };
    const redraw = () => { measure(); tick(clock, 0, true); };
    const ro = new ResizeObserver(() => { if (frozen || !raf) redraw(); else measure(); });
    ro.observe(root); ro.observe($('.hero'));
    const io = typeof IntersectionObserver === 'undefined' ? null : new IntersectionObserver(([e]) => { onScreen = !!e?.isIntersecting; sync(); });
    io?.observe(root);
    const onVisibility = () => sync();
    document.addEventListener('visibilitychange', onVisibility);
    control.current = (p: boolean) => { userPaused = p; sync(); };

    if (frozen) { // reduced motion and screenshots: run until a patch is in the air, then hold that frame
      const busy = SOLO ? 1 : 2;
      let i = 0; for (; i < 3000; i++) { tick(i / 60, 1 / 60, false); if (i > 420 && S.filter((s) => s.p).length >= busy && S.some((s) => s.p && i / 60 - s.t0 > 3.32 && i / 60 - s.t0 < 3.4)) break; }
      tick(i / 60, 0, true); root.querySelector('.p1')?.classList.add('lit');
    } else {
      sync();
    }

    return () => {
      cancelAnimationFrame(raf); raf = 0; ro.disconnect(); io?.disconnect(); control.current = null;
      window.removeEventListener('pointermove', onMove); document.removeEventListener('visibilitychange', onVisibility);
      S.forEach((s) => s.tip.remove()); crowd.replaceChildren();
    };
  }, [data, walkers, person]);

  useEffect(() => { control.current?.(paused); }, [paused]);

  return (
    <div ref={ref} className={`rch ${className}`}>
      <style>{CSS}</style>
      <div className="bg" aria-hidden="true">
        <i className="b1" /><i className="b2" /><i className="b3" /><i className="b4" />
        <div className="dome" />
        <svg className="grain"><filter id="rch-n"><feTurbulence type="fractalNoise" baseFrequency=".8" numOctaves={2} stitchTiles="stitch" /><feColorMatrix type="saturate" values="0" /></filter><rect width="100%" height="100%" filter="url(#rch-n)" /></svg>
      </div>
      <div className="hero">{children}</div>
      <div className="beacon" aria-hidden="true">
        <div className="btile">{mark}</div>
        <div className="compose"><div className="cen"><div className="cbox"><span className="lab" /><span className="txt" /><i className="caret" /></div></div></div>
      </div>
      <div className="crowd" aria-hidden="true" />
      <canvas className="fx" aria-hidden="true" />
      <div className="foot">
        <p className="note">{note}</p>
        {!still && (
          <button type="button" className="btn pause" aria-pressed={paused} onClick={() => setPaused((p) => !p)}>
            {paused ? <Play aria-hidden="true" /> : <Pause aria-hidden="true" />} Pause animation
          </button>
        )}
      </div>
    </div>
  );
}

export default CrowdHero;
