"use client";

import { useState } from "react";
import { useDataKlines } from "@/hooks/use-data-klines";
import { cn } from "@/lib/utils";
import { VolumeChart } from "./VolumeChart";
import { PriceStats } from "./PriceStats";
import { CandlestickChart } from "./CandlestickChart";

const intervals = ["5m", "1h"];
const ranges = ["24h", "7d", "30d", "90d", "all"];
const symbols = ["BTCUSDT", "ETHUSDT"] as const;
type Symbol = (typeof symbols)[number];

const symbolLabels: Record<Symbol, string> = {
  BTCUSDT: "BTC",
  ETHUSDT: "ETH",
};

export function PriceExplorer() {
  const [interval, setInterval] = useState("1h");
  const [range, setRange] = useState("7d");
  const [symbol, setSymbol] = useState<Symbol>("BTCUSDT");
  const { data, isLoading, error } = useDataKlines(interval, range, symbol);

  if (isLoading) {
    return (
      <div className="space-y-4">
        <div className="flex gap-4">
          <div className="flex gap-1 rounded-lg bg-muted p-1">
            {intervals.map((i) => (
              <div key={i} className="px-3 py-1 text-sm rounded-md bg-muted animate-pulse w-10" />
            ))}
          </div>
        </div>
        <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
          <div className="h-4 w-40 bg-muted rounded mb-4" />
          <div className="h-64 bg-muted/30 rounded" />
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">Failed to load price data</p>
      </div>
    );
  }

  const candles = data.candles;
  if (candles.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">No candle data available for this range</p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Selectors */}
      <div className="flex flex-wrap items-center gap-4">
        {/* Symbol toggle */}
        <div className="flex gap-1 rounded-lg bg-muted p-1">
          {symbols.map((s) => (
            <button
              key={s}
              onClick={() => setSymbol(s)}
              className={cn(
                "px-3 py-1 text-sm rounded-md transition-colors",
                symbol === s
                  ? "bg-accent text-accent-foreground"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              {symbolLabels[s]}
            </button>
          ))}
        </div>

        {/* Interval selector */}
        <div className="flex gap-1 rounded-lg bg-muted p-1">
          {intervals.map((i) => (
            <button
              key={i}
              onClick={() => setInterval(i)}
              className={cn(
                "px-3 py-1 text-sm rounded-md transition-colors",
                interval === i
                  ? "bg-accent text-accent-foreground"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              {i}
            </button>
          ))}
        </div>

        {/* Range selector */}
        <div className="flex gap-1 rounded-lg bg-muted p-1">
          {ranges.map((r) => (
            <button
              key={r}
              onClick={() => setRange(r)}
              className={cn(
                "px-3 py-1 text-sm rounded-md transition-colors",
                range === r
                  ? "bg-accent text-accent-foreground"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              {r}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-4">
        <div className="lg:col-span-3 space-y-4">
          {/* Candlestick chart */}
          <div className="rounded-lg border border-border bg-card p-6">
            <h2 className="mb-4 text-sm font-medium text-muted-foreground">
              {symbolLabels[symbol]} Price — {interval} ({candles.length.toLocaleString()} candles)
            </h2>
            <CandlestickChart candles={candles} />
          </div>

          <VolumeChart candles={candles} />
        </div>

        <PriceStats candles={candles} stats={data.stats} interval={interval} />
      </div>
    </div>
  );
}
