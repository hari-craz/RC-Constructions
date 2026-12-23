import { useEffect } from 'react';
import { useScroll } from './useScroll';

let lockCount = 0;

/*
 * The page root clips its x overflow, so hiding overflow on the body alone does not stop the page
 * scrolling: the root has to be locked too. The gutter stays, so nothing shifts sideways.
 */
function setPageLocked(locked: boolean) {
  const root = document.documentElement;
  // Only a scrollbar that takes width needs its space kept; measured before it is hidden
  const hasScrollbar = locked && window.innerWidth > root.clientWidth && root.clientWidth > 0;
  root.style.scrollbarGutter = hasScrollbar ? 'stable' : '';
  root.style.overflow = locked ? 'hidden' : '';
  document.body.style.overflow = locked ? 'hidden' : '';
}

export function getScrollLockCount(): number {
  return lockCount;
}

export function resetScrollLockCount(): void {
  lockCount = 0;
  if (typeof document !== 'undefined') setPageLocked(false);
}

export function useScrollLock(locked: boolean = true): void {
  const { lenis } = useScroll();

  useEffect(() => {
    if (!locked) return;

    lockCount++;
    if (lockCount === 1) {
      lenis?.stop();
      setPageLocked(true);
    }

    return () => {
      lockCount--;
      if (lockCount <= 0) {
        lockCount = 0;
        lenis?.start();
        setPageLocked(false);
      }
    };
  }, [locked, lenis]);
}
