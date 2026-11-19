// Runs the console's regression tests offline: each src/__tests__/*.test.ts(x) file is bundled
// with esbuild (React stays external and resolves from frontend/node_modules) and the bundles
// are run with `node --test`.
//
// Usage (from frontend/):  npm test            (or: node tests/run-tests.mjs [name-filter ...])
// esbuild is a declared devDependency for this runner (it is also what vite builds with).
// A file that fails to bundle counts as a failed test file; the exit code is non-zero.
import { build } from 'esbuild';
import { mkdirSync, readdirSync, rmSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const testDir = join(root, 'src', '__tests__');
// Inside node_modules so that bare imports in the bundles resolve to frontend/node_modules.
const outDir = join(root, 'node_modules', '.cache', 'autoimmune-ui-tests');
const gsapStub = join(testDir, 'stubs', 'gsap.ts');

const filters = process.argv.slice(2);
const files = readdirSync(testDir)
  .filter((f) => /\.test\.tsx?$/.test(f))
  .filter((f) => filters.length === 0 || filters.some((x) => f.includes(x)))
  .sort();

rmSync(outDir, { recursive: true, force: true });
mkdirSync(outDir, { recursive: true });

const bundles = [];
let bundleFailures = 0;
for (const f of files) {
  const outfile = join(outDir, f.replace(/\.tsx?$/, '.mjs'));
  try {
    await build({
      entryPoints: [join(testDir, f)],
      bundle: true,
      platform: 'node',
      format: 'esm',
      // React stays external (one instance shared with react-dom/server); everything else is bundled,
      // because some packages use extensionless deep imports that Node's ESM resolver rejects.
      external: ['react', 'react/*', 'react-dom', 'react-dom/*'],
      banner: { js: "import { createRequire as __cr } from 'node:module'; const require = __cr(import.meta.url);" },
      jsx: 'automatic',
      target: 'node20',
      mainFields: ['module', 'main'],
      // gsap probes a full DOM when it loads; the console only uses it inside effects, which static
      // rendering never runs, so the tests use an inert stand-in.
      alias: { gsap: gsapStub, 'gsap/ScrollTrigger': gsapStub },
      outfile,
      logLevel: 'silent',
      sourcemap: 'inline',
    });
    bundles.push(outfile);
  } catch (err) {
    bundleFailures += 1;
    console.error(`BUNDLE FAILED: ${f}`);
    for (const e of err.errors ?? [err]) console.error('  ', e.text ?? String(e), e.location ? `(${e.location.file}:${e.location.line})` : '');
  }
}

let status = 0;
if (bundles.length > 0) {
  const r = spawnSync(process.execPath, ['--test', '--test-reporter=spec', ...bundles], { stdio: 'inherit', cwd: root });
  status = r.status ?? 1;
}
console.log(`\ntest files: ${files.length}, bundled: ${bundles.length}, bundle failures: ${bundleFailures}`);
process.exitCode = status !== 0 || bundleFailures > 0 ? 1 : 0;
