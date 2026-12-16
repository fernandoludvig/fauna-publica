import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Pergunte ao Orçamento",
  description: "Pergunte em português sobre os gastos do governo federal e veja de onde veio a resposta.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
