"use client";

import { useDataHealth } from "@/hooks/use-data-health";
import { cn } from "@/lib/utils";
import { formatDistanceToNow } from "date-fns";

const SOURCE_LABELS: Record<string, string> = {
  btc_klines_1h: "Klines 1h",
  btc_klines_5m: "Klines 5m",
  eth_klines_1h: "ETH Klines 1h",
  funding: "Funding Rate",
  open_interest: "Open Interest",
  polymarket: "Polymarket",
  google_trends: "Google Trends",
  macro_es: "S&P 500 (ES)",
  macro_gc: "Gold (GC)",
  macro_dxy: "DXY",
};

function StatusDot({ status }: { status: string }) {
  return (
    <div
      className={cn(
        "h-2.5 w-2.5 rounded-full",
        status === "healthy" && "bg-primary",
        status === "stale" && "bg-yellow-500",
        (status === "unhealthy" || status === "missing") && "bg-destructive"
      )}
    />
  );
}

export function HealthTable() {
  const { data, isLoading, error } = useDataHealth();

  if (isLoading) {
    return (
      <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
        <div className="h-4 w-32 bg-muted rounded mb-4" />
        <div className="space-y-3">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div key={i} className="h-8 bg-muted rounded" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">Failed to load health data</p>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-sm font-medium text-muted-foreground">Data Sources</h3>
        <div className="flex items-center gap-1.5">
          <StatusDot status={data.overall_status} />
          <span className="text-xs capitalize text-muted-foreground">{data.overall_status}</span>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-border">
              <th className="text-left py-2 font-medium">Source</th>
              <th className="text-left py-2 font-medium">Status</th>
              <th className="text-left py-2 font-medium">Last Data</th>
              <th className="text-right py-2 font-medium">Records</th>
              <th className="text-right py-2 font-medium">Gaps</th>
            </tr>
          </thead>
          <tbody>
            {data.sources.map((source) => (
              <tr key={source.source} className="border-b border-border/50">
                <td className="py-2.5 font-mono text-xs">
                  {SOURCE_LABELS[source.source] || source.source}
                </td>
                <td className="py-2.5">
                  <div className="flex items-center gap-2">
                    <StatusDot status={source.status} />
                    <span className="text-xs capitalize">{source.status}</span>
                  </div>
                </td>
                <td className="py-2.5 text-xs text-muted-foreground">
                  {source.last_success_at
                    ? formatDistanceToNow(new Date(source.last_success_at), { addSuffix: true })
                    : "—"}
                </td>
                <td className="py-2.5 text-xs text-right font-mono">
                  {source.total_records?.toLocaleString() ?? "—"}
                </td>
                <td className="py-2.5 text-xs text-right font-mono">{source.gap_count ?? 0}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {data.feature_count != null && (
        <div className="mt-4 pt-4 border-t border-border flex items-center justify-between text-xs text-muted-foreground">
          <span>Feature rows: {data.feature_count.toLocaleString()}</span>
          {data.latest_feature_at && (
            <span>
              Latest:{" "}
              {formatDistanceToNow(new Date(data.latest_feature_at), { addSuffix: true })}
            </span>
          )}
        </div>
      )}
    </div>
  );
}
