"use client";

import { Moon, Sun } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { cn } from "@/lib/format";

const LINKS = [
  { href: "/app", label: "Workspace" },
  { href: "/eval", label: "Evaluation" },
  { href: "/about", label: "How it works" },
];

export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2 font-semibold tracking-tight text-ink", className)}>
      <svg viewBox="0 0 24 24" className="size-6" aria-hidden>
        <rect width="24" height="24" rx="7" className="fill-accent" />
        <path d="M6.5 16.5v-3M10.5 16.5v-6M14.5 16.5v-4.5M18 7.5l-3.2 3.2" stroke="white" strokeWidth="2" strokeLinecap="round" />
        <circle cx="18" cy="7" r="1.6" fill="white" />
      </svg>
      InsightAgent
    </span>
  );
}

export function GithubIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" className={className} fill="currentColor" aria-hidden>
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z" />
    </svg>
  );
}

export function ThemeToggle() {
  const [theme, setTheme] = useState<"light" | "dark" | null>(null);
  useEffect(() => {
    setTheme(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
  }, []);
  const toggle = () => {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
    setTheme(next);
  };
  return (
    <button onClick={toggle} className="rounded-lg p-2 text-ink-2 transition hover:bg-surface-2 hover:text-ink" aria-label="Toggle dark mode">
      {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </button>
  );
}

export function Nav() {
  return <NavBar path={usePathname() ?? ""} />;
}

/** The bar itself; rendered without an active tab while the URL is not yet known. */
export function NavBar({ path }: { path: string }) {
  return (
    <header className="sticky top-0 z-40 border-b border-line bg-page/80 backdrop-blur-md">
      <div className="mx-auto flex h-14 max-w-7xl items-center gap-6 px-4 sm:px-6">
        <Link href="/" aria-label="InsightAgent home">
          <Logo />
        </Link>
        <nav className="hidden items-center gap-1 sm:flex">
          {LINKS.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              className={cn(
                "rounded-lg px-3 py-1.5 text-sm transition",
                path?.startsWith(l.href) ? "bg-surface-2 text-ink" : "text-ink-2 hover:text-ink",
              )}
            >
              {l.label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-1">
          <a
            href="https://github.com/BGVRkReddy18/insightagent"
            target="_blank"
            rel="noreferrer"
            className="rounded-lg p-2 text-ink-2 transition hover:bg-surface-2 hover:text-ink"
            aria-label="GitHub"
          >
            <GithubIcon className="size-4" />
          </a>
          <ThemeToggle />
          <Link href="/app" className="ml-1 hidden h-8 items-center rounded-lg bg-accent px-3 text-xs font-medium text-accent-ink transition hover:brightness-110 sm:inline-flex">
            Open workspace
          </Link>
        </div>
      </div>
      <nav className="flex gap-1 overflow-x-auto px-4 pb-2 sm:hidden">
        {LINKS.map((l) => (
          <Link key={l.href} href={l.href} className={cn("rounded-lg px-3 py-1 text-sm", path?.startsWith(l.href) ? "bg-surface-2 text-ink" : "text-ink-2")}>
            {l.label}
          </Link>
        ))}
      </nav>
    </header>
  );
}
