import { useCallback, useEffect, useRef, type RefObject } from 'react';
import { MOTION } from '../../../lib/motion';
import { COVER } from '../geometry';
import { SCENE, sceneSetFor, sceneUrl } from './assets';
import { ScenePlayer } from './player';
import type { ScenePosition } from './timeline';

/**
 * The picture in the site window: which step of the build is on the canvas and how far the site
 * camera is lifted. Wide screens, dense wide screens and the layer behind the text have a set of
 * pictures each. The step on screen is published as `data-scene` (its name) and `data-scene-share`
 * (how much of the next one is showing), so tests can follow what is really drawn.
 */
export function useScene(root: RefObject<HTMLElement | null>, narrow: boolean) {
  const sceneRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const player = useRef<ScenePlayer | null>(null);
  const position = useRef<ScenePosition>({ index: 0, t: 0 });

  useEffect(() => {
    const canvas = canvasRef.current;
    const site = root.current;
    if (!canvas || !site) return;
    const data = site.dataset;
    const name = sceneSetFor(narrow, site.clientWidth * window.devicePixelRatio);
    const set = SCENE.sets[name];
    const current = new ScenePlayer(canvas, {
      set,
      urlOf: (file) => sceneUrl(name, file),
      onDraw: ({ index, t }) => {
        data.scene = set.frames[index]?.name ?? '';
        data.sceneShare = t.toFixed(3);
      },
    });
    player.current = current;
    current.show(position.current);
    return () => {
      current.stop();
      player.current = null;
    };
  }, [root, narrow]);

  const show = useCallback((next: ScenePosition) => {
    position.current = next;
    player.current?.show(next);
  }, []);

  /** k runs from 1 (lifted, so the excavation fills the window) to 0 (at rest). */
  const lift = useCallback(
    (k: number) => {
      const { siteCameraLiftDesktop, siteCameraLiftPhone } = MOTION.building;
      const units = (narrow ? siteCameraLiftPhone : siteCameraLiftDesktop) * k;
      const scene = sceneRef.current;
      if (scene) scene.style.transform = `translateY(${(-100 * units) / COVER.height}%)`;
    },
    [narrow],
  );

  return { sceneRef, canvasRef, show, lift };
}
