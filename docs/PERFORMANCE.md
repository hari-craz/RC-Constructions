# Performance (`docs/PERFORMANCE.md`)

## How to measure (use this everywhere)

Always measure the **production build** served by `vite preview` (or the Docker image), never the dev server (`localhost:5173` serves unbundled modules and React dev mode, so its numbers say nothing about users).

```bash
pnpm build
pnpm preview            # serves dist on http://localhost:4173
CHROME_PATH="<path to chrome>" node scripts/lh-median.mjs mobile 5     # Lighthouse mobile defaults
CHROME_PATH="<path to chrome>" node scripts/lh-median.mjs desktop 5    # Lighthouse desktop preset
```

`scripts/lh-median.mjs` runs `lhci collect` with Lighthouse defaults (mobile: simulated Slow 4G and 4x CPU slowdown; desktop: the desktop preset), headless Chrome, five runs, and prints the **median** of performance, accessibility, best practices, SEO, FCP, LCP, TBT and CLS. CI uses `pnpm exec lhci autorun` with the same five-run, median-run assertions in `lighthouserc.json`.

`scripts/trace-scroll.mjs` records a Chrome trace around the first scroll and prints the heaviest main-thread events (set `CPU=4` for throttling).

## Results (production build, median of five, this machine)

| Metric         | Phase 11 mobile | Now mobile   | Phase 11 desktop | Now desktop |
| -------------- | --------------- | ------------ | ---------------- | ----------- |
| Performance    | 78              | 98           | 99 to 100        | 100         |
| Accessibility  | 100             | 100          | 100              | 100         |
| Best practices | 100             | 100          | 100              | 100         |
| SEO            | 100             | 100          | 100              | 100         |
| LCP            | 3.15 s          | 2.0 s        | 0.7 s            | 0.5 s       |
| TBT            | 450 ms          | about 100 ms | 49 ms            | 0 ms        |
| CLS            | 0.002           | 0.000        | 0.001            | 0.000       |

Targets: mobile performance >= 90, LCP <= 2.5 s, TBT <= 200 ms, CLS <= 0.01, other categories 100, desktop >= 97. All met.

## Why an earlier phase reported 95 and Phase 11 measured 78

I could not reproduce 95 on the Phase 11 build in any configuration: mobile defaults gave 78 and the desktop preset gave 99 to 100. The likely explanations, none provable after the fact: (a) the desktop preset or unthrottled ("provided") throttling was used, which scores this page 95 to 100; (b) the bundle was smaller then (the Phase 11 build executed 428 kB of JavaScript, 140 kB gzipped, before first paint); (c) a single run instead of a median of five (runs here vary by up to 10 points). The rule above removes the ambiguity: mobile defaults, production build, median of five.

## What the trace showed (Phase 11 build, mobile, 4x CPU)

1. **LCP element and timeline.** The LCP element was the hero tagline paragraph (the headline lines were hidden at first by a GSAP `yPercent: 100`). Time to first byte was 20 ms and there was no resource load delay or load duration: the whole LCP was **element render delay** (about 0.7 s after the JavaScript arrived), because nothing paints until React has executed. FCP was 2.65 s.
2. **Where main-thread time went.** About 428 kB of JavaScript (140 kB gzipped) executed before first paint: React DOM, all sections, and GSAP, ScrollTrigger, CSSPlugin, Observer and Lenis (about a third of the bytes). Style and layout was the largest bucket (2.5 s simulated), driven by ScrollTrigger measuring every section, the building mounting about 300 SVG elements, and a second layout when the web fonts swapped in. Long tasks: 596 ms (JavaScript evaluation and first render) and 429 ms (building mount and refresh).
3. **Fonts.** Both fonts arrived about 400 ms after the first request (no preload), so text first painted in the fallback and re-laid out on swap.

## Fixes

1. **Motion layer moved off the critical path.** GSAP, ScrollTrigger and Lenis load in their own chunks (`gsapCore`, `lenis`) through `src/lib/gsap.ts`. `gsap` and `ScrollTrigger` there are forwards to the loaded module; `useGSAP` is a local hook that runs its callback in a gsap context after the chunk loads. Main chunk: 140 kB to 91 kB gzipped.
2. **`motionGate()`**: scroll-driven setup (Lenis, ScrollTrigger timelines, building mount, cursor) waits for the first input (pointer, wheel, touch, key, scroll), an anchor in the URL, or 8 s of idle. Nothing visible depends on it before then. Each setup step runs in its own task (`inOwnTask`) and each building stage builds its timeline in its own task, so the first scroll produces no task over about 20 ms (the module evaluation of the motion chunk itself is about 45 ms).
3. **Hero intro and loading line are pure CSS** (keyframes with `backwards` fill, so GSAP can take over for the scroll-linked layer without a conflict). The headline is plain HTML text in the first paint and the LCP text is never hidden.
4. **Fonts**: the two latin variable woff2 files are preloaded (`vite.config.ts` plugin, only those two), so first paint uses the real fonts and the swap relayout disappears.
5. **ProjectOverlay chunk** is requested only when a project is opened (it was loading at startup).
6. Vercel Web Analytics loads after `load` and idle, and not on localhost (the local `/_vercel/insights` request 404 made 29 e2e tests fail on `main`).

Size: `pnpm size` about 124.8 kB brotlied across all chunks (limit 180 kB).

## Not done / notes

- No `content-visibility` on sheets: the sheet stack and ScrollTrigger depend on exact section heights.
- Lighthouse numbers vary by machine; CI asserts the median of five against the targets in `lighthouserc.json`.
- The gate means a visitor who never interacts sees no building mount for 8 s. That is intentional: the window is hidden on the hero.

## Phase 14

Mobile median of five: performance 98, LCP 2256 ms, TBT 6 ms, CLS 0 (Phase 13: 98, about 2.26 s, 20 ms, 0). Desktop median of three: 100. `pnpm size`: 128.08 kB brotlied (124.8 kB before; limit 180 kB). The six project drawings are one lazy chunk (about 2 kB gzipped) fetched on the first hover or focus of a project row.

## Phase 14B

Mobile median of five: performance 98, LCP 2160 ms, TBT 82 ms, CLS 0 (Phase 14: 98, 2256 ms, 6 ms, 0; the TBT rise is run-to-run variation inside the 200 ms budget). Desktop median of three: 100. `pnpm size`: 128.26 kB brotlied (limit 180 kB).

## Phase 14C

Mobile median of five: performance 98, LCP 2157 ms, TBT 64 ms, CLS 0 (Phase 14B: 98, 2160 ms, 82 ms, 0). Desktop median of three: 100. `pnpm size`: 134.12 kB brotlied (128.26 kB before; limit 180 kB). The hero 3D house is a lazy chunk of about 17 kB (6 kB gzipped), requested after first paint and idle; the LCP element is still the headline. Update cost of the house at a 4x CPU slowdown: about 3 to 4 ms per update when the machine is quiet, at most 30 updates a second.

## Phase 14D

Mobile median of five: performance 99, LCP 2117 ms, TBT 4 ms, CLS 0 (Phase 14C build measured the same way on the same machine: 99, 2117 ms, 5 ms, 0). Desktop median of five: 100 (LCP 488 ms against 489 ms). The LCP element is still the hero headline. `pnpm size`: 138.08 kB brotlied (133.72 kB before; limit 180 kB). The house is still its own lazy chunk (29.8 kB, 11 kB gzipped, was 19 kB), requested after first paint and idle; the morph clock (`src/lib/morph.ts`) and the stage layer are in the main chunk (under 1 kB).

Update cost of the house (maths plus DOM writes, `data-frame-ms`) at a 4x CPU slowdown while it auto-rotates, median of eight one-second samples on a quiet machine: 3.5 ms at 1440x900, 3.4 ms at 390x844, 3.4 ms at 768x1024 (peaks up to 4.6 ms); the Phase 14C house cost about 1.8 ms the same way. Unthrottled it is 0.6 to 1 ms. It got there by formatting a vertex only when a visible face uses it, caching each path's class, opacity and `d`, dropping `vector-effect` (strokes are sized in CSS pixels instead), and setting the gizmo's fixed attributes once. Auto-rotate redraws at most 30 times a second.

## Phase 15A: release candidate (production build, median of five)

Measured on `vite preview` of the release-candidate build, mobile defaults (simulated Slow 4G, 4x CPU) and the desktop preset, Chrome headless, `node scripts/lh-median.mjs <preset> 5`. Raw output: `docs/review/phase-15a/lh-mobile.txt` and `lh-desktop.txt`.

| Metric         | Mobile | Desktop | Target                      |
| -------------- | ------ | ------- | --------------------------- |
| Performance    | 98     | 100     | mobile >= 95, desktop >= 98 |
| Accessibility  | 100    | 100     | 100                         |
| Best practices | 100    | 100     | 100                         |
| SEO            | 100    | 100     | 100                         |
| FCP            | 1.36 s | 0.33 s  |                             |
| LCP            | 2.26 s | 0.49 s  | <= 2.5 s                    |
| TBT            | 0 ms   | 0 ms    | <= 200 ms                   |
| CLS            | 0      | 0       | <= 0.01                     |

The five mobile runs scored 97, 98, 98, 99 and 99. Earlier the same day (before the last test-only changes) the median of five was 99 with LCP 2.10 s; the spread between runs on this machine is about two points and 150 ms of LCP. The JavaScript budget (`pnpm size`, brotli, all chunks including the lazy house chunk) is 145.47 kB against 180 kB. The new no-JavaScript building is inlined in `index.html` (about 4.6 kB before compression), outside the JavaScript budget.

## Realistic building: rendered pictures instead of the drawing

Production build, mobile defaults, median of five, both builds measured in turn on the same machine (24 December 2026).

| Metric              | Before (drawing) | Now        |
| ------------------- | ---------------- | ---------- |
| Performance, mobile | 93               | 98         |
| LCP, mobile         | 3.16 s           | 2.27 s     |
| TBT, mobile         | 21 ms            | 14 ms      |
| Requests at start   | 19               | 12, 221 kB |

What changed:

1. **Nothing below the fold is fetched before the first input.** On phones the browser fetched eight gallery photos (700 kB) straight after the first paint, which had taken LCP past its 2.5 s limit. The photos and the building's own chunk (46 kB, with the list of its pictures) now wait for `useFirstInput()`.
2. **The pictures arrive as they are needed.** One set is loaded, four pictures at a time, in scroll order: `narrow` 1.0 MB on phones, `wide` 2.7 MB, `fine` 4.4 MB on dense large screens. The car and people (0.35 MB) load when Services is reached, on wide screens only.
3. **Decoding is off the main thread.** Drawing an `<img>` for the first time decodes it on the main thread and stopped the scroll. `scene/player.ts` keeps the downloaded files and decodes only those round the current step with `createImageBitmap`; each frame redraws only the area that changes.
4. **No per-frame custom property on the root element.** `--page-progress` and the morph's properties were inherited by every element, so each scroll frame restyled the page: 3450 ms of style work over one scroll through the page, 111 ms after moving them to the elements that use them.

Scrolling through the build on the production build: desktop 60 frames a second in both directions (95th percentile 17 ms); a phone at a 4x CPU slowdown 17 ms median and 33 ms at the 95th percentile. The long tasks that remain at the hero hand-over belong to the 3D house. `pnpm size`: 150.44 kB brotlied against 180 kB; the pictures are not part of it.

## The realistic hero house

Production build, mobile defaults, median of five: performance 97, LCP 2.26 s, TBT 132 ms, CLS 0, all other categories 100. The house is requested after the first paint and idle, so the largest element is still the headline. Its files are 0.6 to 0.8 MB (mesh 0.19 MB, baked light 0.21 MB or 0.37 MB on large and dense desktop screens, plants 0.18 MB); they are pictures and data, not part of the JavaScript budget.

A machine that cannot keep up draws fewer pixels (`MOTION.model3d.qualities`) and, if that is not enough, turns the house at `easyFps`, so the page stays quick. One without a graphics card (`drawsOnProcessor` in `renderer.ts`) starts that way. A drag and the scroll are always followed at full speed.
