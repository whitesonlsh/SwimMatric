import React, { useRef, useState } from 'react';
import { AlertCircle } from 'lucide-react';

interface Props {
  title?: string;
  text: string;
  className?: string;
}

/**
 * Circular exclamation-mark tooltip that sits cleanly inside its owning button/box/label,
 * prevents accidental parent clicks, and uses viewport-fixed positioning so it never clips.
 */
export const HelpTip: React.FC<Props> = ({ title, text, className = '' }) => {
  const ref = useRef<HTMLSpanElement>(null);
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null);

  const show = () => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const tooltipW = 280;
    let left = r.left + r.width / 2 - tooltipW / 2;
    if (left < 12) left = 12;
    if (left + tooltipW > window.innerWidth - 12) left = window.innerWidth - tooltipW - 12;
    let top = r.bottom + 8;
    if (top + 150 > window.innerHeight) {
      top = Math.max(12, r.top - 120);
    }
    setPos({ top, left });
  };

  return (
    <span
      ref={ref}
      onMouseEnter={show}
      onMouseLeave={() => setPos(null)}
      onFocus={show}
      onBlur={() => setPos(null)}
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
      }}
      onPointerDown={(e) => e.stopPropagation()}
      tabIndex={0}
      className={`inline-flex items-center align-middle opacity-70 hover:opacity-100 cursor-help ml-1 focus:outline-none ${className}`}
      aria-label={title || '说明'}
    >
      <AlertCircle className="w-3.5 h-3.5 shrink-0" />
      {pos && (
        <div
          style={{ position: 'fixed', top: pos.top, left: pos.left, width: 280 }}
          className="z-[9999] pointer-events-none rounded-xl bg-slate-900 text-slate-100 text-xs leading-relaxed p-3 shadow-xl border border-slate-700 text-left font-normal whitespace-pre-line"
        >
          {title && <div className="font-bold text-sky-300 mb-1">{title}</div>}
          <div>{text}</div>
        </div>
      )}
    </span>
  );
};
