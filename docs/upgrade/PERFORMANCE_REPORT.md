# Performance before and after

21 December 2026. Both versions were measured on the same computer, on the same afternoon, one after the other.

## Conditions

- Windows 11, 8 CPUs, 7.7 GB memory; Chromium (Playwright), empty cache, desktop window unless stated.
- **Slow phone profile:** 9 Mbit/s down, 1.5 Mbit/s up, 165 ms delay, CPU 4 times slower.
- **Before:** commit `a011e6a`, served without compression, as its `deploy/web.conf` did.
- **After:** the new version in its real web server container, with compression.
- Page times are the median of three runs. "Main content" is Largest Contentful Paint.
- These are lab measurements. No Lighthouse score was taken and no real phone was used.

## Pages

| Page | Main content, slow profile | Main content, local | Downloaded |
|---|---|---|---|
| Landing | 9.8 s → **2.3 s** | 0.70 s → 0.37 s | 6.48 MB → **0.17 MB** |
| Pipeline Explorer | 8.8 s → **2.4 s** | 0.51 s → 0.42 s | 6.48 MB → 0.19 MB |
| Operations sign-in | 2.0 s → 1.7 s | 0.24 s → 0.32 s | 0.81 MB → 0.14 MB |

- **Target met:** the landing page stays under 2.5 s in all three runs (2.17 to 2.42 s). On a phone-sized screen it took 2.1 to 2.4 s.
- **Not better:** the operations sign-in is 0.08 s slower locally. Its code now loads in its own file.
- The research overview on a phone screen takes 2.6 s, slightly above the landing page's target.

| Data for the research pages | Before | After |
|---|---|---|
| First load | 5,672 kB (444 kB compressed) | 706 kB (**47.5 kB** compressed) |
| Each run, when opened | – | up to 9 kB compressed |

That is 89% less than the compressed old file, and 99% less than what was really sent.

### What made the difference

1. The evidence file is split: a core file, and one file per run that loads when the run is opened.
2. Every page has its own code file. Code and data load at the same time.
3. Compression, and permanent caching for files whose name contains their content hash.
4. The animated navigation pill starts after the page is idle, and only on real graphics hardware. Before, drawing it could block the page for 40 to 310 ms per frame.

## Platform

Measured against the API on this computer with PostgreSQL in Docker. Times are medians.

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
- 120 streams from one computer is not a load test with real users.

## Repeat it

```powershell
cd frontend; npm ci; npm run build; npx vite preview --port 4174 --strictPort
npm run test:e2e:console -- http://localhost:4174
```

The page timings came from a small script using the browser's own LCP value. Chrome shows the same value under DevTools → Performance, with network and CPU throttling set as above.
