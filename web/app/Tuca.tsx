"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Tuca: the site's interactive mascot, inspired by plush AI companions.
 * Small sizes sit in a cream badge cropped to the head; large ones stand free
 * with real-time pointer tracking, spring squash-and-stretch, natural blinks,
 * hover greetings, and tap/click reactions.
 */

export type TucaMood = "idle" | "happy" | "curious" | "thinking" | "eureka" | "confused";

type FrameKey = TucaMood | "blink";

const FRAMES: Record<FrameKey, string> = {
  idle: "/tuca.webp",
  blink: "/tuca-piscando.webp",
  happy: "/tuca-oi.webp",
  curious: "/tuca-curioso.webp",
  thinking: "/tuca-pensando.webp",
  eureka: "/tuca-achou.webp",
  confused: "/tuca-confuso.webp",
};

const ALL_FRAME_KEYS: FrameKey[] = ["idle", "blink", "happy", "curious", "thinking", "eureka", "confused"];

const preloadedImages: HTMLImageElement[] = [];

export function preloadTucaAssets() {
  if (typeof window === "undefined" || preloadedImages.length > 0) return;
  for (const src of Object.values(FRAMES)) {
    const img = new Image();
    img.decoding = "sync";
    img.src = src;
    img.decode?.().catch(() => {});
    preloadedImages.push(img);
  }
}

// where the head sits in tuca.webp, as fractions of the image: small badges zoom in on it
const HEAD = { x: 0.47, y: 0.33 };
const SMALL = 56;

const MOOD_CLASS: Record<TucaMood, string> = {
  idle: "",
  happy: "tuca-happy",
  curious: "tuca-curious",
  thinking: "tuca-thinking",
  eureka: "tuca-eureka",
  confused: "tuca-confused",
};

type Sparkle = {
  id: number;
  x: number;
  y: number;
  tx: number;
  ty: number;
  rot: number;
  size: number;
  color: string;
  shape: "star" | "heart" | "dot";
};

const SPARKLE_COLORS = ["#f1bd45", "#e8820f", "#f2a2a8", "#7cc6e8"];

type TucaProps = {
  size?: number;
  mood?: TucaMood;
  thinking?: boolean;
  interactive?: boolean;
  trackPointer?: boolean;
  lookAt?: "default" | "down" | "up";
  onPoke?: (count: number, mood: TucaMood) => void;
  onHoverChange?: (hovering: boolean) => void;
  className?: string;
};

export function Tuca({
  size = 48,
  mood,
  thinking = false,
  interactive,
  trackPointer,
  lookAt = "default",
  onPoke,
  onHoverChange,
  className = "",
}: TucaProps) {
  const baseMood: TucaMood = mood ?? (thinking ? "thinking" : "idle");
  const isLarge = size > SMALL;
  const isInteractive = interactive ?? isLarge;
  const shouldTrack = trackPointer ?? isInteractive;

  if (!isLarge) {
    return <TucaBadge size={size} mood={baseMood} className={className} />;
  }

  return (
    <InteractiveTuca
      size={size}
      baseMood={baseMood}
      interactive={isInteractive}
      trackPointer={shouldTrack}
      lookAt={lookAt}
      onPoke={onPoke}
      onHoverChange={onHoverChange}
      className={className}
    />
  );
}

/** Small circular head-crop badge (header, "O Tuca explica"), with gentle hover wink/wave. */
function TucaBadge({ size, mood, className }: { size: number; mood: TucaMood; className: string }) {
  const [hovered, setHovered] = useState(false);
  const shownMood: TucaMood = hovered && mood === "idle" ? "happy" : mood;
  const src = FRAMES[shownMood];
  const img = size * 1.9;
  const shift = { x: (0.5 - HEAD.x) * img, y: (0.5 - HEAD.y) * img };

  return (
    <span
      onPointerEnter={() => setHovered(true)}
      onPointerLeave={() => setHovered(false)}
      className={`relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-[#F3E6CA] ring-1 ring-black/5 transition-transform duration-200 ease-out hover:scale-110 active:scale-95 ${className}`}
      style={{ width: size, height: size }}
    >
      <span
        className="flex shrink-0 items-center justify-center transition-transform duration-200"
        style={{ transform: `translate(${shift.x}px, ${shift.y}px) ${hovered ? "rotate(-4deg)" : ""}` }}
      >
        {/* eslint-disable-next-line @next/next/no-img-element -- static transparent webp */}
        <img
          src={src}
          alt="Tuca, o tucano que investiga o orçamento"
          width={img}
          height={img}
          className={`tuca ${MOOD_CLASS[shownMood]} max-w-none`}
          style={{ width: img, height: img }}
          draggable={false}
        />
      </span>
    </span>
  );
}

/** Full standing interactive Tuca with spring physics, gaze lean, blinks, hover greetings, and tap hops. */
function InteractiveTuca({
  size,
  baseMood,
  interactive,
  trackPointer,
  lookAt,
  onPoke,
  onHoverChange,
  className,
}: {
  size: number;
  baseMood: TucaMood;
  interactive: boolean;
  trackPointer: boolean;
  lookAt: "default" | "down" | "up";
  onPoke?: (count: number, mood: TucaMood) => void;
  onHoverChange?: (hovering: boolean) => void;
  className: string;
}) {
  const stageRef = useRef<HTMLDivElement | null>(null);
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const shadowRef = useRef<HTMLDivElement | null>(null);

  const [hovered, setHovered] = useState(false);
  const [blinking, setBlinking] = useState(false);
  const [pokeMood, setPokeMood] = useState<TucaMood | null>(null);
  const [dizzy, setDizzy] = useState(false);
  const [sparkles, setSparkles] = useState<Sparkle[]>([]);

  const pokeCountRef = useRef(0);
  const pokeTimesRef = useRef<number[]>([]);
  const pokeResetRef = useRef<number | null>(null);
  const sparkleIdRef = useRef(0);
  const prevFrameRef = useRef<FrameKey>(baseMood);

  // Spring physics state (mutated inside RAF, zero React re-renders per frame)
  const physRef = useRef({
    targetX: 0,
    targetY: 0,
    curX: 0,
    curY: 0,
    pressed: false,
    // 1D vertical hop spring
    jumpY: 0,
    jumpV: 0,
    // 1D squash-and-stretch spring (positive = wide/short, negative = tall/narrow)
    squash: 0,
    squashV: 0,
  });

  // Determine active mood & image frame
  const effectiveMood: TucaMood =
    pokeMood ??
    (hovered && baseMood !== "thinking"
      ? baseMood === "eureka"
        ? "eureka"
        : "happy"
      : baseMood);

  const activeFrame: FrameKey = effectiveMood === "idle" && blinking ? "blink" : effectiveMood;

  const spawnSparkles = useCallback((count: number, includeHearts = false) => {
    if (typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }
    const created: Sparkle[] = Array.from({ length: count }, (_, idx) => {
      const angle = (-Math.PI * 0.85) + (Math.PI * 0.7 * (idx + Math.random() * 0.6)) / Math.max(count, 1);
      const dist = 34 + Math.random() * 44;
      const shapes: Sparkle["shape"][] = includeHearts ? ["star", "heart", "star", "dot"] : ["star", "dot"];
      return {
        id: ++sparkleIdRef.current,
        x: 34 + Math.random() * 32,
        y: 22 + Math.random() * 28,
        tx: Math.cos(angle) * dist,
        ty: Math.sin(angle) * dist - 14,
        rot: (Math.random() - 0.5) * 90,
        size: 10 + Math.random() * 7,
        color: SPARKLE_COLORS[Math.floor(Math.random() * SPARKLE_COLORS.length)],
        shape: shapes[Math.floor(Math.random() * shapes.length)],
      };
    });
    setSparkles((prev) => [...prev.slice(-8), ...created]);
    const ids = new Set(created.map((s) => s.id));
    window.setTimeout(() => {
      setSparkles((prev) => prev.filter((s) => !ids.has(s.id)));
    }, 760);
  }, []);

  const impulse = useCallback((jumpV: number, squashV: number) => {
    physRef.current.jumpV += jumpV;
    physRef.current.squashV += squashV;
  }, []);

  // Preload all Tuca expressions once
  useEffect(() => {
    preloadTucaAssets();
  }, []);

  // Pop softly whenever mood changes (classic squash-and-stretch beat makes sprite changes feel liquid)
  useEffect(() => {
    const prev = prevFrameRef.current;
    prevFrameRef.current = activeFrame;
    if (prev === activeFrame) return;
    // Don't bounce on silent blinks
    if ((prev === "idle" && activeFrame === "blink") || (prev === "blink" && activeFrame === "idle")) {
      return;
    }
    impulse(-105, 1.45);
    if (activeFrame === "eureka") {
      spawnSparkles(5, false);
    }
  }, [activeFrame, impulse, spawnSparkles]);

  // Natural organic blinking while idle
  useEffect(() => {
    if (effectiveMood !== "idle") return;
    if (typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }

    let timerA: number;
    let timerB: number;
    let timerC: number;
    let timerD: number;
    let cancelled = false;

    const schedule = () => {
      const wait = 2600 + Math.random() * 3200;
      timerA = window.setTimeout(() => {
        if (cancelled) return;
        setBlinking(true);
        timerB = window.setTimeout(() => {
          if (cancelled) return;
          setBlinking(false);
          // Occasional cute double-blink
          if (Math.random() < 0.24) {
            timerC = window.setTimeout(() => {
              if (cancelled) return;
              setBlinking(true);
              timerD = window.setTimeout(() => {
                if (cancelled) return;
                setBlinking(false);
                schedule();
              }, 125);
            }, 120);
          } else {
            schedule();
          }
        }, 145);
      }, wait);
    };

    const timerReset = window.setTimeout(() => {
      if (!cancelled) setBlinking(false);
    }, 0);
    schedule();
    return () => {
      cancelled = true;
      window.clearTimeout(timerReset);
      window.clearTimeout(timerA);
      window.clearTimeout(timerB);
      window.clearTimeout(timerC);
      window.clearTimeout(timerD);
    };
  }, [effectiveMood]);

  // Pointer tracking + 60fps damped spring physics loop
  useEffect(() => {
    if (!interactive) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) return;

    const onPointerMove = (e: PointerEvent) => {
      if (!trackPointer || !stageRef.current) return;
      const rect = stageRef.current.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) return;
      const cx = rect.left + rect.width * 0.5;
      const cy = rect.top + rect.height * 0.45;
      const dx = (e.clientX - cx) / 280;
      const dy = (e.clientY - cy) / 260;
      physRef.current.targetX = Math.tanh(dx);
      physRef.current.targetY = Math.tanh(dy);
    };

    const onPointerLeaveWindow = () => {
      physRef.current.targetX = 0;
      physRef.current.targetY = 0;
    };

    if (trackPointer) {
      window.addEventListener("pointermove", onPointerMove, { passive: true });
      document.addEventListener("pointerleave", onPointerLeaveWindow);
    }

    let rafId = 0;
    let lastTime = performance.now();

    const tick = (now: number) => {
      const dt = Math.min(0.032, (now - lastTime) / 1000);
      lastTime = now;
      const p = physRef.current;

      // Bias gaze slightly toward the search box when lookAt === "down"
      const biasY = lookAt === "down" ? 0.52 : lookAt === "up" ? -0.4 : 0;
      const goalX = p.targetX;
      const goalY = Math.max(-1, Math.min(1, p.targetY * 0.75 + biasY));

      // Smooth exponential follow for gaze
      const follow = 1 - Math.exp(-9.5 * dt);
      p.curX += (goalX - p.curX) * follow;
      p.curY += (goalY - p.curY) * follow;

      // Damped spring for vertical hop
      const jumpTarget = p.pressed ? 5 : 0;
      const jumpAcc = (jumpTarget - p.jumpY) * 230 - p.jumpV * 16;
      p.jumpV += jumpAcc * dt;
      p.jumpY += p.jumpV * dt;

      // Damped spring for plush squash-and-stretch
      const squashTarget = p.pressed ? 0.1 : 0;
      const squashAcc = (squashTarget - p.squash) * 260 - p.squashV * 15;
      p.squashV += squashAcc * dt;
      p.squash += p.squashV * dt;

      const body = bodyRef.current;
      if (body) {
        const tx = p.curX * 6.5;
        const ty = p.curY * 4.5 + p.jumpY;
        const ry = p.curX * 14;
        const rx = -p.curY * 9;
        const rz = p.curX * 4.2;
        const sx = 1 + p.squash;
        const sy = 1 - p.squash * 0.85;
        body.style.transform = `translate3d(${tx.toFixed(2)}px, ${ty.toFixed(2)}px, 0) rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg) rotateZ(${rz.toFixed(2)}deg) scale(${sx.toFixed(4)}, ${sy.toFixed(4)})`;
      }

      const shadow = shadowRef.current;
      if (shadow) {
        const lift = Math.max(0, -p.jumpY);
        const shadowScale = Math.max(0.68, 1 - lift * 0.014 + p.squash * 0.45);
        const shadowOpacity = Math.max(0.12, 0.28 - lift * 0.005);
        shadow.style.transform = `translateX(${(p.curX * 6).toFixed(1)}px) scale(${shadowScale.toFixed(3)})`;
        shadow.style.opacity = shadowOpacity.toFixed(3);
      }

      rafId = window.requestAnimationFrame(tick);
    };

    rafId = window.requestAnimationFrame(tick);

    return () => {
      window.cancelAnimationFrame(rafId);
      if (trackPointer) {
        window.removeEventListener("pointermove", onPointerMove);
        document.removeEventListener("pointerleave", onPointerLeaveWindow);
      }
    };
  }, [interactive, trackPointer, lookAt]);

  // Cleanup pending poke timer on unmount
  useEffect(() => {
    return () => {
      if (pokeResetRef.current) window.clearTimeout(pokeResetRef.current);
    };
  }, []);

  const handlePointerEnter = () => {
    if (!interactive) return;
    setHovered(true);
    onHoverChange?.(true);
    impulse(-125, 1.6);
    if (baseMood !== "thinking") {
      spawnSparkles(3, false);
    }
  };

  const handlePointerLeave = () => {
    if (!interactive) return;
    setHovered(false);
    physRef.current.pressed = false;
    onHoverChange?.(false);
  };

  const handlePointerDown = () => {
    if (!interactive) return;
    physRef.current.pressed = true;
  };

  const triggerPoke = () => {
    if (!interactive) return;
    physRef.current.pressed = false;

    const now = Date.now();
    pokeTimesRef.current = [...pokeTimesRef.current.filter((t) => now - t < 3800), now];
    pokeCountRef.current += 1;
    const rapidCount = pokeTimesRef.current.length;

    let nextMood: TucaMood;
    if (baseMood === "thinking") {
      nextMood = "thinking";
      impulse(-180, -1.8);
      spawnSparkles(4, false);
    } else if (rapidCount >= 5) {
      nextMood = "confused";
      setDizzy(true);
      impulse(-160, 2.2);
      spawnSparkles(5, false);
      window.setTimeout(() => setDizzy(false), 1150);
      pokeTimesRef.current = [];
    } else {
      nextMood = pokeCountRef.current % 2 === 1 ? "eureka" : "happy";
      impulse(-245, -2.35);
      spawnSparkles(5, true);
    }

    setPokeMood(nextMood);
    onPoke?.(pokeCountRef.current, nextMood);

    if (pokeResetRef.current) window.clearTimeout(pokeResetRef.current);
    pokeResetRef.current = window.setTimeout(() => {
      setPokeMood(null);
    }, rapidCount >= 5 ? 2200 : 1800);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (!interactive) return;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      triggerPoke();
    }
  };

  return (
    <div
      ref={stageRef}
      role={interactive ? "button" : undefined}
      tabIndex={interactive ? 0 : undefined}
      aria-label={interactive ? "Interagir com o Tuca, o mascote tucano do orçamento" : undefined}
      onPointerEnter={handlePointerEnter}
      onPointerLeave={handlePointerLeave}
      onPointerDown={handlePointerDown}
      onPointerUp={() => {
        physRef.current.pressed = false;
      }}
      onPointerCancel={() => {
        physRef.current.pressed = false;
      }}
      onClick={triggerPoke}
      onKeyDown={handleKeyDown}
      className={`tuca-stage relative inline-flex shrink-0 flex-col items-center justify-center rounded-3xl h-[var(--tuca-size)] w-[var(--tuca-size)] max-w-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
        interactive ? "cursor-pointer" : ""
      } ${className}`}
      style={{ ["--tuca-size" as string]: `${size}px` }}
    >
      {/* Grounded contact shadow beneath Tuca's feet */}
      <div
        ref={shadowRef}
        aria-hidden="true"
        className="pointer-events-none absolute bottom-[3%] left-1/2 h-[9%] w-[56%] -translate-x-1/2 rounded-full bg-[#3a2810] blur-[7px] dark:bg-black"
        style={{ opacity: 0.24 }}
      />

      {/* Reactive 3D spring body */}
      <div ref={bodyRef} className="tuca-body relative h-full w-full">
        <div className={`tuca ${dizzy ? "tuca-dizzy" : MOOD_CLASS[effectiveMood]} relative h-full w-full dark:drop-shadow-[0_0_18px_rgba(243,230,202,0.28)]`}>
          {ALL_FRAME_KEYS.map((key) => {
            const active = key === activeFrame;
            // Keep idle solidly visible underneath blink so the body never dips in opacity or flashes the background
            const visible = active || (activeFrame === "blink" && key === "idle");
            return (
              // eslint-disable-next-line @next/next/no-img-element -- stacked transparent webps for zero-flicker atomic frame swaps
              <img
                key={key}
                src={FRAMES[key]}
                alt={active ? "Tuca, o tucano que investiga o orçamento" : ""}
                aria-hidden={!active}
                width={size}
                height={size}
                loading="eager"
                decoding="sync"
                draggable={false}
                className={`pointer-events-none absolute inset-0 h-full w-full object-contain ${
                  key === "blink" ? "z-10" : "z-0"
                } ${visible ? "opacity-100" : "opacity-0"}`}
              />
            );
          })}
        </div>
      </div>

      {/* Tactile floating sparkles & hearts on hover / tap / eureka */}
      {sparkles.length > 0 && (
        <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-visible">
          {sparkles.map((s) => (
            <span
              key={s.id}
              className="tuca-sparkle absolute"
              style={
                {
                  left: `${s.x}%`,
                  top: `${s.y}%`,
                  color: s.color,
                  width: s.size,
                  height: s.size,
                  "--tx": `${s.tx.toFixed(1)}px`,
                  "--ty": `${s.ty.toFixed(1)}px`,
                  "--rot": `${s.rot.toFixed(1)}deg`,
                } as React.CSSProperties
              }
            >
              {s.shape === "star" && (
                <svg viewBox="0 0 24 24" fill="currentColor" className="h-full w-full drop-shadow-sm">
                  <path d="M12 2l2.4 7.2L22 12l-7.6 2.8L12 22l-2.4-7.2L2 12l7.6-2.8L12 2z" />
                </svg>
              )}
              {s.shape === "heart" && (
                <svg viewBox="0 0 24 24" fill="currentColor" className="h-full w-full drop-shadow-sm">
                  <path d="M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z" />
                </svg>
              )}
              {s.shape === "dot" && <span className="block h-2 w-2 rounded-full bg-current" />}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
