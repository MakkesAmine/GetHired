"use client";

import { useRef, useState } from "react";

const Bin = () => (
  <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M4 7h16M9 7V4h6v3M6 7l1 12a2 2 0 002 2h6a2 2 0 002-2l1-12M10 11v6M14 11v6" />
  </svg>
);

/** A deletion that cannot be undone: a first click asks, a second one, on a red button, does it. */
export function DeleteButton({ label, confirmLabel, cancelLabel, onConfirm }: {
  label: string;
  confirmLabel: string;
  cancelLabel: string;
  onConfirm: () => unknown;
}) {
  const [asking, setAsking] = useState(false);
  const done = useRef(false); // a double click must not delete twice

  if (!asking) {
    return (
      <button type="button" className="btn ghost danger" onClick={() => setAsking(true)}>
        <Bin />
        {label}
      </button>
    );
  }
  return (
    <div className="row">
      <button
        type="button"
        className="btn danger"
        onClick={async () => {
          if (done.current) return;
          done.current = true;
          try {
            await onConfirm();
          } finally {
            done.current = false;
          }
        }}
      >
        {confirmLabel}
      </button>
      <button type="button" className="btn ghost" autoFocus onClick={() => setAsking(false)}>
        {cancelLabel}
      </button>
    </div>
  );
}
