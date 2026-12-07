"use client";

import { Check, Copy } from "lucide-react";
import { useState, type ReactNode } from "react";

import { cn } from "@/lib/format";

const KEYWORDS = new Set(
  ("select from where group by order having limit with as and or not in is null case when then else end on join left " +
    "right inner outer full union all distinct filter over partition qualify between like ilike asc desc nulls last first " +
    "interval date timestamp true false cast").split(" "),
);
const FUNCS = new Set(
  "sum count avg min max round median strftime date_trunc coalesce nullif abs extract cast lag lead row_number rank stddev".split(" "),
);

/** Tiny, dependency-free SQL highlighter (display only). */
function highlight(sql: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(--[^\n]*)|('(?:[^']|'')*')|(\b\d+(?:\.\d+)?\b)|([A-Za-z_][A-Za-z0-9_]*)|(\s+)|(.)/g;
  let m: RegExpExecArray | null;
  let i = 0;
  while ((m = re.exec(sql))) {
    const [tok, cm, str, num, word] = m;
    const k = i++;
    if (cm) out.push(<span key={k} className="sql-cm">{tok}</span>);
    else if (str) out.push(<span key={k} className="sql-str">{tok}</span>);
    else if (num) out.push(<span key={k} className="sql-num">{tok}</span>);
    else if (word && KEYWORDS.has(word.toLowerCase())) out.push(<span key={k} className="sql-kw">{tok}</span>);
    else if (word && FUNCS.has(word.toLowerCase())) out.push(<span key={k} className="sql-fn">{tok}</span>);
    else out.push(tok);
  }
  return out;
}

export function SqlBlock({ sql, className, maxHeight = 220 }: { sql: string; className?: string; maxHeight?: number }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className={cn("group relative rounded-lg border border-line bg-surface-2", className)}>
      <button
        onClick={() => {
          navigator.clipboard?.writeText(sql);
          setCopied(true);
          setTimeout(() => setCopied(false), 1200);
        }}
        className="absolute right-2 top-2 rounded-md p-1 text-ink-3 opacity-0 transition hover:bg-surface hover:text-ink group-hover:opacity-100"
        aria-label="Copy SQL"
      >
        {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
      </button>
      <pre className="overflow-auto p-3 font-mono text-[11.5px] leading-relaxed text-ink" style={{ maxHeight }}>
        <code>{highlight(sql.trim())}</code>
      </pre>
    </div>
  );
}
