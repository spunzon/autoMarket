"use client";

import Link from "next/link";
import { useDataHealth } from "@/hooks/use-data-health";

export function GapTable() {
  const { data, isLoading } = useDataHealth();

  if (isLoading) {
    return (
      <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
        <div className="h-4 w-32 bg-muted rounded mb-4" />
        <div className="h-20 bg-muted/30 rounded" />
      </div>
    );
  }

  const gaps = data?.gaps ?? [];

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <h3 className="text-sm font-medium text-muted-foreground mb-4">
        Klines 1h — Gaps ({gaps.length})
      </h3>

      {gaps.length === 0 ? (
        <p className="text-sm text-muted-foreground">No gaps detected</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border">
                <th className="text-left py-2 font-medium">Start</th>
                <th className="text-left py-2 font-medium">End</th>
                <th className="text-right py-2 font-medium">Duration</th>
                <th className="text-right py-2 font-medium" />
              </tr>
            </thead>
            <tbody>
              {gaps.map((gap, i) => (
                <tr key={i} className="border-b border-border/50">
                  <td className="py-2 text-xs font-mono">
                    {new Date(gap.gap_start).toLocaleString()}
                  </td>
                  <td className="py-2 text-xs font-mono">
                    {new Date(gap.gap_end).toLocaleString()}
                  </td>
                  <td className="py-2 text-xs text-right font-mono">{gap.gap_hours.toFixed(1)}h</td>
                  <td className="py-2 text-right">
                    <Link
                      href={`/data/price?interval=1h&range=all`}
                      className="text-xs text-chart-2 hover:underline"
                    >
                      View
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
