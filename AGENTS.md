# Agent Instructions — RC Constructions

All non-Claude AI agents working in this repository must strictly adhere to the project rules and standards defined in the canonical guide:
👉 **Read and follow [CLAUDE.md](CLAUDE.md) before performing any work.**

## Content and Launch Law

Company facts only in `src/content/company.ts` (null hides the element; never invent a fact). No guarantee-style claims (`src/content/claims.ts`). One canonical URL in `src/config/site.json`. Sample contact details are flagged and listed in `docs/BEFORE-GOING-LIVE.md`. After a deploy run `node scripts/check-live.mjs`.

## Performance Law

GSAP, ScrollTrigger and Lenis load lazily through `src/lib/gsap.ts` after the first input; first paint is CSS only. Measure the production build with `node scripts/lh-median.mjs mobile 5` (see `docs/PERFORMANCE.md`). Targets: mobile performance >= 90, LCP <= 2.5 s, TBT <= 200 ms, CLS <= 0.01.

## Story Sync Law

Section order, the stage map and the sync rules live in `docs/BUILDING.md` section 3 and `src/data/stages.ts`. Never reorder sections or change an id without updating both and `e2e/phase-14.spec.ts`. Process steps 01-03 complete the foundation, 04 structure, 05 envelope, 06 fit-out; lit windows never appear before the Work delivered headline is centred. The building must never finish a part before its text is centred, and reverse scrolling must un-build exactly.

## Hero Model Law

The hero house is modelled and lit in Blender (`scripts/site-render/house.py`, `hero.py`, `pack_hero.py`) and drawn by our own small WebGL 2 renderer in a lazy chunk (`src/components/HeroModel/`); never add a 3D or animation library, and never edit `src/assets/hero/` by hand. It always turns, has no buttons, and after a drag carries on from where it was left. Keep the morph (`src/lib/morph.ts`, `view.ts`) a pure function of the scroll so it reverses exactly: front, landing on the building's footprint, then apart piece by piece, top first. Keep it clear of the headline, dark enough for text at 4.5:1 below 1024 px once it comes apart, keep the space key as pause and a 2 px ink focus ring, and no turning, easing or morph under reduced motion.

## Release Candidate Law (Phase 15A)

Sample content must be marked on the page (contact details, retention period, "Draft, pending legal review." on the legal pages) and listed in `docs/CONTENT-STATUS.md`; run `node scripts/check-links.mjs` before a release (no dead links, and `mailto:`, `tel:` and WhatsApp links must match `company.ts`). No-JS shows a still picture of the house and of the finished building (`index.html`). Below 1024 px the building behind the text has fainter fine lines and is never changed by what scrolls over it, and the house dims only while it comes apart. Deploy, DNS, GitHub and Vercel settings belong to Phase 15B and need the owner's approval.

## The Three Rules That Matter Most

1. **Never Start Unrequested Phases**: Only implement the current, explicitly requested phase. Do not build forward into upcoming milestones.
2. **Strict Design Token Discipline**: Never use Tailwind, UI component libraries, inline design styles, or raw hex colors. All visual attributes must reference design tokens in `src/styles/tokens.css` per `docs/DESIGN.md`.
3. **Flawless Quality Gates**: Every task must pass `pnpm check` and `pnpm test:e2e` with zero errors and zero warnings before completion. Never disable lint or type checks.
