import { describe, expect, it } from 'vitest';
import {
  getSectionById,
  getStageInView,
  isSiteWindowVisible,
  NAV_SECTIONS,
  PROCESS_STEP_STAGES,
  SECTIONS,
  STAGES,
} from './stages';

describe('story order and stage map', () => {
  it('lists the sections in the new reading order with unchanged ids', () => {
    expect(SECTIONS.map((s) => s.sectionId)).toEqual([
      'hero',
      'foundation',
      'gallery',
      'fitout',
      'completion',
      'structure',
      'envelope',
      'founder',
      'contact',
    ]);
  });

  it('has eight building stages in build order', () => {
    expect(STAGES.map((s) => s.id)).toEqual([
      'survey',
      'foundation',
      'structure',
      'envelope',
      'fitout',
      'completion',
      'external',
      'landscape',
    ]);
  });

  it('maps the six process steps: three complete the foundation, then structure, envelope, fit-out', () => {
    expect(PROCESS_STEP_STAGES.map((s) => `${s.stage}:${s.part}`)).toEqual([
      'foundation:1',
      'foundation:1',
      'foundation:1',
      'structure:0',
      'envelope:0',
      'fitout:0',
    ]);
    // About draws foundation part 0; every other part is drawn by the steps
    expect(STAGES.find((s) => s.id === 'foundation')?.parts).toBe(2);
    for (const id of ['structure', 'envelope', 'fitout'] as const) {
      expect(STAGES.find((s) => s.id === id)?.parts).toBe(1);
      expect(PROCESS_STEP_STAGES.filter((s) => s.stage === id)).toHaveLength(1);
    }
  });

  it('shows the window beside About, Process, Work delivered, Services and Projects only', () => {
    const shown = SECTIONS.filter((s) => isSiteWindowVisible(s.sectionId)).map((s) => s.sectionId);
    expect(shown).toEqual(['foundation', 'fitout', 'completion', 'structure', 'envelope']);
    expect(isSiteWindowVisible('about')).toBe(true);
  });

  it('carries on with outside work while Services and Projects are read', () => {
    expect(getStageInView('hero')).toBe('survey');
    expect(getStageInView('foundation')).toBe('foundation');
    expect(getStageInView('gallery')).toBe('foundation');
    expect(getStageInView('structure')).toBe('external');
    expect(getStageInView('envelope')).toBe('landscape');
  });

  it('lists indicator sections in page order and resolves the about alias', () => {
    expect(NAV_SECTIONS.map((s) => s.navLabel)).toEqual([
      'Principles',
      'What we built',
      'Process',
      'Track record',
      'Services',
      'Projects',
      'Contact',
    ]);
    expect(getSectionById('about')?.sectionId).toBe('foundation');
  });
});
