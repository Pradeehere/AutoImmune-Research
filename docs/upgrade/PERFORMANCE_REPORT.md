# Performance before and after

For reviewers. Page and platform times are from 21 December 2026: both versions were measured on the same computer, on the same afternoon, one after the other. File sizes are from the build of 22 December.

## Conditions

- Windows 11, 8 CPUs, 7.7 GB memory; Chromium (Playwright), empty cache, desktop window unless stated.
- **Slow phone profile:** 9 Mbit/s down, 1.5 Mbit/s up, 165 ms delay, CPU 4 times slower.
- **Before:** commit `a011e6a`, served without compression, as its `deploy/web.conf` did.
- **After:** the version at the end of the first round, in its real web server container, with compression.
- Page times are the median of three runs. "Main content" is Largest Contentful Paint.
- These are lab measurements. No Lighthouse score was taken and no real phone was used.
- **The interface and the platform were changed again after these measurements.** The final version was measured again on 22 December: see [the final version](#the-final-version).

## Pages

| Page | Main content, slow profile | Main content, local | Downloaded |
|---|---|---|---|
| Landing | 9.8 s → **2.3 s** | 0.70 s → 0.37 s | 6.48 MB → **0.17 MB** |
| Pipeline Explorer | 8.8 s → **2.4 s** | 0.51 s → 0.42 s | 6.48 MB → 0.19 MB |
| Operations sign-in | 2.0 s → 1.7 s | 0.24 s → 0.32 s | 0.81 MB → 0.14 MB |

- **Target met:** the landing page stayed under 2.5 s in all three runs (2.17 to 2.42 s). On a phone-sized screen it took 2.1 to 2.4 s.
- **Not better:** the operations sign-in was 0.08 s slower locally. Its code loads in its own file.
- **Research overview on a phone screen:** 2.6 s on 21 December, slightly above the landing page's target. The page was changed afterwards so that code and data load at the same time.ge under the same profile. Without a new measurement, write "not measured again".

| Data for the research pages | Before | Build of 22 December |
|---|---|---|
| First load | 5,672 kB (444 kB compressed) | 712 kB (**47 kB** compressed) |
| Each run, when opened | – | up to 9 kB compressed |

That is 89% less than the compressed old file, and 99% less than what was really sent.

### What made the difference

1. The evidence file is split: a core file, and one file per run that loads when the run is opened.
2. Every page has its own code file. Code and data load at the same time, and nothing is loaded twice. A browser check covers both.
3. Compression, and permanent caching for files whose name contains their content hash.
4. The animated navigation pill starts after the page is idle, and only on real graphics hardware. Before, drawing it could block the page for 40 to 310 ms per frame. It becomes a still header when its frames are slow.

## Platform

Measured on 21 December against the API on this computer with PostgreSQL in Docker. Times are medians.

| Measurement | Before | After |
|---|---|---|
| `/health`, no load | 8 ms | 5 to 16 ms |
| `/v1/session` | 10 ms | 16 to 18 ms |
| `/v1/projects` | 63 ms | 30 to 32 ms |
| `/v1/releases` | 67 ms | 15 to 20 ms |
| Simple request with 45 open event streams | 101 ms | 8 ms |
| Database request with 45 streams | 406 ms | 17 ms |
| Simple request with 120 streams | 1,800 ms | **11 ms** |
| Database request with 120 streams | 4,700 ms | **26 ms** |
| Newest event with 2,000 older ones | 44,400 ms | **215 to 264 ms** |

- `/v1/session` is a few milliseconds slower because it now checks expiry and revocation in the database.
- All 120 streams were accepted. A new event reached every one of them within 0.32 to 0.43 s.
- One poller per workspace replaces one database query loop per stream; database connections are reused.

## The final version

Measured on 22 December 2026 with the final code, freshly installed with `platform.ps1 setup --demo`, served by its real web server container with compression. Same computer and slow phone profile as above; medians of three runs.

| Page | Main content, slow profile |
|---|---|
| Landing, desktop window | **2.09 s** (1.96 to 2.84) |
| Landing, phone screen 390 × 844 | **1.74 s** (1.67 to 2.15) |
| Research overview, desktop window | **2.01 s** (1.93 to 2.63) |
| Research overview, phone screen | **2.35 s** (2.16 to 2.49), was 2.6 s |
| Pipeline Explorer, desktop window | **2.15 s** (2.12 to 2.38) |

Every median is now under the 2.5 s target; single runs reached 2.84 s.

### Load test

| | |
|---|---|
| Version and date | Final code, 22 December, the installation above |
| Load | 120 open event streams and 20 readers that each ask for one of eight pages every 0.1 s, for 180 s, all from this computer, signed in as a reviewer |
| Requests and failures | 13,680 requests, **0 failed**; 859 stream connections, all accepted (the server ends each stream after a while and the client opens the next) |
| Answer times under this load | median 138 ms, 95th percentile 406 ms, slowest 943 ms; the same in each of the three minutes |
| Without load, right after | 9 to 11 ms per request (`/v1/status`, `/v1/releases`, `/v1/jobs`, `/v1/events/history`) |
| Memory | API 59 MB at the start, 80 to 87 MB under load, 80 MB at the end; database 58 MB, then 75 MB; web server 17 to 22 MB |
| Database connections | Not measured |

The load is heavier than in the measurements above: there, single requests were timed while streams were open; here, 20 readers ask without pause. Client and server share one laptop, so this doesn't show how the platform behaves with real users or over a network.

## Time for one repair

From the finished `faults-v3` runs of 21 and 22 December. A run finds the fault, checks five or six patches, deploys and watches.

| Fault | F01 | F03 | F04 | F06 | F08 | F09 |
|---|---|---|---|---|---|---|
| Seconds | 781 | 647 | 1,096 | 1,133 | 488 | 713 |

- F06 deployed two patches, the others one.
- These times depend strongly on what else the computer does. The trial run of F08 earlier that day took 2,138 s.

| Fault | F02 | F05 | F07 | F11 (`faults-v3`) | F12 | F13 | F11 (`faults-v4`) |
|---|---|---|---|---|---|---|---|
| Seconds | 1,954 | 1,220 | 872 | 286 | 402 | 473 | 474 |

- F02 ran while browser checks used the computer; its gates took twice as long as in the other runs. F11 with `faults-v3` stopped early, because no patch passed V1.
- The three runs with AI-written patches took 74 s (F06, its patch didn't apply), 346 s (F13) and 355 s (F01).
- The slow patch of F06 was rolled back in 11.9 s, and in 8.8 s in the [demonstration](evidence/scenarios/C_f06_rolled_back_summary.json).

## Repeat it

```powershell
cd frontend; npm.cmd ci; npm.cmd run build; npx.cmd vite preview --port 4174 --strictPort    # leave it running; then in a second window:
npm.cmd run test:e2e:console -- http://localhost:4174
```

These checks cover loading order and layout, not times. The page timings came from a small script, not part of the project, that uses the browser's own LCP value. Chrome shows the same value under DevTools → Performance, with network and CPU throttling set as above.
