/** Tuca: the site's mascot. A transparent illustration on a cream badge, so the black toucan stays visible in dark mode. */

// where the head sits in tuca.webp, as fractions of the image: small badges zoom in on it
const HEAD = { x: 0.47, y: 0.33 };
const SMALL = 56;

export function Tuca({ size = 48, thinking = false, className = "" }: { size?: number; thinking?: boolean; className?: string }) {
  const small = size <= SMALL;
  const img = size * (small ? 1.9 : 0.9); // small: head only; large: the whole body
  const shift = small ? { x: (0.5 - HEAD.x) * img, y: (0.5 - HEAD.y) * img } : { x: 0, y: 0 };
  return (
    <span
      className={`relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-[#F3E6CA] ring-1 ring-black/5 ${className}`}
      style={{ width: size, height: size }}
    >
      <span className="flex shrink-0 items-center justify-center" style={{ transform: `translate(${shift.x}px, ${shift.y}px)` }}>
        {/* eslint-disable-next-line @next/next/no-img-element -- one static webp, no resizing pipeline needed */}
        <img
          src={thinking ? "/tuca-pensando.webp" : "/tuca.webp"}
          alt="Tuca, o tucano que investiga o orçamento"
          width={img}
          height={img}
          className={`tuca max-w-none ${thinking ? "tuca-thinking" : ""}`}
          style={{ width: img, height: img }}
          draggable={false}
        />
      </span>
    </span>
  );
}
