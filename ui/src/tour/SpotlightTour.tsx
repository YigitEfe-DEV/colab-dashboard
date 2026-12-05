import React, { useCallback, useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight, Check, X } from 'lucide-react';
import type { LanguageCode, TourSectionId } from '../types/api';
import type { Translations } from '../i18n/translations';
import { TOUR_SECTION_ORDER, TOUR_STEPS } from './tourSteps';

interface SpotlightTourProps {
  activeSection: TourSectionId | null;
  completedSections: string[];
  language: LanguageCode;
  t: Translations;
  onSelectSection: (section: TourSectionId) => void;
  onCompleteSection: (section: TourSectionId) => void;
  onClose: () => void;
}

interface TargetRect {
  top: number;
  left: number;
  width: number;
  height: number;
}

const PAD = 8;

export const SpotlightTour: React.FC<SpotlightTourProps> = ({
  activeSection,
  completedSections,
  language,
  t,
  onSelectSection,
  onCompleteSection,
  onClose,
}) => {
  const [stepIdx, setStepIdx] = useState(0);
  const [rect, setRect] = useState<TargetRect | null>(null);

  const steps = activeSection ? TOUR_STEPS[activeSection] : [];
  const currentStep = steps[stepIdx] ?? null;

  useEffect(() => {
    setStepIdx(0);
  }, [activeSection]);

  const measure = useCallback(() => {
    if (!currentStep) {
      setRect(null);
      return;
    }
    const el = document.querySelector(`[data-tour="${currentStep.target}"]`) as HTMLElement | null;
    if (!el) {
      setRect(null);
      return;
    }
    const r = el.getBoundingClientRect();
    setRect({
      top: Math.max(4, r.top - PAD),
      left: Math.max(4, r.left - PAD),
      width: r.width + PAD * 2,
      height: r.height + PAD * 2,
    });
  }, [currentStep]);

  useEffect(() => {
    if (!currentStep) return;
    const el = document.querySelector(`[data-tour="${currentStep.target}"]`) as HTMLElement | null;
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
    }
    // Measure immediately and again after smooth scroll settles
    measure();
    const t1 = setTimeout(measure, 120);
    const t2 = setTimeout(measure, 340);

    window.addEventListener('resize', measure);
    window.addEventListener('scroll', measure, true);
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
      window.removeEventListener('resize', measure);
      window.removeEventListener('scroll', measure, true);
    };
  }, [currentStep, measure]);

  useEffect(() => {
    if (!activeSection) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onCompleteSection(activeSection);
        onClose();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [activeSection, onCompleteSection, onClose]);

  if (!activeSection || !currentStep) return null;

  const isLast = stepIdx === steps.length - 1;

  const handleNext = () => {
    if (isLast) {
      onCompleteSection(activeSection);
      onClose();
    } else {
      setStepIdx((i) => i + 1);
    }
  };

  const handleSkip = () => {
    onCompleteSection(activeSection);
    onClose();
  };

  // Compute floating popover coordinates within viewport
  const cardWidth = 340;
  const cardHeightEst = 195;
  const vw = typeof window !== 'undefined' ? window.innerWidth : 1200;
  const vh = typeof window !== 'undefined' ? window.innerHeight : 800;

  let cardTop = Math.round((vh - cardHeightEst) / 2);
  let cardLeft = Math.round((vw - cardWidth) / 2);

  if (rect) {
    const spaceBelow = vh - (rect.top + rect.height);
    const spaceAbove = rect.top;
    if (spaceBelow >= cardHeightEst + 16) {
      cardTop = rect.top + rect.height + 12;
      cardLeft = Math.min(Math.max(12, rect.left), vw - cardWidth - 12);
    } else if (spaceAbove >= cardHeightEst + 16) {
      cardTop = rect.top - cardHeightEst - 12;
      cardLeft = Math.min(Math.max(12, rect.left), vw - cardWidth - 12);
    } else {
      cardTop = Math.min(Math.max(12, rect.top), vh - cardHeightEst - 12);
      const spaceRight = vw - (rect.left + rect.width);
      cardLeft =
        spaceRight >= cardWidth + 16
          ? rect.left + rect.width + 12
          : Math.max(12, rect.left - cardWidth - 12);
    }
  }

  return (
    <div className="tour-overlay" role="dialog" aria-modal="true">
      {/* Darkened backdrop with spotlight cutout */}
      {rect ? (
        <div
          className="tour-spotlight"
          style={{
            top: rect.top,
            left: rect.left,
            width: rect.width,
            height: rect.height,
          }}
        />
      ) : (
        <div className="tour-backdrop-full" />
      )}

      {/* Floating Coachmark Card */}
      <div
        className="tour-card"
        style={{
          top: cardTop,
          left: cardLeft,
          width: cardWidth,
        }}
      >
        <div className="tour-card-top">
          <span className="tour-step-badge">
            {t.tour.sections[activeSection]} · {stepIdx + 1} / {steps.length}
          </span>
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            style={{ width: 24, height: 24 }}
            onClick={handleSkip}
            aria-label={t.tour.skip}
          >
            <X size={14} />
          </button>
        </div>

        <h4 className="tour-card-title">{currentStep.title[language]}</h4>
        <p className="tour-card-body">{currentStep.body[language]}</p>

        {/* Section switcher pills */}
        <div className="tour-sections-bar">
          {TOUR_SECTION_ORDER.map((sec) => {
            const done = completedSections.includes(sec);
            const isCur = sec === activeSection;
            return (
              <button
                key={sec}
                type="button"
                className={`tour-sec-pill ${isCur ? 'active' : ''} ${done ? 'done' : ''}`}
                onClick={() => onSelectSection(sec)}
              >
                {done && <Check size={10} />}
                <span>{t.tour.sections[sec]}</span>
              </button>
            );
          })}
        </div>

        <div className="tour-card-actions">
          <button type="button" className="btn btn-ghost btn-sm" onClick={handleSkip}>
            {t.tour.skip}
          </button>
          <div style={{ display: 'flex', gap: 6 }}>
            <button
              type="button"
              className="btn btn-sm"
              disabled={stepIdx === 0}
              onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
            >
              <ChevronLeft size={13} />
              {t.tour.back}
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={handleNext}>
              {isLast ? t.tour.gotIt : t.tour.next}
              {isLast ? <Check size={13} /> : <ChevronRight size={13} />}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
