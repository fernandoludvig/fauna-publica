import type { Metadata } from "next";
import { Roboto } from "next/font/google";
import "./globals.css";

const roboto = Roboto({ subsets: ["latin"], variable: "--font-roboto", weight: ["400", "500", "700", "800", "900"] });

export const metadata: Metadata = {
  title: "Pergunte ao Orçamento",
  description: "Pergunte em português sobre os gastos do governo federal e veja de onde veio a resposta.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR" className={roboto.variable}>
      <body className="min-h-dvh font-sans antialiased">{children}</body>
    </html>
  );
}
