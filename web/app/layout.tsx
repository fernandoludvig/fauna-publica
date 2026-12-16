import type { Metadata } from "next";
import { JetBrains_Mono, Plus_Jakarta_Sans } from "next/font/google";
import Script from "next/script";
import "./globals.css";

const sans = Plus_Jakarta_Sans({
  subsets: ["latin"],
  variable: "--font-sans-loaded",
  weight: ["400", "500", "600", "700", "800"],
});

const mono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-mono-loaded",
  weight: ["400", "500", "600"],
});

const THEME_SCRIPT = `try{var t=localStorage.getItem("tema");if(t!=="dark"&&t!=="light")t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";document.documentElement.dataset.theme=t;var l=localStorage.getItem("idioma");if(l==="en"||l==="pt"){document.documentElement.dataset.lang=l;document.documentElement.lang=l==="en"?"en":"pt-BR"}}catch(e){}`;

export const metadata: Metadata = {
  metadataBase: new URL("https://fauna-publica.vercel.app"),
  title: "Fauna Pública · Orçamento e Obras Federais",
  description: "Pergunte sobre gastos do governo federal (Tuca) e obras públicas federais paradas (Pinta), com o SQL e a fonte de cada número.",
  openGraph: {
    title: "Fauna Pública · Orçamento e Obras Federais",
    description: "Pergunte sobre gastos do governo federal (Tuca) e obras públicas federais paradas (Pinta), com o SQL e a fonte de cada número.",
    url: "https://fauna-publica.vercel.app",
    siteName: "Fauna Pública",
    locale: "pt_BR",
    type: "website",
    images: [{ url: "/og-image.png", width: 1200, height: 630, alt: "Fauna Pública — Tuca e Pinta" }],
  },
  twitter: {
    card: "summary_large_image",
    title: "Fauna Pública · Orçamento e Obras Federais",
    description: "Pergunte sobre gastos do governo federal (Tuca) e obras públicas federais paradas (Pinta), com o SQL e a fonte de cada número.",
    images: ["/og-image.png"],
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR" className={`${sans.variable} ${mono.variable}`} suppressHydrationWarning>
      <body className="min-h-dvh font-sans antialiased selection:bg-[#e8820f]/20">
        {/* before hydration, so a dark-mode visitor never sees a white flash */}
        <Script id="tema" strategy="beforeInteractive">{THEME_SCRIPT}</Script>
        {children}
      </body>
    </html>
  );
}
