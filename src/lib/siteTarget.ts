import { FRAME, GROUND_Y, VIEWBOXES, sceneScale } from '../components/Building/geometry';
import { MOTION } from './motion';

/**
 * Where the building's ground line and footprint are on screen when the foundation begins (the
 * site camera at its first frame), in viewport pixels. The hero house lands exactly here, so the
 * plinth it leaves behind sits where the foundation is dug.
 *
 * Desktop: the site window is grid columns 6 to 12 (7/12 of the width), full height, with the
 * picture standing on its lower edge. Below 1024 px the fixed layer fills the screen and the
 * picture is centred in it, exactly as Building.css places it.
 */
export interface SiteTarget {
  groundY: number;
  x0: number;
  x1: number;
}

export function siteTarget(vw: number, vh: number, narrow: boolean): SiteTarget {
  const view = narrow ? VIEWBOXES.mobile : VIEWBOXES.desktop;
  const win = narrow
    ? { left: 0, width: vw, height: vh }
    : { left: (vw * 5) / 12, width: (vw * 7) / 12, height: vh };
  const scale = sceneScale(win.width, win.height, narrow);
  const centre = win.left + win.width / 2;
  const sx = (x: number) => centre + (x - view.x - view.width / 2) * scale;
  const sy = (y: number) =>
    narrow
      ? win.height / 2 + (y - view.y - view.height / 2) * scale
      : win.height + (y - view.y - view.height) * scale;
  // The site camera at the start of the foundation (applyCamera in Building.tsx)
  const { siteCameraLiftDesktop, siteCameraLiftPhone } = MOTION.building;
  const lift = narrow ? siteCameraLiftPhone : siteCameraLiftDesktop;
  return { groundY: sy(GROUND_Y - lift), x0: sx(FRAME.left), x1: sx(FRAME.right) };
}
