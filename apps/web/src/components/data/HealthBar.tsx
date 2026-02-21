"use client";

import { useDataHealth } from "@/hooks/use-data-health";
import { cn } from "@/lib/utils";
import { formatDistanceToNow } from "date-fns";

const SOURCE_LABELS: Record<string, string> = {
  btc_klines_1h: "klines 1h",
  btc_klines_5m: "klines 5m",
  funding: "funding",
  open_interest: "OI",
  polymarket: "polymarket",
  google_trends: "trends",
  eth_klines_1h: "ETH 1h",
};

export function HealthBar() {
  const { data, isLoading } = useDataHealth();

  if (isLoading) {
    return (
      <div className="flex items-center gap-3 rounded-lg bg-card border border-border px-4 py-3 animate-pulse">
        {[1, 2, 3, 4, 5, 6].map((i) => (
          <div key={i} className="h-3 w-20 bg-muted rounded" />
        ))}
      </div>
    );
  }

  if (!data) return null;

  return (
    <div className="flex flex-wrap items-center gap-4 rounded-lg bg-card border border-border px-4 py-3">
      {data.sources.map((s) => (
        <div key={s.source} className="flex items-center gap-1.5 text-xs">
          <div
            className={cn(
              "h-2 w-2 rounded-full",
              s.status === "healthy" && "bg-primary",
              s.status === "stale" && "bg-yellow-500",
              (s.status === "unhealthy" || s.status === "missing") && "bg-destructive"
            )}
          />
          <span className="text-muted-foreground">
            {SOURCE_LABELS[s.source] || s.source}
          </span>
          {s.last_success_at && (
            <span className="text-muted-foreground/50">
              ({formatDistanceToNow(new Date(s.last_success_at))})
            </span>
          )}
        </div>
      ))}
    </div>
  );
}
