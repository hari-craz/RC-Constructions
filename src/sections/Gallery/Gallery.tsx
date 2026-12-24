import { useRef, useState, type CSSProperties } from 'react';
import { Sheet } from '../../components/SheetStack';
import { GALLERY_CONTENT, type GalleryShot } from '../../content/gallery';
import { GALLERY_SECTION } from '../../data/stages';
import { useFirstInput } from '../../hooks/useFirstInput';
import { Lightbox } from './Lightbox';
import './Gallery.css';

const stage = GALLERY_SECTION;
const content = GALLERY_CONTENT;
const SHOTS = content.rows.flat();

function ratio(shot: GalleryShot) {
  return shot.width / shot.height;
}

export function Gallery() {
  const [index, setIndex] = useState<number | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  // On a phone the browser would fetch half the photos before the visitor has moved at all
  const wanted = useFirstInput();

  return (
    <Sheet id={stage.sectionId} tone={stage.tone} className="gallery-sheet">
      <div className="gallery-content">
        <header className="gallery-header">
          <h2 id={`${stage.sectionId}-heading`} className="gallery-title">
            {content.title}
          </h2>
          <p className="gallery-intro">{content.intro}</p>
        </header>

        {content.rows.map((row) => {
          const total = row.reduce((sum, shot) => sum + ratio(shot), 0);
          return (
            <ul key={row.map((shot) => shot.id).join()} className="gallery-row">
              {row.map((shot) => (
                <li
                  key={shot.id}
                  className="gallery-item"
                  data-shape={shot.width > shot.height ? 'wide' : 'tall'}
                  style={{ '--ratio': ratio(shot) } as CSSProperties}
                >
                  <button
                    type="button"
                    className="gallery-btn"
                    aria-haspopup="dialog"
                    aria-label={`View large: ${shot.caption}, ${shot.projectName}`}
                    onClick={(e) => {
                      triggerRef.current = e.currentTarget;
                      setIndex(shot.index);
                    }}
                  >
                    <img
                      className="gallery-photo"
                      src={wanted ? shot.small : undefined}
                      srcSet={
                        wanted
                          ? `${shot.small} ${shot.smallWidth}w, ${shot.src} ${shot.width}w`
                          : undefined
                      }
                      sizes={`(width < 640px) 100vw, ${Math.ceil((ratio(shot) / total) * 100)}vw`}
                      width={shot.width}
                      height={shot.height}
                      alt=""
                      loading="lazy"
                      decoding="async"
                    />
                  </button>
                </li>
              ))}
            </ul>
          );
        })}
      </div>

      <Lightbox
        shots={SHOTS}
        index={index}
        onChange={setIndex}
        onClose={() => {
          setIndex(null);
          // Safari does not focus buttons on click, so the dialog has nothing to hand focus back to
          triggerRef.current?.focus({ preventScroll: true });
        }}
      />
    </Sheet>
  );
}
