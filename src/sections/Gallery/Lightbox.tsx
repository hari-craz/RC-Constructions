import { useEffect, useRef } from 'react';
import type { GalleryShot } from '../../content/gallery';
import { useScrollLock } from '../../hooks/useScrollLock';

export interface LightboxProps {
  shots: GalleryShot[];
  /** The photo on show, or null when closed. */
  index: number | null;
  onChange: (index: number) => void;
  onClose: () => void;
}

/** One photo, large. A native modal dialog: focus stays inside and Escape closes it. */
export function Lightbox({ shots, index, onChange, onClose }: LightboxProps) {
  const ref = useRef<HTMLDialogElement | null>(null);
  const shot = index === null ? undefined : shots[index];
  const open = Boolean(shot);
  useScrollLock(open);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal?.();
    else if (!open && dialog.open) dialog.close();
  }, [open]);

  const step = (by: number) => {
    if (index !== null) onChange((index + by + shots.length) % shots.length);
  };

  return (
    <dialog
      ref={ref}
      className="gallery-lightbox"
      aria-label="Photo"
      data-lenis-prevent
      onClose={onClose}
      onKeyDown={(e) => {
        if (e.key === 'ArrowRight') step(1);
        else if (e.key === 'ArrowLeft') step(-1);
      }}
    >
      {shot && (
        <figure className="gallery-lightbox-figure">
          <img
            className="gallery-lightbox-photo"
            src={shot.src}
            width={shot.width}
            height={shot.height}
            alt={shot.caption}
          />
          <figcaption className="gallery-lightbox-caption" aria-live="polite">
            <span>{shot.caption}</span>
            <span className="gallery-lightbox-project">{shot.projectName}</span>
          </figcaption>
        </figure>
      )}
      <div className="gallery-lightbox-controls">
        <button type="button" className="gallery-lightbox-btn" onClick={() => step(-1)}>
          Previous
        </button>
        <button type="button" className="gallery-lightbox-btn" onClick={() => step(1)}>
          Next
        </button>
        <button type="button" className="gallery-lightbox-btn" onClick={() => ref.current?.close()}>
          Close
        </button>
      </div>
    </dialog>
  );
}
