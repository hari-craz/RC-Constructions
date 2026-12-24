import { useEffect, useRef, useState } from 'react';
import { useProjectPreview } from '../../app/ProjectPreviewContext';
import { getProjectById } from '../../content/projects';
import {
  ABOUT_SECTION,
  COMPLETION_SECTION,
  getSectionById,
  getStageInView,
  isSiteWindowVisible,
  PROCESS_SECTION,
  PROCESS_STEP_STAGES,
  PROJECTS_SECTION,
  SERVICES_SECTION,
  STAGES,
  type StageId,
} from '../../data/stages';
import { useActiveSection } from '../../hooks/useActiveSection';
import { useScroll } from '../../hooks/useScroll';
import { gsap, inOwnTask, useGSAP } from '../../lib/gsap';
import { MOTION } from '../../lib/motion';
import { ProjectPreview } from '../ProjectPreview';
import { BUILDING_TOP, COVER, FRAME, GROUND_Y, PIT_BOTTOM } from './geometry';
import { SCENE } from './scene/assets';
import { lastStepOf, scenePosition } from './scene/timeline';
import { useScene } from './scene/useScene';
import { useSiteLife } from './scene/useSiteLife';
import { centreScroll, sheetEndScroll, sheetTop } from './stageSync';
import './Building.css';

export interface BuildingProps {
  className?: string;
}

const PHONE_QUERY = '(width < 1024px)';
const LEFT_ORIGIN = '0% 50%';
const TOP_ORIGIN = '50% 0%';

/** Where the amber dimension lines run (drawing units). */
const HEIGHT_LINE_X = FRAME.right + 34;
const WIDTH_LINE_Y = BUILDING_TOP - 126;
const DEPTH_LINE_X = FRAME.right + 18;
const TICK = 12;

interface StrokeProps {
  className: string;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

/** An amber line on a wider dark one, so it stands out from whatever part of the picture is under it. */
function DimensionStroke({ className, ...ends }: StrokeProps) {
  return (
    <g className={className}>
      <line className="b-dim-edge" {...ends} />
      <line className="b-dim-stroke" {...ends} />
    </g>
  );
}

/** A dimension: a line with a tick at each end and its measure on a dark plate. */
function Dimension({
  id,
  from,
  to,
  label,
}: {
  id: string;
  from: readonly [number, number];
  to: readonly [number, number];
  label: string;
}) {
  const upright = from[0] === to[0];
  const [dx, dy] = upright ? [TICK, 0] : [0, TICK];
  const middle = [(from[0] + to[0]) / 2, (from[1] + to[1]) / 2] as const;
  return (
    <g className={`b-dim b-dim-${id}`}>
      <DimensionStroke className="b-dim-line" x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]} />
      {[from, to].map(([x, y]) => (
        <DimensionStroke
          key={`${x},${y}`}
          className="b-dim-tick"
          x1={x - dx}
          y1={y - dy}
          x2={x + dx}
          y2={y + dy}
        />
      ))}
      <g className="b-dim-label">
        <rect x={middle[0] - 37} y={middle[1] - 14} width={74} height={28} />
        <text x={middle[0]} y={middle[1] + 5} textAnchor="middle">
          {label}
        </text>
      </g>
    </g>
  );
}

/** Loaded by App.tsx after the first input, so its code is not part of the first paint. */
export default function Building({ className = '' }: BuildingProps) {
  const containerRef = useRef<HTMLElement | null>(null);
  const [phone, setPhone] = useState(() => window.matchMedia(PHONE_QUERY).matches);
  const [staticStage, setStaticStage] = useState<StageId>('survey');
  const { reducedMotion } = useScroll();
  const activeSection = useActiveSection();
  const isVisible = isSiteWindowVisible(activeSection);

  // Project preview: while Projects is in view and a row is active, the window cross-fades from
  // the finished building to that project's drawing (opacity only, no layout shift)
  const { activeProjectId } = useProjectPreview();
  const activeProject = activeProjectId ? getProjectById(activeProjectId) : undefined;
  // Wide screens only: behind the text (below 1024 px) a photo would fight with it
  const previewVisible =
    !phone && Boolean(activeProject) && activeSection === PROJECTS_SECTION.sectionId;
  const [shownSlug, setShownSlug] = useState<string | null>(null);
  // Keep the last drawing mounted while it fades out (derived during render, not in an effect)
  if (activeProject && activeProject.slug !== shownSlug) setShownSlug(activeProject.slug);

  // The car and people move while Projects is read beside the picture: not behind text (narrow
  // screens), not under a project photo, not under reduced motion, and the visitor can stop them
  const [lifePaused, setLifePaused] = useState(false);
  const lifeWanted = !reducedMotion && !phone;
  const inProjects = activeSection === PROJECTS_SECTION.sectionId;
  const lifeShown = lifeWanted && inProjects && !previewVisible;
  const lifeRef = useSiteLife({
    near: lifeWanted && (inProjects || activeSection === SERVICES_SECTION.sectionId),
    running: lifeShown && !lifePaused,
  });

  useEffect(() => {
    const query = window.matchMedia(PHONE_QUERY);
    const onChange = (e: MediaQueryListEvent) => setPhone(e.matches);
    query.addEventListener('change', onChange);
    return () => query.removeEventListener('change', onChange);
  }, []);

  const { sceneRef, canvasRef, show, lift } = useScene(containerRef, phone);

  useEffect(() => {
    if (!reducedMotion) return;
    document.documentElement.dataset.windowIn = 'true';
    return () => {
      delete document.documentElement.dataset.windowIn;
    };
  }, [reducedMotion]);

  // Reduced motion: no scrubbing. The building shows the state for the section (or process step)
  // in view and swaps it without animation.
  useEffect(() => {
    if (!reducedMotion) return;
    const section = getSectionById(activeSection)?.sectionId ?? 'hero';
    let frame = 0;
    const update = () => {
      frame = 0;
      let stage = getStageInView(section);
      if (section === PROCESS_SECTION.sectionId) {
        const steps = [...document.querySelectorAll<HTMLElement>('.process-step-item')];
        const mid = window.innerHeight / 2;
        let best = 0;
        let bestDistance = Infinity;
        steps.forEach((step, i) => {
          const r = step.getBoundingClientRect();
          const distance = Math.abs(r.top + r.height / 2 - mid);
          if (distance < bestDistance) {
            bestDistance = distance;
            best = i;
          }
        });
        stage = PROCESS_STEP_STAGES[best]?.stage ?? 'structure';
      }
      setStaticStage(stage);
    };
    const onScroll = () => {
      if (!frame) frame = requestAnimationFrame(update);
    };
    update();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      window.removeEventListener('scroll', onScroll);
      cancelAnimationFrame(frame);
    };
  }, [reducedMotion, activeSection]);

  useEffect(() => {
    if (!reducedMotion) return;
    show({ index: lastStepOf(SCENE.sets.wide.frames, staticStage), t: 0 });
    lift(staticStage === 'survey' || staticStage === 'foundation' ? 1 : 0);
  }, [reducedMotion, staticStage, show, lift]);

  useGSAP(
    (context) => {
      if (reducedMotion || !containerRef.current) return;
      let cancelled = false;

      const root = containerRef.current;
      const all = (selector: string) => gsap.utils.toArray<SVGElement>(selector, root);
      const B = MOTION.building;
      const section = (id: string) => document.getElementById(id) as HTMLElement;

      // The site camera starts lifted, so the excavation fills the window (step 4 settles it)
      lift(1);

      root.dataset.stage = 'survey';
      root.dataset.stageProgress = '0';
      root.dataset.buildProgress = '0';
      root.dataset.partProgress = '0,0,0,0,0,0,0,0,0';

      // Progress of every scrubbed part, published as data-stage, data-stage-progress and
      // data-build-progress so tests (and styles) can follow the build.
      const partProgress = new Map<string, number>();
      const stageProgress = (id: StageId, parts: number) => {
        let sum = 0;
        for (let i = 0; i < parts; i++) sum += partProgress.get(`${id}:${i}`) ?? 0;
        return sum / parts;
      };
      const publish = () => {
        const built = STAGES.filter((s) => s.parts > 0);
        let current: StageId = 'survey';
        let currentProgress = 0;
        for (const stage of built) {
          const p = stageProgress(stage.id, stage.parts);
          if (p >= 0.999) {
            current = stage.id;
            currentProgress = 1;
            continue;
          }
          if (p > 0.001) {
            current = stage.id;
            currentProgress = p;
          }
          break;
        }
        let total = 0;
        let parts = 0;
        for (const stage of built) {
          parts += stage.parts;
          total += stageProgress(stage.id, stage.parts) * stage.parts;
        }
        root.dataset.stage = current;
        root.dataset.stageProgress = currentProgress.toFixed(3);
        root.dataset.buildProgress = (total / parts).toFixed(3);
        root.dataset.partProgress = built
          .flatMap((stage) =>
            Array.from({ length: stage.parts }, (_, i) =>
              (partProgress.get(`${stage.id}:${i}`) ?? 0).toFixed(3),
            ),
          )
          .join(',');
        show(scenePosition(SCENE.sets.wide.frames, (part) => partProgress.get(part) ?? 0));
      };

      const markWindowIn = (arrived: boolean) => {
        document.documentElement.dataset.windowIn = arrived ? 'true' : 'false';
      };

      const vh = () => window.innerHeight;
      // Scroll position at which an element's box is centred in the viewport, capped at the
      // point where its sheet is fully scrolled (the sheet then stays pinned).
      const centred = (el: HTMLElement) => Math.min(centreScroll(el), sheetEndScroll(el));

      const aboutSheet = () => section(ABOUT_SECTION.sectionId);
      const processSheet = () => section(PROCESS_SECTION.sectionId);
      const completionSheet = () => section(COMPLETION_SECTION.sectionId);
      const steps = () => [...processSheet().querySelectorAll<HTMLElement>('.process-step-item')];

      // Contiguous scroll ranges: each part starts where the previous one ends, and ends when
      // its text is centred, so a stage never finishes before its text is read and never sits
      // idle while a mapped section scrolls.
      const foundationRange = (): [number, number] => {
        // The foundation begins where the morph ends (the About sheet has reached the top and the
        // hero house has dissolved), and takes at least a fixed stretch of scroll
        const start = sheetTop(aboutSheet());
        return [start, Math.max(centred(aboutSheet()), start + vh() * B.foundationMinViewport)];
      };
      const stepRanges = () => {
        const out: [number, number][] = [];
        // Sheets between About and the process (the gallery) cover the site window: the steps
        // start only once the process sheet is coming into view, so none is built unseen
        let start = Math.max(foundationRange()[1], sheetTop(processSheet()) - vh());
        for (const step of steps()) {
          const end = Math.max(centred(step), start + 1);
          out.push([start, end]);
          start = end;
        }
        return out;
      };
      // A part drawn by process steps `from` to `to` (inclusive, zero based)
      const stepSpan = (from: number, to: number): [number, number] => {
        const ranges = stepRanges();
        const first = ranges[from] ?? foundationRange();
        const last = ranges[to] ?? first;
        return [first[0], Math.max(last[1], first[0] + 1)];
      };
      // Work delivered: first the plate and dimension lines (from the end of the last step until
      // its headline is centred), then the windows are lit (headline centred until the sheet is)
      const completionPlateRange = (): [number, number] => {
        const ranges = stepRanges();
        const start = ranges[ranges.length - 1]?.[1] ?? foundationRange()[1];
        const heading = document.getElementById(`${COMPLETION_SECTION.sectionId}-heading`);
        const end = heading ? centreScroll(heading) : centred(completionSheet());
        return [start, Math.max(end, start + 1)];
      };
      const completionWindowsRange = (): [number, number] => {
        const start = completionPlateRange()[1];
        return [start, Math.max(centred(completionSheet()), start + 1)];
      };

      // Outside work carries on while Services and then Projects are read, ending when Projects
      // has been scrolled through
      const externalRange = (): [number, number] => {
        const start = completionWindowsRange()[1];
        return [start, Math.max(sheetTop(section(PROJECTS_SECTION.sectionId)), start + 1)];
      };
      const landscapeRange = (): [number, number] => {
        const start = externalRange()[1];
        return [start, Math.max(sheetEndScroll(section(PROJECTS_SECTION.sectionId)), start + 1)];
      };
      // Each part's timeline is built in its own task, so setup never forms one long task
      const scrubPart = (
        key: string,
        range: () => [number, number],
        build?: (tl: gsap.core.Timeline) => void,
      ) => {
        void inOwnTask(() => {
          if (cancelled) return;
          context.add(() => {
            const tl = gsap.timeline({
              scrollTrigger: {
                trigger: root,
                start: () => range()[0],
                end: () => range()[1],
                scrub: true,
                invalidateOnRefresh: true,
                onUpdate: (self) => {
                  partProgress.set(key, self.progress);
                  publish();
                },
                onRefresh: (self) => {
                  partProgress.set(key, self.progress);
                  publish();
                },
              },
            });
            build?.(tl);
            // The pictures need no tweens of their own; an empty one gives the part its length
            tl.to({}, { duration: 0.001 }, 0.999);
          });
        });
      };

      // Window hand-off, scrubbed over the morph (the About sheet arriving over the hero). Desktop:
      // the window slides in from the right while the house lands on its footprint. Below 1024 px
      // the fixed drawing appears behind the text. The house itself is HeroModel's; it dissolves
      // after the window is in, and the foundation begins when the dissolve is complete.
      void inOwnTask(() => {
        if (cancelled) return;
        context.add(() => {
          gsap.set(root, { clearProps: 'transform' });
          const MO = MOTION.morph;
          const tl = gsap.timeline({
            scrollTrigger: {
              trigger: root,
              start: () => sheetTop(aboutSheet()) - vh(),
              end: () => sheetTop(aboutSheet()),
              scrub: true,
              invalidateOnRefresh: true,
              // The header takes its window colours only once the window has fully arrived
              onUpdate: (self) => markWindowIn(self.progress >= MO.windowEnd),
              onRefresh: (self) => markWindowIn(self.progress >= MO.windowEnd),
            },
          });
          const span = MO.windowEnd - MO.windowStart;
          if (phone) {
            tl.fromTo(
              root,
              { opacity: 0 },
              { opacity: 1, duration: span, ease: 'none' },
              MO.windowStart,
            );
          } else {
            tl.fromTo(
              root,
              { xPercent: 100 },
              { xPercent: 0, duration: span, ease: 'none' },
              MO.windowStart,
            );
          }
          // Stretch the timeline to the whole morph so shares of it are shares of the scroll
          tl.to({}, { duration: 0.001 }, 0.999);
          root.dataset.sync = 'true';
        });
      });

      // A dimension draws itself between two shares of its part, its measure last
      const drawDimension = (
        tl: gsap.core.Timeline,
        id: string,
        upright: boolean,
        [from, to]: readonly [number, number],
      ) => {
        const span = to - from;
        tl.fromTo(
          all(`.b-dim-${id} .b-dim-line`),
          upright
            ? { scaleY: 0, transformOrigin: TOP_ORIGIN }
            : { scaleX: 0, transformOrigin: LEFT_ORIGIN },
          {
            ...(upright ? { scaleY: 1 } : { scaleX: 1 }),
            duration: span * 0.6,
            ease: B.strokeEase,
          },
          from,
        ).fromTo(
          all(`.b-dim-${id} .b-dim-tick, .b-dim-${id} .b-dim-label`),
          { opacity: 0 },
          { opacity: 1, duration: span * 0.4, ease: B.fillEase },
          from + span * 0.6,
        );
      };

      // About: the pit is dug, then its depth is measured
      scrubPart('foundation:0', foundationRange, (tl) =>
        drawDimension(tl, 'depth', true, B.depthDimension),
      );
      // Process steps 1 to 3: footings, columns and tie beams, ground slab
      scrubPart('foundation:1', () => stepSpan(0, 2));
      // Step 4: the pit is filled, then the frame rises floor by floor on its formwork
      scrubPart(
        'structure:0',
        () => stepSpan(3, 3),
        (tl) => {
          tl.fromTo(
            all('.b-dim-depth'),
            { opacity: 1 },
            {
              opacity: 0,
              duration: B.depthDimensionFade,
              ease: B.fillEase,
              immediateRender: false,
            },
            0,
          );
          const cameraTween = { k: 1 };
          tl.fromTo(
            cameraTween,
            { k: 1 },
            { k: 0, duration: 1, ease: 'none', onUpdate: () => lift(cameraTween.k) },
            0,
          );
        },
      );
      // Step 5: scaffold, brick from the ground up, plaster from the top down
      scrubPart('envelope:0', () => stepSpan(4, 4));
      // Step 6: glazing, the scaffold comes down, railings, screens and the entrance
      scrubPart('fitout:0', () => stepSpan(5, 5));
      // Work delivered: the roof terrace and the company's sign, then the building is measured
      scrubPart('completion:0', completionPlateRange, (tl) => {
        drawDimension(tl, 'height', true, B.buildingDimensions);
        drawDimension(tl, 'width', false, B.buildingDimensions);
      });
      // Evening falls and the windows light up, only once the headline is centred
      scrubPart('completion:1', completionWindowsRange);
      // Services: drains, boundary wall, gate and paving. The measures have been read by then.
      scrubPart('external:0', externalRange, (tl) => {
        tl.fromTo(
          all('.b-dim-height, .b-dim-width'),
          { opacity: 1 },
          {
            opacity: 0,
            duration: B.buildingDimensionsFade,
            ease: B.fillEase,
            immediateRender: false,
          },
          0,
        );
      });
      // Projects: lawn, planting, trees and garden lamps. The road is open by now, so the car
      // and the people come in at the start.
      scrubPart('landscape:0', landscapeRange, (tl) => {
        const life = root.querySelector('.building-life');
        if (!life) return;
        tl.fromTo(
          life,
          { opacity: 0 },
          { opacity: 1, duration: MOTION.siteLife.fadeIn, ease: 'none' },
          0,
        );
      });

      return () => {
        cancelled = true;
      };
    },
    { scope: containerRef, dependencies: [reducedMotion, phone] },
  );

  return (
    <>
      {lifeShown && (
        <button type="button" className="site-life-toggle" onClick={() => setLifePaused((p) => !p)}>
          {lifePaused ? 'Play movement' : 'Pause movement'}
        </button>
      )}
      <aside
        ref={containerRef}
        className={`building-site-window ${isVisible ? 'is-visible' : ''} ${className}`.trim()}
        data-section={activeSection}
        data-stage={reducedMotion ? staticStage : undefined}
        data-static={reducedMotion ? 'true' : undefined}
        data-preview={previewVisible ? 'true' : 'false'}
        aria-hidden="true"
      >
        <div ref={sceneRef} className="building-scene">
          <canvas ref={canvasRef} className="building-picture" />
          {lifeWanted && <canvas ref={lifeRef} className="building-life" />}
          <svg
            className="building-marks"
            viewBox={`${COVER.x} ${COVER.y} ${COVER.width} ${COVER.height}`}
            role="presentation"
            focusable="false"
          >
            <Dimension
              id="depth"
              from={[DEPTH_LINE_X, GROUND_Y]}
              to={[DEPTH_LINE_X, PIT_BOTTOM]}
              label="3.20 m"
            />
            <Dimension
              id="height"
              from={[HEIGHT_LINE_X, BUILDING_TOP]}
              to={[HEIGHT_LINE_X, GROUND_Y]}
              label="15.40 m"
            />
            <Dimension
              id="width"
              from={[FRAME.left, WIDTH_LINE_Y]}
              to={[FRAME.right, WIDTH_LINE_Y]}
              label="22.40 m"
            />
          </svg>
        </div>
        <div className="building-preview" aria-hidden="true">
          {shownSlug && !phone && <ProjectPreview slug={shownSlug} />}
        </div>
      </aside>
    </>
  );
}
