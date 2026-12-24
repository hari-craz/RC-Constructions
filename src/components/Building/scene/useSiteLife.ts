import { useEffect, useRef } from 'react';
import { MOTION } from '../../../lib/motion';
import { LIFE, lifeUrl } from './assets';
import { LIFE_STRIP, drawLife } from './life';

/**
 * Runs the car and the people on their own canvas while `running`. A loop of its own (not
 * scroll-scrubbed), so it carries on while the visitor is still, and holds its place while paused.
 * The sprites load once they are `near`. The time run is published as `data-seconds`.
 */
export function useSiteLife({ near, running }: { near: boolean; running: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const pictures = useRef(new Map<string, HTMLImageElement>());
  const seconds = useRef(0);

  useEffect(() => {
    if (!near) return;
    const { car, walkers } = LIFE;
    for (const { file } of [car, car.light, ...walkers]) {
      if (pictures.current.has(file)) continue;
      const picture = new Image();
      picture.src = lifeUrl(file);
      void picture.decode().then(
        () => pictures.current.set(file, picture),
        () => undefined, // without its sprites a walker or the car simply stays away
      );
    }
  }, [near]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext('2d');
    if (!running || !canvas || !ctx) return;
    const width = Math.round(LIFE_STRIP.width * LIFE.scale);
    if (canvas.width !== width) {
      canvas.width = width;
      canvas.height = Math.round(LIFE_STRIP.height * LIFE.scale);
    }
    let last = performance.now();
    let frame = requestAnimationFrame(function tick(now) {
      // After a pause in drawing (a hidden tab) life goes on from where it was
      seconds.current += Math.min((now - last) / 1000, MOTION.siteLife.maxStepSeconds);
      last = now;
      drawLife(ctx, LIFE, pictures.current, seconds.current);
      canvas.dataset.seconds = seconds.current.toFixed(2);
      frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [running]);

  return canvasRef;
}
