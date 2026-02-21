"use client";

import { useDataHealth } from "@/hooks/use-data-health";

export function QualityPanel() {
  const { data, isLoading } = useDataHealth();

  if (isLoading) {
    return (
      <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
        <div className="h-4 w-32 bg-muted rounded mb-4" />
        <div className="h-20 bg-muted/30 rounded" />
      </div>
    );
  }

  const quality = data?.quality;
  if (!quality) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <h3 className="text-sm font-medium text-muted-foreground mb-2">Data Quality</h3>
        <p className="text-sm text-muted-foreground">No quality data available</p>
      </div>
    );
  }

  const nullPct =
    quality.total > 0
      ? (((quality.null_open + quality.null_close) / (quality.total * 2)) * 100).toFixed(2)
      : "0";
  const outlierPct =
    quality.total > 0 ? ((quality.outlier_count / quality.total) * 100).toFixed(2) : "0";

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <h3 className="text-sm font-medium text-muted-foreground mb-4">Data Quality — Klines 1h</h3>
      <div className="grid grid-cols-2 gap-4">
        <div>
          <p className="text-xs text-muted-foreground">Total Candles</p>
          <p className="text-lg font-mono font-medium">{quality.total.toLocaleString()}</p>
        </div>
        <div>
          <p className="text-xs text-muted-foreground">Null Values</p>
          <p className="text-lg font-mono font-medium">{nullPct}%</p>
        </div>
        <div>
          <p className="text-xs text-muted-foreground">Outlier Returns</p>
          <p className="text-lg font-mono font-medium">{quality.outlier_count}</p>
        </div>
        <div>
          <p className="text-xs text-muted-foreground">Outlier Rate</p>
          <p className="text-lg font-mono font-medium">{outlierPct}%</p>
        </div>
      </div>
      <p className="mt-3 text-xs text-muted-foreground">
        Outliers: candles with |return| &gt; 10% in 1h
      </p>
    </div>
  );
}
