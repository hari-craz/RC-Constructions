import { getProjectBySlug } from '../../content/projects';
import './ProjectPreview.css';

/** The active project's cover photo, shown in the site window (wide screens only). */
export function ProjectPreview({ slug }: { slug: string }) {
  const cover = getProjectBySlug(slug)?.photos[0];
  if (!cover) return null;
  return (
    <img
      className="pv-photo"
      data-project={slug}
      src={cover.src}
      srcSet={`${cover.small} ${cover.smallWidth}w, ${cover.src} ${cover.width}w`}
      sizes="58vw"
      width={cover.width}
      height={cover.height}
      alt=""
      decoding="async"
    />
  );
}
