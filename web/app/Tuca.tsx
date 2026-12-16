"use client";

import { Mascot, preloadFrames, type MascotConfig, type MascotMood, type MascotProps } from "./Mascot";

export type TucaMood = MascotMood;

const TUCA_CONFIG: MascotConfig = {
  name: "Tuca",
  alt: "Tuca, o tucano que investiga o orçamento federal",
  ariaLabel: "Interagir com o Tuca, o mascote tucano do orçamento",
  frames: {
    idle: "/tuca.webp",
    blink: "/tuca-piscando.webp",
    happy: "/tuca-oi.webp",
    curious: "/tuca-curioso.webp",
    thinking: "/tuca-pensando.webp",
    eureka: "/tuca-achou.webp",
    confused: "/tuca-confuso.webp",
  },
  head: { x: 0.47, y: 0.33 },
  sparkleColors: ["#f1bd45", "#e8820f", "#f2a2a8", "#7cc6e8"],
};

export function preloadTucaAssets() {
  preloadFrames(TUCA_CONFIG.frames);
}

export function Tuca(props: MascotProps) {
  return <Mascot config={TUCA_CONFIG} {...props} />;
}
