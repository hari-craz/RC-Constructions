import { lazy, Suspense, type ComponentType } from 'react';
import { ProjectPreviewProvider } from './app/ProjectPreviewContext';
import { ScrollProvider } from './app/ScrollProvider';
import { Analytics } from './components/Analytics';
import { LoadingLine } from './components/LoadingLine';
import { Nav } from './components/Nav';
import { SheetStack } from './components/SheetStack';
import { StageLayer } from './components/StageLayer';
import { SurveyCursor } from './components/SurveyCursor';
import { useFirstInput } from './hooks/useFirstInput';
import { About } from './sections/About';
import { Completion } from './sections/Completion';
import { Contact } from './sections/Contact';
import { Founder } from './sections/Founder';
import { Gallery } from './sections/Gallery';
import { Hero } from './sections/Hero';
import { Process } from './sections/Process';
import { Projects } from './sections/Projects';
import { Services } from './sections/Services';
import './App.css';

// Its own chunk, with the list of pictures it plays: nothing of it shows before the first scroll.
// If it cannot be loaded the page simply stays without the building.
const Building = lazy<ComponentType>(() =>
  import('./components/Building/Building').catch(() => ({ default: () => null })),
);

/**
 * Main application entry for RC Constructions.
 * Phase 8 integrates LoadingLine sequence, SurveyCursor, and ProjectOverlay.
 */
export function App() {
  const buildingWanted = useFirstInput();

  return (
    <ScrollProvider>
      <ProjectPreviewProvider>
        <LoadingLine />
        <SurveyCursor />
        <Nav />
        <StageLayer />
        {buildingWanted && (
          <Suspense fallback={null}>
            <Building />
          </Suspense>
        )}
        <main id="main">
          <SheetStack>
            <Hero />
            <About />
            <Gallery />
            <Process />
            <Completion />
            <Services />
            <Projects />
            <Founder />
            <Contact />
          </SheetStack>
        </main>
        <Analytics />
      </ProjectPreviewProvider>
    </ScrollProvider>
  );
}
