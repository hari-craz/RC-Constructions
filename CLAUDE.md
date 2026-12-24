# RC Constructions — AI Engineering Guide

Single-page scroll-driven portfolio site where a building is progressively constructed as the visitor scrolls.

## Stack

- Node >=22, pnpm 10, React 19, Vite, TypeScript strict (pinned to `~5.8`)
- Hand-written CSS driven by design tokens in `src/styles/tokens.css` (No Tailwind)
- Self-hosted fonts: Big Shoulders Display (headings), Newsreader (body)
- Animation & Scroll: GSAP ScrollTrigger driven by Lenis smooth scroll
- Testing: Vitest (unit/DOM), Playwright (E2E + Axe a11y)
- Quality & DevOps: ESLint (pinned to `^9`), Prettier, Stylelint, Knip, Size-Limit, Docker, GHCR, Vercel

## Core Commands

- `pnpm dev` — Start Vite local dev server
- `pnpm build` — Typecheck and build production bundle
- `pnpm preview` — Preview production build locally
- `pnpm typecheck` — TypeScript verification (`tsc -b`)
- `pnpm lint` / `pnpm lint:fix` — ESLint verification and autofix
- `pnpm lint:css` — Stylelint verification
- `pnpm format` / `pnpm format:check` — Prettier verification and formatting
- `pnpm test` / `pnpm test:watch` — Vitest unit and DOM tests
- `pnpm test:e2e` — Playwright end-to-end smoke & accessibility suite
- `pnpm knip` — Detect unused files, exports, and dependencies
- `pnpm size` — Verify JS bundle size against 180 kB budget
- `pnpm check` — Complete CI verification suite (runs all checks and build)
- `pnpm docker:build` — Build production unprivileged Docker image
- `pnpm docker:run` — Run local container on port 8080
- `pnpm docker:dev` — Run dev container with live reload
- `pnpm compare:headers` — Verify header alignment between vercel.json and nginx.conf

## Motion Engineering Rules

1. **No Rogue GSAP**: Never call `ScrollTrigger.create` or `gsap.to` outside `useGSAP` or a dedicated hook with explicit cleanup.
2. **Motion Token Discipline**: All numerical values animated by GSAP or consumed by scroll engines must reside in `src/lib/motion.ts`. Never use magic numbers in animation callbacks.
3. **Reduced Motion Law**: Every animated feature must provide an explicit, graceful `prefers-reduced-motion: reduce` fallback path and a corresponding E2E verification test.
4. **No `100vh`**: Never use `100vh` in CSS or JS layouts. Always use `100dvh` or `100svh` to avoid viewport layout jumps on mobile browsers.

## DevOps & Deployment Rules

1. **Hosting**: Vercel Git integration exclusively. No Vercel deploy workflow or `VERCEL_TOKEN`.
2. **Container**: Multi-stage unprivileged Nginx on port 8080 (`/healthz` endpoint).
3. **CI Gate**: Branch protection requires the unified `ci-pass` aggregate check and security checks.
4. **Version Pins**: Never bump `typescript` to 7 or `eslint` to 10 until plugin ecosystem matures.

## Performance Rules

1. **GSAP, ScrollTrigger and Lenis are lazy**: import `gsap`, `ScrollTrigger` and `useGSAP` only from `src/lib/gsap.ts` (forwards to the `gsapCore` chunk, loaded after the first input via `motionGate()`). Never import `gsap` or `lenis` directly elsewhere.
2. **First paint is CSS only**: the hero intro and loading line are CSS; nothing above the fold waits on the motion chunk.
3. **Nothing below the fold loads before the first input**: the building chunk and the gallery photos wait for `useFirstInput()` (`e2e/gallery.spec.ts` checks it).
4. **No per-frame custom property on the root element**: it restyles the whole page. Set it on the element that uses it (`followMorph`).
5. **Split setup into small tasks** (`inOwnTask`); no task over about 50 ms on first scroll.
6. **Measure the production build**: `node scripts/lh-median.mjs mobile 5` (see `docs/PERFORMANCE.md`). Targets: mobile performance >= 90, LCP <= 2.5 s, TBT <= 200 ms, CLS <= 0.01.

## Content Rules

1. **Company facts live only in `src/content/company.ts`.** A missing fact is `null` and the element is hidden (`hasContent`); never invent a year, licence, figure, quote, client or address, and never show "20XX", "XX" or "to come" in body copy.
2. **No absolute or guarantee-style wording** (`src/content/claims.ts`; tests fail on it). Use factual, process-based statements.
3. **One canonical URL**: `src/config/site.json`. Meta tags, sitemap, robots, security.txt and JSON-LD are generated from it (`vite.config.ts`, `src/lib/siteFiles.ts`).
4. Sample contact details are flagged (`contact.isSample`) and listed first in `docs/BEFORE-GOING-LIVE.md`.
5. New pages: Vite inputs (`privacy.html`, `terms.html`), no router. Console must stay clean (`e2e/phase-13.spec.ts`).

## Layout & Building Rules

- One 12-column grid: text in columns 1-5, fixed site window (constant formwork) in columns 6-12; below 1024 px a fixed full-screen building layer behind the text (no band, no slide-over). Details in `docs/BUILDING.md` and `docs/DESIGN.md` section 8.
- No section labels, eyebrows, codes or uppercase micro-labels. Sheets are labelled by their headline (`<section>-heading`).
- The building is a rendered picture, not a drawing: 44 build states modelled in Blender (`scripts/site-render/`), packed to `src/assets/site/` and played on a canvas (`src/components/Building/scene/`). Never edit the packed files by hand; change the model, render and pack again (`docs/BUILDING.md` section 2).

## Story Sync Rules (Phase 14)

- Page order: Hero, About (`#foundation`), Gallery (`#gallery`), Construction process (`#fitout`), Work delivered (`#completion`), Services (`#structure`), Projects (`#envelope`), Founder, Contact. Ids never change. `src/data/stages.ts` is the one source for order, stage map and nav labels.
- The building follows the text: ranges are bound to section bounding boxes (`src/components/Building/stageSync.ts`), a part never finishes before its text is centred, the next never starts before the previous completes, and reverse scroll un-builds exactly. Details and the published `data-stage-progress` attributes are in `docs/BUILDING.md`.
- Step map: steps 01-03 complete the foundation, 04 structure, 05 envelope, 06 fit-out, then Work delivered (rooftop, sign and dimensions, then evening and lit rooms once its headline is centred), then Services (outside works) and Projects (garden), so the building never stands still beside the text. Which picture belongs to which part, and its share of the scroll, is in `scripts/site-render/states.py` and packed into `scene.json`; `scene/timeline.ts` must stay a pure function of the parts' progress. Below 1024 px the reading position is the upper part of the screen (`MOTION.stageLayer.readingShare`). The foundation is framed by the site camera (`MOTION.building.siteCamera*`).
- Site life: on wide screens a car drives past and two people walk while Projects is in view (`scene/useSiteLife.ts`, sprites from `scripts/site-render/life.py`, tokens in `MOTION.siteLife`). A "Pause movement" button stays with it; no movement under reduced motion or below 1024 px. Nothing in the last four build states may stand in front of the pavement or the road.
- Gallery (shown as "What we built"; id and code names stay `gallery`): full width, above the site window (`--z-gallery`), and never a pinned sheet (it would cover every sheet after it). The process steps start building only once their sheet comes into view. Photos and row layout are in `src/content/gallery.ts`; a click opens a native `<dialog>` viewer.
- Projects: no grey slot; the right-hand window shows the active row's cover photo with an opacity-only fade (wide screens only; below 1024 px the rows carry the photos). Photos are WebP files in `public/projects/<slug>/`; full-resolution originals stay in the git-ignored `photo-originals/`. Project names are descriptions until the company supplies real ones; unsupplied facts are `null`. The drawer covers only the window region on desktop and is a full-screen sheet on phones.
- Header: a sentence-case section indicator (links from 1280 px, a button and dialog below). No all-caps, amber, arrows or numbering.
- Placeholders are quiet frames with crop marks and one sentence-case line. Focus on form fields is a 2 px ink outline, 2 px offset and a thicker bottom border, never amber.

## Hero House Rules

- The hero shows a realistic model of the original two-storey house: modelled as pieces and lit in Blender (`scripts/site-render/house.py`, `hero.py`), packed by `pack_hero.py` to `src/assets/hero/`, drawn live by our own WebGL 2 renderer (`src/components/HeroModel/`). No 3D library, no new dependencies. Never edit the packed files by hand (`docs/BUILDING.md` section 6). It is its own lazy chunk, requested after first paint and idle; never import it statically.
- It always turns by itself and has no buttons. A drag takes over, and after it the house carries on turning from where it was left (no pause, no reset). Arrow keys turn and tilt, space pauses (WCAG 2.2.2). Tokens live in `MOTION.model3d`; the tilt is limited because the garden has no underside.
- The morph (`src/lib/morph.ts`, `HeroModel/view.ts`, `MOTION.morph`): a pure function of the scroll. The house turns its front, lands on the building's ground line and footprint as seen by the site camera (`siteTarget`, `MOTION.building.siteCamera`), comes apart piece by piece, top first, and the foundation begins where it stood. Never write morph state anywhere but from the scroll position; it must reverse exactly. The widget is `inert` once the hero is behind.
- The house never stands under the letters of the headline and is never cut off at any turn or tilt; `view.test.ts` checks this on the real model.
- Below 1024 px it stands in the fixed layer behind the text, keeps its full tone until it comes apart and is darkened only then (`dimAt`). The building uses its own dimmed set of pictures (`narrow`, toned down in `pack.py`), so limewash and concrete text keeps 4.5:1 over any pixel of it, lit rooms included; Work delivered blocks sit on flat opaque plates; no translucency, blur or gradient in CSS anywhere. `e2e/phase-14d.spec.ts` samples the pixels behind every text block. Never hide or restyle parts of the building according to the text over them; doing that made them blink while scrolling.
- Reduced motion: no turning, intro or morph; a drag and the keys still work; the house is swapped for the building. No WebGL 2: `still.webp`. No JavaScript: `index.html` shows `still.webp` and the last building picture in `<noscript>` blocks (`StaticBuilding.css`; `scene/assets.test.ts`); `e2e/phase-15a.spec.ts` checks it.
- Browser tests: `e2e/hero-house.spec.ts` with `e2e/helpers/hero.ts`.

## Folder Map

- `src/app/` — Application providers, scroll controller, layout wrappers
- `src/sections/` — Discrete portfolio sections (Hero, About, Services, Projects, Process, Completion, Founder, Contact)
- `src/components/` — Shared, reusable UI primitives (LoadingLine, SurveyCursor, ProjectOverlay, Sheet, etc.)
- `src/content/` — Typed content schemas and datasets (`types.ts`)
- `src/hooks/` — Custom hooks (motion preferences, measurements, scroll)
- `src/lib/` — Utilities, GSAP & Lenis orchestration
- `src/styles/` — Design tokens (`tokens.css`) and global reset/foundations (`base.css`)
- `src/assets/` — Static SVGs, diagrams, textures; `src/assets/site/` holds the packed building pictures (generated)
- `e2e/` — Playwright test specs (`helpers/site.ts` reads what the building's canvas really shows)
- `scripts/site-render/` — The building site as a Blender model in Python, its renderer and the picture packer
- `docs/` — Architectural specs, design system law, deployment guide, phase tracker
- `.github/workflows/` — CI, Lighthouse, Docker release, Security, and Release-Please pipelines

## Strict Phasing Rule

**NEVER start a phase that was not asked for.** Build only what is requested for the active phase.

## Definition of Done

- `pnpm check` passes with 0 errors and 0 warnings.
- `pnpm test:e2e` passes cleanly on all configured viewports.
- All code complies with `docs/DESIGN.md`, `docs/ARCHITECTURE.md`, and `docs/DEPLOYMENT.md`.
