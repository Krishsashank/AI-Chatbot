import React from "react";

export function IconPlus({ className = "w-3.5 h-3.5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" className={className}>
      <path d="M8 3v10M3 8h10" strokeLinecap="square" />
    </svg>
  );
}

export function IconMic({ className = "w-4 h-4" }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" className={className}>
      <rect x="5.5" y="2" width="5" height="8" rx="2.5" />
      <path d="M3 8.5a5 5 0 0 0 10 0M8 13.5V15" strokeLinecap="round" />
    </svg>
  );
}

export function IconStop({ className = "w-3.5 h-3.5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" className={className}>
      <rect x="3.5" y="3.5" width="9" height="9" rx="1" />
    </svg>
  );
}

export function IconPaperclip({ className = "w-4 h-4" }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" className={className}>
      <path
        d="M11.5 5.5l-5.2 5.2a1.8 1.8 0 0 1-2.6-2.6l5.8-5.8a3 3 0 0 1 4.2 4.2l-5.8 5.8a4.2 4.2 0 0 1-6-6L7 1.2"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function IconTrash({ className = "w-3.5 h-3.5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" className={className}>
      <path d="M2.5 4h11M6 4V2.5h4V4M4.5 4l.5 9.5h6L11.5 4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function IconVolume({ className = "w-3.5 h-3.5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" className={className}>
      <path d="M2.5 6v4h3l3.5 3V3L5.5 6h-3z" strokeLinejoin="round" />
      <path d="M11.5 5.5a3.5 3.5 0 0 1 0 5M13.2 3.8a6 6 0 0 1 0 8.4" strokeLinecap="round" />
    </svg>
  );
}

export function IconPanelRight({ className = "w-4 h-4" }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" className={className}>
      <rect x="2" y="2.5" width="12" height="11" rx="1.5" />
      <path d="M10 2.5v11" />
    </svg>
  );
}
