// Inert stand-in for gsap in the static-render tests (the test runner aliases `gsap` and
// `gsap/ScrollTrigger` here). The console only uses gsap inside effects, which static rendering
// never runs; the real library probes a full DOM when it loads.
const tween = { kill() {} };

export const ScrollTrigger = {
  create: () => ({ kill() {} }),
  refresh() {},
};

const gsap = {
  registerPlugin() {},
  ticker: { add() {}, remove() {} },
  fromTo: () => tween,
  to: () => tween,
  set() {},
};

export default gsap;
