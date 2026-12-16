"use client";

import { Mascot, preloadFrames, type MascotConfig, type MascotMood, type MascotProps } from "./Mascot";

export type OncaMood = MascotMood;

const ONCA_CONFIG: MascotConfig = {
  name: "Onça",
  alt: "Onça, a investigadora de obras públicas federais",
  ariaLabel: "Interagir com a Onça, a mascote das obras públicas federais",
  frames: {
    idle: "/onca.webp",
    blink: "/onca-piscando.webp",
    happy: "/onca-oi.webp",
    curious: "/onca-curiosa.webp",
    thinking: "/onca-pensando.webp",
    eureka: "/onca-achou.webp",
    confused: "/onca-confusa.webp",
  },
  head: { x: 0.49, y: 0.35 },
  sparkleColors: ["#f1bd45", "#e8820f", "#f2a2a8", "#d99b26"],
};

export function preloadOncaAssets() {
  preloadFrames(ONCA_CONFIG.frames);
}

export function Onca(props: MascotProps) {
  return <Mascot config={ONCA_CONFIG} {...props} />;
}
