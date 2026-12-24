# RC Constructions — The Building (`docs/BUILDING.md`)

The building is the protagonist. It is one realistic picture of a building site in a fixed "site window" beside the text column. The site is modelled and rendered in Blender (`scripts/site-render/`), one picture for each step of the build, and the website plays those pictures as the visitor scrolls (and takes the building apart again when they scroll back).

## 1. Layout: site window and page grid

One 12-column grid governs the page (`src/components/SheetStack/SheetStack.css`, `tokens.css`):

| Zone        | Desktop (>= 1024 px)                                                                                                    | Mobile / tablet (< 1024 px)                          |
| ----------- | ----------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------- |
| Text column | Columns 1-5 (5/12). Content is centred in the zone, max `--text-column-max` (40rem), never closer than the page gutter. | Full width, max 44rem, left aligned.                 |
| Site window | Columns 6-12 (7/12 = 58.33%), fixed, `top: 0`, full `100dvh`, constant `#232622` surface.                               | The whole screen (`100svh`), fixed, behind the text. |

- The window never changes colour. Sheets (limewash or concrete) slide over the left; the window is layered above them (`--z-site-window`) and is `pointer-events: none`.
- `--column-left` is the left edge of the text column; the header logo and the Hero text align to it.
- The window is shown from Foundation to Completion (`isSiteWindowVisible` in `src/data/stages.ts`). Hero (plan view), Founder and Contact use the full width.
- Sheets carry no labels. Each section's headline (`id="<section>-heading"`) names the landmark.

## 2. The picture

### What is drawn

- One four-storey building on a plot in late afternoon sun: the empty plot, the dig, footings, the frame on its formwork, brick behind a scaffold, plaster, glazing, balconies, the roof terrace and the company's sign. Then evening falls, the rooms light up, and drains, boundary wall, gate, paving and garden follow. There are 44 build states, listed in order in `scripts/site-render/states.py` with the scroll part that plays each of them, how it arrives (a soft edge moving up, down, left or right, or a fade) and its share of that part's scroll.
- Everything is original and made in code: building, ground, plants, vehicles, tools and people. No stock models, textures or photos.
- **Drawing units.** One unit is 28 mm on the front of the building, the same units the old line drawing used. `src/components/Building/geometry.ts` and `scripts/site-render/kit.py` hold the same numbers, and the site camera keeps the front of the building square to the picture, so the hero house lands on the footprint and the dimension lines measure the right edges.
- The pictures cover 1400 by 1420 units (`COVER`). `Building.css` places them so that the view (`VIEWBOXES`: 1020 by 820 units on wide screens, 840 by 820 below 1024 px) fits the window and the picture always reaches both sides; `sceneScale` in `geometry.ts` is the same sum for the scripts and tests. The house takes about 78% of the window width on desktop and about 95% of a phone screen. The sky and the earth fade into the window's own colour at the top and bottom.

### How the pictures are stored

`scripts/site-render/pack.py` writes three sets to `src/assets/site/` and lists them in `scene.json`:

| Set      | Pixels per unit | Used for                                                                       |
| -------- | --------------- | ------------------------------------------------------------------------------ |
| `wide`   | 1.25            | The site window beside the text.                                               |
| `fine`   | 1.75            | The same window on dense or very large screens (`sceneSetFor` in `assets.ts`). |
| `narrow` | 0.93            | The layer behind the text below 1024 px, dimmed so light text stays readable.  |

Five pictures of a set are stored whole. Every other step holds only the area that changed since the step before it, with soft transparent edges, so a set weighs a little over half of what 44 whole pictures would: `narrow` 1.0 MB, `wide` 2.7 MB, `fine` 4.4 MB. Only one set is ever loaded, a few pictures at a time, once the visitor starts to scroll.

The `narrow` set is dimmed to a set brightness (`limit` in `pack.py`), and the packer checks the compressed file as well: compression can make lamps and edges brighter again, which once cost a line of text its 4.5:1 in Firefox.

### How they are played

- `scene/timeline.ts` turns the progress of the nine scroll parts into a position (step `index` complete, the next one shown by the share `t`). It is a pure function, so scrolling back un-builds exactly.
- `scene/player.ts` draws that position on one canvas: the last complete step, and the next one behind its soft edge. Pictures load four at a time in the order they are needed; until one has arrived the building waits at the last step that can be shown. Every picture is kept as it was downloaded; only those round the current step are decoded (`nearby`), off the main thread.
- `scene/useScene.ts` connects the two, moves the site camera and publishes the step that is really on screen as `data-scene` and `data-scene-share`.
- The amber dimension lines are an SVG over the canvas in the same units, each on a wider dark edge so it keeps 3:1 over any part of the picture. They are hidden below 1024 px, where they would sit behind text.
- The page itself stays flat: no gradients, filters, shadows or translucent colour in CSS. The light and shade are in the pictures.

### Changing the picture

Blender 5.3 and Python 3 with `numpy` and `opencv-python` are needed; neither is part of the website's build, which only uses the packed files. Render to a folder outside the repository.

```bash
# See one state quickly, or part of it (drawing units)
blender --background --factory-startup --python scripts/site-render/render.py -- --out <folder> --states slab2 --scale 0.5 --samples 16
# 1. Every state small, to find what each one changes
blender --background --factory-startup --python scripts/site-render/render.py -- --out <small> --states all --scale 0.55 --samples 16
python scripts/site-render/changes.py --renders <small> --out changes.json
# 2. Every state at full size, only where it changes
blender --background --factory-startup --python scripts/site-render/render.py -- --out <large> --states all --scale 1.75 --samples 48 --changes changes.json
# 3. The car and the people that move
blender --background --factory-startup --python scripts/site-render/life.py -- --out <life>
# 4. Pack everything for the website
python scripts/site-render/pack.py --renders <large> --life <life>
```

| File                                              | Holds                                                                     |
| ------------------------------------------------- | ------------------------------------------------------------------------- |
| `states.py`                                       | The build states, in order. Shared with the packer.                       |
| `building.py`, `plot.py`                          | The house; the ground, pit, street, boundary and drains.                  |
| `works.py`, `garden.py`                           | Crew, machines, deliveries and fences; planting and outdoor lamps.        |
| `machines.py`, `plants.py`, `people.py`, `car.py` | The models those two place on the site.                                   |
| `materials.py`, `kit.py`, `stage.py`              | Materials; coordinates and helpers; sky, sun, camera and render settings. |
| `live.py`                                         | Plays the saved model inside an open Blender window.                      |

Rules that keep it working: an object is on site from the state it is `born` in until the state it `dies` in, and nothing else depends on the state. Nothing may stand in front of the pavement or the road in the last four states, because the moving people and car are drawn over the picture. After packing, run `pnpm test` and the building e2e specs.

## 3. Section order and stage map (Phase 14)

The text and the building tell one story. Section ids never change (old links keep working); only the order did.

| Page order | Section (id)                     | Window | The building draws                                                             |
| ---------- | -------------------------------- | ------ | ------------------------------------------------------------------------------ |
| 1          | Hero (`#hero`)                   | no     | Survey plan view; it fades out, then the window slides in.                     |
| 2          | About (`#foundation`)            | yes    | The dig, in three depths, then its depth is measured.                          |
| 3          | Construction process (`#fitout`) | yes    | Six steps, each its own scrubbed part (below).                                 |
| 4          | Work delivered (`#completion`)   | yes    | Roof terrace, the company's sign, dimension lines, then evening and lit rooms. |
| 5          | Services (`#structure`)          | yes    | Outside works under work lights: drains, boundary wall, gate, road, paving.    |
| 6          | Projects (`#envelope`)           | yes    | Garden, trees, lamps, a passing car and people, or the hovered row's photo.    |
| 7          | Founder (`#founder`)             | no     | Full width.                                                                    |
| 8          | Contact (`#contact`)             | no     | Full width.                                                                    |

Process step to building part (`PROCESS_STEP_STAGES` in `src/data/stages.ts`, changed in Phase 14B because steps 1 to 3 describe pre-construction work and the structure should not appear before the building starts):

| Section or step                               | Part drawn                                                                                     |
| --------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| About                                         | `foundation:0` the pit is dug in three depths, then measured                                   |
| Process steps 01 to 03                        | `foundation:1` footings, columns and tie beams, ground slab (complete at step 03)              |
| Process step 04                               | `structure:0` backfill, then columns, formwork and slab, floor by floor                        |
| Process step 05                               | `envelope:0` scaffold, brick from the ground up, plaster from the top down                     |
| Process step 06                               | `fitout:0` glazing, the scaffold comes down, railings and screens, the entrance                |
| Work delivered, until its headline is centred | `completion:0` roof terrace and the company's sign, then the height and width are measured     |
| Work delivered, headline centred onward       | `completion:1` evening, then the rooms light up (never before the headline is centred; tested) |
| Services                                      | `external:0` drains, boundary wall, gate, road and paving                                      |
| Projects                                      | `landscape:0` lawn, planting, trees, lamps; complete when Projects has been scrolled through   |

There are nine scrubbed parts in all: foundation 2, structure 1, envelope 1, fit-out 1, completion 2, external 1, landscape 1. The step copy was not changed.

### Site camera

While the foundation is built the picture (`.building-scene`) is lifted by `MOTION.building.siteCameraLiftDesktop` or `...Phone` (drawing units), so the pit fills the middle of the window instead of the bottom. It settles to the resting frame across process step 04 as the columns rise (a scrubbed `{k}` proxy writes the transform). Under reduced motion the foundation is shown lifted and every later stage at rest, with no movement between them.

### Life on the finished site

From 1024 px, while Projects is in view, a car drives past and two people walk along the pavement. They are sprite sheets rendered from the same scene in the same evening light (`scripts/site-render/life.py`, `src/assets/site/life.json`), drawn on their own canvas strip by `scene/life.ts`; the car is seen from a new angle at every place along the road and the feet follow the ground covered. `useSiteLife` runs them on a loop of its own, not on the scroll, with the tokens in `MOTION.siteLife`. A "Pause movement" button stays with it. Nothing moves under reduced motion, below 1024 px or while a project photo is shown.

### Sync rules

Ranges are bound to section bounding boxes (`src/components/Building/stageSync.ts`: `sheetTop`, `centreScroll`, `sheetEndScroll`), not to fixed scroll distances, so a change in copy length cannot desynchronise them.

1. A part never finishes before its text is centred in the reading area (the viewport centre on desktop; below 1024 px the upper part of the screen, `MOTION.stageLayer.readingShare`, 34%); the Process sheet has room below step 06 so every step can reach it.
2. A part never starts before the previous one is complete (ranges are contiguous: each starts where the last ended).
3. The building is never static for more than one step-height of scroll while a mapped section scrolls.
4. Reverse scrolling un-builds exactly (scrubbed, no snap), and anchor jumps land on the same state as scrolling there (function-based `start` and `end` with `invalidateOnRefresh`).

State is published on the window for tests and styles: `data-stage` (the stage in progress), `data-stage-progress` (0-1 within it), `data-build-progress` (0-1 overall), `data-part-progress` (nine comma-separated values), `data-scene` and `data-scene-share` (the step really on the canvas), `data-preview`, and `data-static` under reduced motion. The header takes its window colours only when the window has fully arrived (`data-window-in` on `<html>`).

### Hero to building morph (Phase 14D)

`m` runs 0 to 1 while the About sheet arrives over the hero (`src/lib/morph.ts`; it is a pure function of the scroll position, so it reverses exactly and an anchor jump lands in the right state). It is published as `data-morph-progress` on `<html>`; `--morph-backdrop` and `--morph-hero-text` are set on the backdrop and the hero text themselves (`followMorph`), because a value on the root restyles the whole page on every frame. All shares below are `MOTION.morph`.

1. 0 to `frontEnd`: auto-rotate has stopped and the house eases to its front elevation (all angles 0, orthographic).
2. `landStart` to `landEnd`: it scales and moves (`landing()` in `src/lib/model3d/render.ts`) until its ground line and width equal the building's ground line and footprint on screen (`src/lib/siteTarget.ts`, the same maths as `Building.tsx` and the site camera at its first frame). Its palette steps one tone darker and its ink turns to steel (`recolourStart` to `recolourEnd`, `--hm-mix`).
3. `windowStart` to `windowEnd`: desktop, the site window slides in from the right; below 1024 px the drawing appears behind the text. On desktop the house moves from the hero to a fixed layer above the window (`.stage-house`, one DOM move of its scene group) when the morph begins, so it can land over the window.
4. `dissolveStart` to `dissolveEnd`: top first, class by class (roofs, upper storey, ground storey, porch; `MOTION.model3d.dissolveWindows`), each by opacity and a small downward settle (`dissolveSettleMetres`). The plinth stays.
5. The foundation begins when the dissolve is complete (`foundationRange` starts at the About sheet's top). The plinth fades over `plinthFadeViewport` of scroll as the pit is dug where it stood, and the layer is then hidden.

Controls fade first (`controlsFadeEnd`) and the widget is `inert` once the hero is behind, so the house can no longer be handled. Reduced motion: no morph; `m` is 0 while the hero is in view and 1 once it has left, and the house is swapped for the building with no animation. No JavaScript: the static house stays in the hero and the finished building follows it as a picture (section 3b).

## 1b. The full-bleed background below 1024 px (Phase 14D)

- Layers, back to front: backdrop (`.stage-backdrop`, `--z-stage-backdrop`), building (`.building-site-window`, 100svh, transparent), house (`.stage-house`), then the sheets (`--z-sheet`), then the header. All decorative layers are `aria-hidden` with `pointer-events: none`; only the hero stage (inside the hero) takes drag and keys, and only while the hero is in view.
- The backdrop turns from the hero's concrete to formwork (`backdropStart` to `backdropEnd`), after the hero text has faded (`heroTextFadeStart` to `heroTextFadeEnd`), so no text sits on a mid-grey.
- Sheets are plain blocks in the page flow (no pinning, slide-over, radius or dim); About, Process, Work delivered, Services and Projects are transparent with light ink (`.sheet-stage`). Founder and Contact stay opaque light sheets.
- Legibility without gradients, blur or translucency: the `narrow` pictures are dimmed when they are packed (`tone_down` in `pack.py`), highlights more than shadows, until no pixel is brighter than a relative luminance of 0.074. Limewash and concrete text therefore keeps at least 4.5:1 over any pixel at any time, lit windows included. Work delivered blocks still sit on flat opaque formwork plates (`--stage-plate`), and so does the Services title.
- `e2e/phase-14d.spec.ts` samples the pixels behind every visible text block (text hidden, page screenshot) at 390x844 and 768x1024 from the end of the hero to the end of Projects: body text 4.5:1, large text 3:1.
- At 1024 px and above (including a tablet in landscape) the desktop layout applies; at 1023 and below the layer applies. `e2e/phase-14d.spec.ts` checks the switch and a portrait to landscape turn.

## 3b. Release candidate changes (Phase 15A)

- **Text over the building (below 1024 px).** The whole picture stays behind the text and nothing in it depends on where the text is. An earlier version hid parts lying under a line of text, which made them blink on and off while scrolling; do not bring it back. `e2e/phase-15a.spec.ts` fails if the picture changes while text scrolls over a finished building.
- **Phone house tone.** The house is drawn at the full tones of the window palette until the dissolve starts. `--hm-dim` (0 to 1, written by `ModelController.applyMix` from the morph) takes every fill and stroke to its muted tone during the dissolve (`MOTION.morph.dissolveStart` to `dimEnd`). It is 0 in the hero, so the hero is unchanged, and it goes back exactly on reverse scroll.
- **Phone control strip.** Up to 640 px: Turn, Tilt, Reset, Auto-rotate and More (`HeroModel.tsx`). More opens Turn left, Tilt down, Roll left and Roll right. Roll is also a two-finger twist. Wider screens keep all eight controls.
- **No JavaScript.** The static house is inlined from `index.html` at build time. The finished building is the last picture of the `wide` set in a `<noscript>` block, styled by `StaticBuilding.css`; a unit test fails if its file name or size no longer match `scene.json`.

## 4. Motion architecture

- The building is a chunk of its own, with the list of its pictures. `App.tsx` loads and mounts it once `useFirstInput()` turns true (first input or an anchor in the URL). `Building.tsx` builds one scrubbed timeline per part, each in its own task (`inOwnTask`), with `scrubPart(key, range, build)`. All three of GSAP, ScrollTrigger and `useGSAP` come from `src/lib/gsap.ts`; there is one `useGSAP` hook.
- The parts' timelines mostly hold no tweens: their progress is published, and `scenePosition` turns it into a picture. Only the dimension lines, the site camera and the fade-in of the car and people are tweened. Use `fromTo` for those, so each start state is applied up front.
- All durations, shares and offsets are in `MOTION.building`, `MOTION.scene` and `MOTION.siteLife` (`src/lib/motion.ts`), the house and window shares in `MOTION.model3d` and `MOTION.morph`.

## 5. Tests

`e2e/phase-14.spec.ts` covers section order, the four sync rules by sampling the whole page every 40 px (desktop and phone), reverse scrolling, anchor jumps, reduced motion, the Projects preview and drawer, the header indicator at 390, 768, 1024, 1280, 1440 and 1904 px, form focus and the photo placeholders. `e2e/phase-11.spec.ts` and `e2e/phase-12.spec.ts` (no broken images, no `//` or placeholder text, quiet portrait slot, readable disabled send button, centred wide layouts) check window size and constant surface, the mobile layer, stage state per part, lit rooms, reduced-motion state, contrast of the dimension lines, no labels, one headline per section, no text under 14 px or uppercase micro-labels, sheets never crop content, amber allowlist and header contrast. `src/styles/banned-patterns.test.ts` checks banned CSS patterns and the amber allowlist in source.

Assertions changed in Phase 14 because they asserted behaviour the brief replaced: the old "each stage complete at its anchor" (now: complete where its part ends), the grey preview slot, "first project active by default", the "Drawing to come" label (now "Site photo to come"), and the reduced-motion "finished building at `#foundation`" (now: the stage of the section in view).

## 6. How the house is drawn, and how to edit it safely (Phase 14E)

The house is correct at every angle because its draw order is not computed per frame from depths but
read from a binary space partition (BSP) built once from the source geometry.

- **Source** (`src/lib/model3d/house.ts`, `buildHouseSource()`): metres, front is +z. Faces have a role.
  `solid` faces belong to a convex solid and are wound outward; a `board` is a free-standing thin face
  (the fascia boards); `detail` faces (decals: window frames, glass, doors, trim; hairlines: siding,
  shingles, mullions) lie on a solid face of their own solid and carry its facing. Each solid has a build
  window (the intro) and a dissolve class (the morph). The source is not shipped.
- **Build** (`pnpm model:bsp`, `scripts/build-model-bsp.mjs`, builder in `src/lib/model3d/bsp.ts`, Node
  built-ins only; Node strips the types): writes `src/lib/model3d/house.bsp.json` (about 40 kB, compact
  numbers, loaded by `houseModel.ts` with no work at load). `pnpm test` fails if the file differs from a
  fresh build, so the two never drift. Steps: (1) trim: the part of a solid's face that lies inside
  another solid is cut away (the porch roof ends at the bay and wall, the cross gable meets the main roof
  along the valley); an interface between two solids is dropped unless the other solid is taken down
  first (so the plinth keeps its top); (2) attach: every decal and hairline is attached to the face it
  lies on and clipped to each piece of it, so it is always drawn with its face; (3) partition: pieces are
  split by the planes of other pieces (a handful of splits: the splitter is chosen among the largest
  pieces to cut the fewest others).
- **Draw** (`render.ts`, `buildFrame`): walk the tree from the eye (far side first); a node's pieces are
  drawn only if they face the eye (back-face culling is the side of the plane the eye is on), each
  followed at once by its detail. Pieces cut by the partition have a seam, not an edge: they are a fill
  whose stroke is its own colour (no anti-aliasing crack) plus a stroke-only path of their real edges.
  Paths are joined into runs: a path joins an earlier run of its class only if its bounding box cannot
  overlap anything painted since. Coordinates are whole quarter pixels (`quantum`), because integers are
  far cheaper to format and parse; the face group is scaled by 0.25 and the face CSS strokes are four
  times their pixel width. The eye is never nearer than 1.5 bounding radii.
- **Orientation** (`orientation.ts`): a unit quaternion. Drag, buttons, keys and auto-rotate apply small
  rotations about the world vertical (turn), the screen's horizontal axis (tilt, stopping where the
  elevation reaches the limit, in steps of at most 4 degrees so it cannot cross the pole) and the view
  axis (roll). The matrix is made once per frame. Reset and the morph's ease to the front elevation are
  spherical interpolations. A fling is capped at `MOTION.model3d.inertiaMaxSpeed`.
- **Fit**: the bounding sphere fills at most `MOTION.model3d.heroFill` (desktop) or `overlayFill`
  (below 1024 px) of its container, so the house never clips at any rotation.
- **Editing safely**: keep every face flat, convex and wound outward (the unit tests check it); put each
  decal exactly on a face of its own solid (the builder stops with an error if one lies on none); make a
  solid convex; use `board` only for free-standing thin faces; then run `pnpm model:bsp`, `pnpm test` and
  `pnpm exec playwright test e2e/phase-14e.spec.ts`.
- **Proof**: `src/lib/model3d/reference.ts` is a z-buffer renderer used only by tests.
  `reference.test.ts` compares the real renderer's order with it over the whole turntable grid (y every 15
  degrees, x from -80 to 80 in 20, z from -45 to 45 in 15) and 50 random orientations;
  `e2e/phase-14e.spec.ts` does the same on the real SVG (`?hm-test` draws each piece in its own flat
  colour with no edges, detail or anti-aliasing, and exposes `window.__hm`) at 390x844 and 1440x900.
  Pass: fewer than 0.3 percent of the model's pixels differ, ignoring a 1 px band round face edges.
  `e2e/phase-14e-behaviour.spec.ts` checks no clipping, no flips and the tilt limit.
