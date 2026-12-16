import type { Metadata } from "next";
import { Roboto } from "next/font/google";
import Script from "next/script";
import "./globals.css";

const roboto = Roboto({ subsets: ["latin"], variable: "--font-roboto", weight: ["400", "500", "700", "800", "900"] });

const THEME_SCRIPT = `try{var t=localStorage.getItem("tema");if(t!=="dark"&&t!=="light")t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";document.documentElement.dataset.theme=t}catch(e){}`;

export const metadata: Metadata = {
  title: "Tuca · pergunte sobre o orçamento federal",
  description: "Pergunte em português sobre os gastos do governo federal e veja de onde veio a resposta.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR" className={roboto.variable} suppressHydrationWarning>
      <body className="min-h-dvh font-sans antialiased">
        {/* before hydration, so a dark-mode visitor never sees a white flash */}
        <Script id="tema" strategy="beforeInteractive">{THEME_SCRIPT}</Script>
        {children}
      </body>
    </html>
  );
}
