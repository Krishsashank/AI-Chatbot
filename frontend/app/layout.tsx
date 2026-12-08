import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Academic Workbench",
  description: "B.Tech study assistant with streaming chat, RAG notes, planner, voice, and vision.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="bg-obsidian-950 text-ink-primary antialiased selection:bg-obsidian-700">
        {children}
      </body>
    </html>
  );
}
