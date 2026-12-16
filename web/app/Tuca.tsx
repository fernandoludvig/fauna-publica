/** Tuca: the site's mascot, a transparent illustration. Small sizes sit in a cream badge cropped to the head; large ones stand free. */

// where the head sits in tuca.webp, as fractions of the image: small badges zoom in on it
const HEAD = { x: 0.47, y: 0.33 };
const SMALL = 56;

export function Tuca({ size = 48, thinking = false, className = "" }: { size?: number; thinking?: boolean; className?: string }) {
  const src = thinking ? "/tuca-pensando.webp" : "/tuca.webp";
  const alt = "Tuca, o tucano que investiga o orçamento";
  const animation = `tuca ${thinking ? "tuca-thinking" : ""}`;

  if (size > SMALL) {
    return (
      // eslint-disable-next-line @next/next/no-img-element -- one static webp, no resizing pipeline needed
      <img
        src={src}
        alt={alt}
        width={size}
        height={size}
        // a soft cream glow keeps the black body visible on the dark background
        className={`${animation} block shrink-0 dark:drop-shadow-[0_0_18px_rgba(243,230,202,0.28)] ${className}`}
        draggable={false}
      />
    );
  }

  const img = size * 1.9; // head only
  const shift = { x: (0.5 - HEAD.x) * img, y: (0.5 - HEAD.y) * img };
  return (
    <span
      className={`relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-[#F3E6CA] ring-1 ring-black/5 ${className}`}
      style={{ width: size, height: size }}
    >
      <span className="flex shrink-0 items-center justify-center" style={{ transform: `translate(${shift.x}px, ${shift.y}px)` }}>
        {/* eslint-disable-next-line @next/next/no-img-element -- one static webp, no resizing pipeline needed */}
        <img src={src} alt={alt} width={img} height={img} className={`${animation} max-w-none`} style={{ width: img, height: img }} draggable={false} />
      </span>
    </span>
  );
}
