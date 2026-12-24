import { useCallback, useEffect, useRef, useState } from 'react';
import stillUrl from '../../assets/hero/still.webp?url&no-inline';
import { inOwnTask } from '../../lib/gsap';
import { MOTION } from '../../lib/motion';
import { loadHero } from './assets';
import { ModelController } from './controller';
import { HouseRenderer } from './renderer';
import './HeroModelStage.css';

export interface HeroModelProps {
  reducedMotion: boolean;
}

type Shown = 'loading' | 'live' | 'still';

/**
 * The hero house: a realistic model that always turns, can be dragged, and comes apart piece by
 * piece as the page is scrolled. It is its own lazy chunk, requested after first paint and idle
 * (see Hero.tsx). Where WebGL 2 is missing, a still picture of the same house stands in.
 */
export default function HeroModel({ reducedMotion }: HeroModelProps) {
  const rootRef = useRef<HTMLDivElement | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const [hint, setHint] = useState(true);
  const [shown, setShown] = useState<Shown>('loading');
  /** Raised when the browser takes the graphics card away and gives it back: everything is set up anew. */
  const [attempt, setAttempt] = useState(0);

  // The hint goes away for good on the first interaction (or after a few seconds)
  const dismissHint = useCallback(() => setHint(false), []);
  useEffect(() => {
    if (shown !== 'live') return;
    const timer = window.setTimeout(dismissHint, MOTION.model3d.hintMs);
    return () => window.clearTimeout(timer);
  }, [shown, dismissHint]);

  // A real signal that the house is on screen (tests wait on it, not on a timeout)
  useEffect(() => {
    if (shown === 'loading') return;
    document.documentElement.dataset.heroModel = 'ready';
    performance.mark('hero-model-ready');
    return () => {
      delete document.documentElement.dataset.heroModel;
    };
  }, [shown]);

  useEffect(() => {
    const root = rootRef.current;
    const stage = stageRef.current;
    if (!root || !stage) return;
    const canvas = document.createElement('canvas');
    canvas.className = 'hero-model-canvas';
    canvas.setAttribute('aria-hidden', 'true');
    stage.appendChild(canvas);
    const downloads = new AbortController();
    let controller: ModelController | null = null;

    const giveUp = () => {
      controller?.destroy();
      canvas.remove();
      setShown('still');
    };
    const lost = (event: Event) => event.preventDefault();
    const restored = () => setAttempt((n) => n + 1);
    canvas.addEventListener('webglcontextlost', lost);
    canvas.addEventListener('webglcontextrestored', restored);

    const setUp = async () => {
      const renderer = new HouseRenderer(canvas);
      const large =
        window.matchMedia('(width >= 1024px)').matches &&
        window.devicePixelRatio * window.innerWidth > MOTION.model3d.largeLightFrom;
      const files = await loadHero(large, downloads.signal);
      if (downloads.signal.aborted) return;
      controller = new ModelController(
        {
          root,
          stage,
          text: document.querySelector<HTMLElement>('.hero-text-block'),
          layer: document.querySelector<HTMLElement>('.stage-house'),
          canvas,
        },
        renderer,
        { reducedMotion, onInteract: dismissHint },
      );
      await controller.start(files, inOwnTask);
      files.light.close();
      files.plants.close();
      if (!downloads.signal.aborted) setShown('live');
    };
    setUp().catch(() => {
      if (!downloads.signal.aborted) giveUp();
    });

    return () => {
      downloads.abort();
      canvas.removeEventListener('webglcontextlost', lost);
      canvas.removeEventListener('webglcontextrestored', restored);
      controller?.destroy();
      canvas.remove();
    };
  }, [reducedMotion, dismissHint, attempt]);

  return (
    <div ref={rootRef} className="hero-model-widget" data-hero-model={shown}>
      {shown === 'still' ? (
        <img className="hero-model-still" src={stillUrl} width={1000} height={800} alt="" />
      ) : (
        <div
          ref={stageRef}
          className="hero-model-stage"
          role="group"
          aria-label="3D model of a house. Drag it or use the arrow keys to turn it; press space to pause it."
          // The model is a custom control: focus lets keyboard users turn and pause it
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        />
      )}
      {hint && shown === 'live' && <p className="hero-model-hint">Drag to turn the house</p>}
    </div>
  );
}
