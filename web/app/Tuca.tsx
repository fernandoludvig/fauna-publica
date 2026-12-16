"use client";

import { useId } from "react";

/** Tuca: the site's mascot, a round toucan chick with a magnifying glass. Drawn in SVG so it stays crisp at any size. */
export function Tuca({ size = 48, thinking = false, className = "" }: { size?: number; thinking?: boolean; className?: string }) {
  const id = useId(); // gradient ids must be unique when several Tucas share a page
  const beak = `${id}-beak`;
  const body = `${id}-body`;
  return (
    <svg
      viewBox="0 0 120 120"
      width={size}
      height={size}
      className={`tuca ${thinking ? "tuca-thinking" : ""} ${className}`}
      role="img"
      aria-label="Tuca, o tucano que investiga o orçamento"
    >
      <defs>
        <linearGradient id={beak} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#FFC93C" />
          <stop offset="1" stopColor="#FF8A1F" />
        </linearGradient>
        <radialGradient id={body} cx="0.4" cy="0.35" r="0.75">
          <stop offset="0" stopColor="#3a4152" />
          <stop offset="1" stopColor="#1c2029" />
        </radialGradient>
      </defs>

      {/* badge */}
      <circle cx="60" cy="60" r="58" fill="#FFF6E5" />
      <circle cx="60" cy="60" r="57.25" fill="none" stroke="#0b0b0b" strokeOpacity="0.08" strokeWidth="1.5" />

      {/* feet */}
      <ellipse cx="50" cy="101" rx="7" ry="3.5" fill="#FF9F2E" />
      <ellipse cx="70" cy="101" rx="7" ry="3.5" fill="#FF9F2E" />

      {/* body and the white throat of a toucan */}
      <ellipse cx="60" cy="68" rx="35" ry="33" fill={`url(#${body})`} />
      <ellipse cx="60" cy="70" rx="17" ry="11" fill="#FFF9EE" />

      {/* eyes with the blue ring */}
      <g className="tuca-eye">
        <circle cx="46" cy="52" r="9" fill="#5BC8F5" />
        <circle cx="46" cy="52" r="5.5" fill="#14161c" />
        <circle cx="47.8" cy="50.2" r="1.8" fill="#fff" />
      </g>
      <g className="tuca-eye">
        <circle cx="74" cy="52" r="9" fill="#5BC8F5" />
        <circle cx="74" cy="52" r="5.5" fill="#14161c" />
        <circle cx="75.8" cy="50.2" r="1.8" fill="#fff" />
      </g>

      {/* cheeks */}
      <circle cx="34" cy="62" r="4.5" fill="#FF8FA3" opacity="0.55" />
      <circle cx="86" cy="62" r="4.5" fill="#FF8FA3" opacity="0.55" />

      {/* the big beak: what makes a toucan read as a toucan */}
      <path d="M41 60 C41 53, 79 53, 79 60 C79 74, 69 88, 60 95 C51 88, 41 74, 41 60 Z" fill={`url(#${beak})`} />
      <path d="M56 89 C58 92, 62 92, 64 89 C63 92, 61 94.5, 60 95 C59 94.5, 57 92, 56 89 Z" fill="#2a1a10" />
      <path d="M43 63 C52 68, 68 68, 77 63" fill="none" stroke="#b85d10" strokeOpacity="0.5" strokeWidth="1.6" strokeLinecap="round" />
      <ellipse cx="52" cy="62" rx="5" ry="2.2" fill="#fff" opacity="0.45" />

      {/* magnifying glass, held by a wing */}
      <g className="tuca-lens">
        <line x1="91" y1="94" x2="101" y2="104" stroke="#8a5a2b" strokeWidth="5" strokeLinecap="round" />
        <circle cx="84" cy="86" r="11" fill="#bfeaf7" fillOpacity="0.55" stroke="#2b2f3a" strokeWidth="3.5" />
        <path d="M78 82 A7 7 0 0 1 84 78" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" opacity="0.9" />
      </g>
      <ellipse cx="90" cy="92" rx="7" ry="5" fill="#2a303d" transform="rotate(-35 90 92)" />
    </svg>
  );
}
