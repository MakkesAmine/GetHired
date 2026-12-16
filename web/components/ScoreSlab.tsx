"use client";

import { useReducedMotion, useMotionValue, useSpring, useTransform } from "motion/react";
import * as m from "motion/react-m";
import { useEffect, useId, useState, type ReactNode } from "react";

import { useCountUp } from "@/lib/useCountUp";

export type SlabState = "waiting" | "reading" | "done";

const CIRCUMFERENCE = 540.35; // 2 * pi * 86, the radius of the ring

interface Props {
  score: number | null;
  state: SlabState;
  title: string;
  stateLabel: string;
  outOf: string;
  verdict?: ReactNode;
  /** The little sheet that is read while waiting. */
  sheet?: boolean;
}

/** The scoreboard: the memorable object of the site. A ring that fills, digits that climb, a pen mark drawn
 * under the number once it is settled, and a slight tilt that follows the pointer, with a spring. */
export function ScoreSlab({ score, state, title, stateLabel, outOf, verdict, sheet = true }: Props) {
  const reduce = useReducedMotion();
  const gradient = `gold${useId().replace(/:/g, "")}`; // one per scoreboard: ids must not repeat on a page
  const shown = useCountUp(state === "done" ? score : null);
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (state !== "done") return;
    const frame = requestAnimationFrame(() => setArmed(true)); // after a first paint, so that the ring travels
    return () => cancelAnimationFrame(frame);
  }, [state]);

  const px = useMotionValue(0);
  const py = useMotionValue(0);
  const rotateY = useSpring(useTransform(px, [-0.5, 0.5], [-9, 9]), { stiffness: 180, damping: 18 });
  const rotateX = useSpring(useTransform(py, [-0.5, 0.5], [9, -9]), { stiffness: 180, damping: 18 });

  const offset = state === "done" && armed && score !== null ? CIRCUMFERENCE * (1 - score / 100) : CIRCUMFERENCE;
  const classes = ["slab", state === "waiting" ? "waiting" : "", state === "reading" ? "scanning" : "", state === "done" ? "done" : ""];

  return (
    <div
      className="tiltwrap"
      onPointerMove={(event) => {
        if (reduce) return;
        const box = event.currentTarget.getBoundingClientRect();
        px.set((event.clientX - box.left) / box.width - 0.5);
        py.set((event.clientY - box.top) / box.height - 0.5);
      }}
      onPointerLeave={() => {
        px.set(0);
        py.set(0);
      }}
    >
      <m.div className={classes.filter(Boolean).join(" ")} style={{ rotateX, rotateY }}>
        <div className="cap">
          <span>{title}</span>
          <span>{stateLabel}</span>
        </div>
        <div className="gauge">
          <svg viewBox="0 0 200 200" aria-hidden="true">
            <defs>
              <linearGradient id={gradient} x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stopColor="#FFD25A" />
                <stop offset="1" stopColor="#FF9A00" />
              </linearGradient>
            </defs>
            <circle className="track" cx="100" cy="100" r="86" fill="none" strokeWidth="14" />
            <circle
              className="val"
              stroke={`url(#${gradient})`}
              cx="100"
              cy="100"
              r="86"
              fill="none"
              strokeWidth="14"
              strokeDasharray={CIRCUMFERENCE}
              strokeDashoffset={offset}
            />
          </svg>
          <div className="num" aria-live="polite">
            <div>
              <strong>{String(shown).padStart(2, "0")}</strong>
              <br />
              <span>{outOf}</span>
            </div>
          </div>
          <svg className="swoosh" viewBox="0 0 300 60" aria-hidden="true">
            <path pathLength="1" d="M6 38 C 60 8, 150 8, 250 24 S 292 40, 220 46 C 150 52, 120 30, 190 18" />
          </svg>
        </div>
        <p className="verdict">{verdict ?? " "}</p>
        {sheet ? (
          <div className="sheet" aria-hidden="true">
            <i className="t" />
            <i />
            <i />
            <i />
            <i />
            <i />
            <i />
            <i />
          </div>
        ) : null}
      </m.div>
    </div>
  );
}
