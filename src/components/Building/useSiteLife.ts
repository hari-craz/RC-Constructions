/**
 * The life on the finished site: the parked car drives off and comes back, and the two people
 * walk. A loop of its own (not scroll-scrubbed), so it carries on while the visitor is still. It
 * is created once and only paused or played after that.
 */
import { useEffect, useRef, type RefObject } from 'react';
import { gsap, useGSAP } from '../../lib/gsap';
import { MOTION } from '../../lib/motion';

interface Playable {
  paused: (value: boolean) => unknown;
}

const DEGREES = 180 / Math.PI;

export function useSiteLife(
  scope: RefObject<HTMLElement | null>,
  { enabled, running }: { enabled: boolean; running: boolean },
) {
  const loops = useRef<Playable[]>([]);
  const runningRef = useRef(running);

  useGSAP(
    () => {
      const root = scope.current;
      const car = root?.querySelector<SVGGElement>('[data-life="car"]');
      if (!enabled || !root || !car) return;
      const L = MOTION.siteLife;
      const find = (name: string) => [
        ...root.querySelectorAll<SVGGElement>(`[data-life="${name}"]`),
      ];

      // The wheels turn by the distance travelled, so they never slide
      const wheels = find('wheel');
      const roll = () => {
        const x = Number(gsap.getProperty(car, 'x'));
        wheels.forEach((wheel) =>
          gsap.set(wheel, {
            rotation: (x / L.wheelRadius) * DEGREES,
            svgOrigin: `${wheel.dataset.cx} ${wheel.dataset.cy}`,
          }),
        );
      };
      // Parked, then away to the right, then back in from the left to the same spot
      const drive = gsap
        .timeline({ repeat: -1, paused: true, onUpdate: roll })
        .to(
          car,
          { x: L.carExit, duration: L.carExit / L.carSpeed, ease: 'power1.in' },
          L.carParkSeconds,
        )
        .set(car, { x: L.carEnter }, `+=${L.carAwaySeconds}`)
        .to(car, { x: 0, duration: -L.carEnter / L.carSpeed, ease: 'power1.out' });

      // The two walk apart and back, legs swinging in opposite directions
      const strolls = find('walker').map((walker, i) =>
        gsap.to(walker, {
          x: (i === 0 ? -1 : 1) * L.walkRange,
          duration: L.walkRange / L.walkSpeed,
          ease: 'none',
          repeat: -1,
          yoyo: true,
          paused: true,
        }),
      );
      const legs = find('leg').map((leg, i) => {
        const swing = (i % 2 === 0 ? 1 : -1) * L.legSwingDegrees;
        return gsap.fromTo(
          leg,
          { rotation: -swing, svgOrigin: `${leg.dataset.x} ${leg.dataset.y}` },
          {
            rotation: swing,
            duration: L.stepSeconds,
            ease: 'sine.inOut',
            repeat: -1,
            yoyo: true,
            paused: true,
            immediateRender: false,
          },
        );
      });

      loops.current = [drive, ...strolls, ...legs];
      loops.current.forEach((loop) => loop.paused(!runningRef.current));
      return () => {
        loops.current = [];
      };
    },
    { scope, dependencies: [enabled] },
  );

  useEffect(() => {
    runningRef.current = running;
    loops.current.forEach((loop) => loop.paused(!running));
  }, [running]);
}
