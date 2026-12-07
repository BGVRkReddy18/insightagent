import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import { Suspense } from "react";

import { Nav, NavBar } from "@/components/nav";

import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: { default: "InsightAgent: your AI data analyst", template: "%s · InsightAgent" },
  description:
    "Upload a dataset, ask a question in plain English, and watch an AI analyst run read-only SQL, check its numbers and write an evidence-linked report.",
};

// Set the theme before first paint (no flash): saved choice, else the OS setting.
const themeScript = `(function(){try{var t=localStorage.getItem('theme');if(!t){t=window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'}document.documentElement.dataset.theme=t}catch(e){}})();`;

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" suppressHydrationWarning className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body className="flex min-h-full flex-col">
        <Suspense fallback={<NavBar path="" />}>
          <Nav />
        </Suspense>
        <main className="flex-1">{children}</main>
        <footer className="border-t border-line py-6 text-center text-xs text-ink-3">
          InsightAgent · an open portfolio project · read-only analysis, every number linked to its query
        </footer>
      </body>
    </html>
  );
}
