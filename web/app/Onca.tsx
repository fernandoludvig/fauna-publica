"use client";

import { Mascot, preloadFrames, type MascotConfig, type MascotMood, type MascotProps } from "./Mascot";

export type OncaMood = MascotMood;

const ONCA_CONFIG: MascotConfig = {
  name: "Pinta",
  alt: "Pinta, a onça que investiga obras públicas federais",
  ariaLabel: "Interagir com a Pinta, a onça das obras públicas federais",
  frames: {
    idle: "/onca.webp",
    blink: "/onca.webp",
    happy: "/onca.webp",
    curious: "/onca.webp",
    thinking: "/onca.webp",
    eureka: "/onca.webp",
    confused: "/onca-confusa.webp",
  },
  head: { x: 0.5, y: 0.38 },
  sparkleColors: ["#f1bd45", "#e8820f", "#f2a2a8", "#d99b26"],
};

export function preloadOncaAssets() {
  preloadFrames(ONCA_CONFIG.frames);
}

export function Onca(props: MascotProps) {
  return <Mascot config={ONCA_CONFIG} {...props} />;
}
