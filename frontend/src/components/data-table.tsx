import { cn, fmtCell } from "@/lib/format";
import type { Cell } from "@/lib/types";

export function DataTable({
  columns,
  rows,
  maxHeight = 260,
  className,
  highlight,
}: {
  columns: string[];
  rows: Cell[][];
  maxHeight?: number;
  className?: string;
  highlight?: (row: Cell[]) => boolean;
}) {
  if (!columns.length) return <div className="text-sm text-ink-3">No columns.</div>;
  return (
    <div className={cn("overflow-auto rounded-lg border border-line", className)} style={{ maxHeight }}>
      <table className="w-full border-collapse text-xs">
        <thead className="sticky top-0 bg-surface-2">
          <tr>
            {columns.map((c) => (
              <th key={c} className="whitespace-nowrap border-b border-line px-3 py-2 text-left font-medium text-ink-2">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className={cn("border-b border-line last:border-0", highlight?.(r) && "bg-accent-soft")}>
              {r.map((v, j) => (
                <td
                  key={j}
                  className={cn(
                    "whitespace-nowrap px-3 py-1.5 text-ink",
                    typeof v === "number" && "text-right tabular-nums",
                    v === null && "text-ink-3 italic",
                  )}
                >
                  {fmtCell(v)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
