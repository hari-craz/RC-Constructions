import { useEffect, useState } from 'react';
import { motionGate } from '../lib/gsap';
import { MOTION } from '../lib/motion';

/**
 * Turns true shortly after the visitor's first input (see `motionGate`). What nobody can see before
 * they scroll waits for it, so it is never downloaded in competition with the first paint.
 */
export function useFirstInput(): boolean {
  const [arrived, setArrived] = useState(false);

  useEffect(() => {
    let cancelled = false;
    // The pause keeps the work out of the same task as the input that opened the gate
    void motionGate()
      .then(() => new Promise((resolve) => setTimeout(resolve, MOTION.motionGate.mountDelayMs)))
      .then(() => {
        if (!cancelled) setArrived(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return arrived;
}
