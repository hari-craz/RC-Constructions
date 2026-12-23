import { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { type ProjectItem, PROJECTS_CONTENT } from '../../content/projects';
import { useScroll } from '../../hooks/useScroll';
import { useScrollLock } from '../../hooks/useScrollLock';
import { loadMotion } from '../../lib/gsap';
import { MOTION } from '../../lib/motion';
import './ProjectOverlay.css';

export interface ProjectOverlayProps {
  project: ProjectItem | null;
  isOpen: boolean;
  onClose: () => void;
  onSelectProject: (projectId: string) => void;
  returnFocusRef?: React.RefObject<HTMLElement | null>;
}

export function ProjectOverlay({
  project,
  isOpen,
  onClose,
  onSelectProject,
  returnFocusRef,
}: ProjectOverlayProps) {
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const sheetRef = useRef<HTMLDivElement | null>(null);
  const backdropRef = useRef<HTMLDivElement | null>(null);
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const { reducedMotion } = useScroll();

  // Scroll lock: pauses Lenis and freezes document.body overflow while open
  useScrollLock(isOpen);

  // Previous and Next open the other project at its top
  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = 0;
  }, [project?.id]);

  // Focus trap, inert management, and escape key handling
  useEffect(() => {
    if (!isOpen || !project) return;

    // Apply inert to main content and navigation behind overlay
    const mainEl = document.getElementById('main');
    const navEl = document.querySelector('.nav-bar');
    if (mainEl) mainEl.setAttribute('inert', '');
    if (navEl) navEl.setAttribute('inert', '');

    // Focus the visible Close button first
    requestAnimationFrame(() => {
      closeBtnRef.current?.focus();
    });

    const triggerEl = returnFocusRef?.current;

    const returnFocus = () => {
      const target =
        triggerEl ??
        (project
          ? document.querySelector<HTMLElement>(`[data-project-id="${project.id}"] button`)
          : null);
      if (target && typeof target.focus === 'function') {
        let attempts = 0;
        const attempt = () => {
          if (document.activeElement === target) return;
          target.focus({ preventScroll: true });
          attempts++;
          if (attempts < 12 && document.activeElement !== target) {
            setTimeout(attempt, 50);
          }
        };
        requestAnimationFrame(attempt);
      }
    };

    const handleClose = () => {
      if (mainEl) mainEl.removeAttribute('inert');
      if (navEl) navEl.removeAttribute('inert');
      onClose();
      returnFocus();
    };

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        handleClose();
        return;
      }

      if (e.key === 'Tab' && dialogRef.current) {
        const focusable = dialogRef.current.querySelectorAll<HTMLElement>(
          'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
        );
        if (focusable.length === 0) return;

        const firstElement = focusable[0];
        const lastElement = focusable[focusable.length - 1];

        if (e.shiftKey) {
          if (document.activeElement === firstElement) {
            e.preventDefault();
            lastElement?.focus();
          }
        } else {
          if (document.activeElement === lastElement) {
            e.preventDefault();
            firstElement?.focus();
          }
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);

    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      if (mainEl) mainEl.removeAttribute('inert');
      if (navEl) navEl.removeAttribute('inert');

      requestAnimationFrame(() => {
        returnFocus();
        setTimeout(returnFocus, 50);
        setTimeout(returnFocus, 250);
      });
    };
  }, [isOpen, project, onClose, returnFocusRef]);

  // Entrance & Exit animation (0.7s power2.out sheet rise, instant under reduced motion)
  useEffect(() => {
    const sheet = sheetRef.current;
    const backdrop = backdropRef.current;
    if (!sheet || !backdrop) return;
    let cancelled = false;

    void loadMotion().then(({ gsap }) => {
      if (cancelled) return;

      if (!isOpen) {
        if (!reducedMotion) {
          gsap.to(sheet, {
            yPercent: 100,
            duration: MOTION.overlay.sheetFallDuration,
            ease: 'power2.in',
          });
          gsap.to(backdrop, {
            opacity: 0,
            duration: MOTION.overlay.sheetFallDuration,
            ease: 'power2.in',
          });
        }
        return;
      }

      if (reducedMotion) {
        gsap.set(sheet, { yPercent: 0 });
        gsap.set(backdrop, { opacity: MOTION.overlay.backdropDimOpacity });
      } else {
        gsap.fromTo(
          sheet,
          { yPercent: 100 },
          {
            yPercent: 0,
            duration: MOTION.overlay.sheetRiseDuration,
            ease: MOTION.overlay.ease,
          },
        );
        gsap.fromTo(
          backdrop,
          { opacity: 0 },
          {
            opacity: MOTION.overlay.backdropDimOpacity,
            duration: MOTION.overlay.sheetRiseDuration,
            ease: MOTION.overlay.ease,
          },
        );
      }
    });

    return () => {
      cancelled = true;
    };
  }, [isOpen, reducedMotion]);

  if (!isOpen || !project) {
    return null;
  }

  // Wide screens: the list beside the drawer is inert (this is a modal dialog), so its clicks and
  // wheel land on the clear backdrop. A click on a row opens that project, elsewhere closes.
  const handleBackdropClick = (e: React.MouseEvent) => {
    const row = [...document.querySelectorAll<HTMLElement>('.projects-row-item')].find((item) => {
      const r = item.getBoundingClientRect();
      return (
        e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom
      );
    });
    const id = row?.dataset.projectId;
    if (id) onSelectProject(id);
    else onClose();
  };
  const handleBackdropWheel = (e: React.WheelEvent) => {
    // Line-based wheels report rows, not pixels
    scrollRef.current?.scrollBy({ top: e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY });
  };

  const allProjects = PROJECTS_CONTENT.projects;
  const currentIndex = allProjects.findIndex((p) => p.id === project.id);
  const prevProject = allProjects[(currentIndex - 1 + allProjects.length) % allProjects.length];
  const nextProject = allProjects[(currentIndex + 1) % allProjects.length];

  // Only the facts the company has supplied are listed
  const specs = [
    ['Type', project.type],
    ['Client', project.clientType],
    ['Location', project.location],
    ['Year', project.year],
    ['Built area', project.builtArea],
    ['Duration', project.duration],
  ].filter((spec): spec is [string, string] => Boolean(spec[1]));
  const narrative = [
    ['challenge', 'The challenge', project.challenge],
    ['response', 'What we did', project.response],
    ['outcome', 'Outcome', project.outcome],
  ].filter((part): part is [string, string, string] => Boolean(part[2]));

  return createPortal(
    <div
      ref={dialogRef}
      role="dialog"
      aria-modal="true"
      aria-labelledby="project-overlay-title"
      className="project-overlay-portal"
      data-testid="project-overlay"
    >
      {/* 40% Backdrop Dimmer */}
      <div
        ref={backdropRef}
        className="project-overlay-backdrop"
        onClick={handleBackdropClick}
        onWheel={handleBackdropWheel}
        aria-hidden="true"
      />

      {/* Riser Sheet */}
      <div ref={sheetRef} className="project-overlay-sheet">
        {/* Outside the scrolling content, so it stays in reach */}
        <button
          ref={closeBtnRef}
          type="button"
          className="project-overlay-close-btn"
          onClick={onClose}
          aria-label="Close project detail"
        >
          Close
        </button>
        {/* data-lenis-prevent: the paused page scroller would otherwise swallow wheel and trackpad */}
        <div ref={scrollRef} className="project-overlay-scroll-container" data-lenis-prevent>
          <header className="project-overlay-header">
            <h2 id="project-overlay-title" className="project-overlay-title">
              {project.name}
            </h2>
            <p className="project-overlay-role">{project.summary}</p>
          </header>

          {specs.length > 0 && (
            <dl className="project-overlay-specs" aria-label="Project specifications">
              {specs.map(([key, value]) => (
                <div key={key} className="project-spec-item">
                  <dt className="project-spec-key">{key}</dt>
                  <dd className="project-spec-val">{value}</dd>
                </div>
              ))}
            </dl>
          )}

          {narrative.map(([id, heading, text]) => (
            <section
              key={id}
              className="project-overlay-section"
              aria-labelledby={`project-${id}-heading`}
            >
              <h3 id={`project-${id}-heading`} className="project-overlay-section-title">
                {heading}
              </h3>
              <p className="project-overlay-brief-text">{text}</p>
            </section>
          ))}

          <section className="project-overlay-section" aria-labelledby="project-gallery-heading">
            <h3 id="project-gallery-heading" className="project-overlay-section-title">
              Photos
            </h3>
            <div className="project-overlay-gallery-grid">
              {project.photos.map((photo) => (
                <figure key={photo.src} className="project-overlay-figure">
                  <img
                    className="project-overlay-photo"
                    src={photo.small}
                    srcSet={`${photo.small} ${photo.smallWidth}w, ${photo.src} ${photo.width}w`}
                    sizes="(width < 640px) 100vw, 30vw"
                    width={photo.width}
                    height={photo.height}
                    alt=""
                    loading="lazy"
                    decoding="async"
                  />
                  <figcaption className="project-overlay-caption">{photo.caption}</figcaption>
                </figure>
              ))}
            </div>
          </section>

          {/* Previous / Next Project Controls (plain text links, no arrows) */}
          <footer className="project-overlay-footer">
            <div className="project-adjacent-links" aria-label="Adjacent project navigation">
              {prevProject && (
                <button
                  type="button"
                  className="project-adjacent-btn"
                  onClick={() => onSelectProject(prevProject.id)}
                >
                  Previous: {prevProject.name}
                </button>
              )}
              {nextProject && (
                <button
                  type="button"
                  className="project-adjacent-btn"
                  onClick={() => onSelectProject(nextProject.id)}
                >
                  Next: {nextProject.name}
                </button>
              )}
            </div>
          </footer>
        </div>
      </div>
    </div>,
    document.body,
  );
}
