"use client";

import { TrendingUp, TrendingDown, ArrowUpDown } from "lucide-react";
import { useBtcPrice } from "@/hooks/use-btc-price";
import { cn } from "@/lib/utils";

export function BtcPriceCard() {
  const { data, isLoading, error } = useBtcPrice();

  if (isLoading) {
    return (
      <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
        <div className="h-4 w-24 bg-muted rounded mb-4" />
        <div className="h-8 w-40 bg-muted rounded mb-2" />
        <div className="h-4 w-20 bg-muted rounded" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">Failed to load price</p>
      </div>
    );
  }

  const price = Number(data.lastPrice);
  const changePct = Number(data.priceChangePercent);
  const high = Number(data.highPrice);
  const low = Number(data.lowPrice);
  const isUp = changePct >= 0;

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <div className="flex items-center justify-between mb-1">
        <span className="text-sm text-muted-foreground">BTC / USDT</span>
        {isUp ? (
          <TrendingUp className="h-4 w-4 text-primary" />
        ) : (
          <TrendingDown className="h-4 w-4 text-destructive" />
        )}
      </div>

      <p className="text-3xl font-bold font-mono tracking-tight">
        ${price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
      </p>

      <p
        className={cn(
          "mt-1 text-sm font-mono font-medium",
          isUp ? "text-primary" : "text-destructive"
        )}
      >
        {isUp ? "+" : ""}
        {changePct.toFixed(2)}% (24h)
      </p>

      <div className="mt-4 flex items-center gap-4 text-xs text-muted-foreground">
        <div className="flex items-center gap-1">
          <ArrowUpDown className="h-3 w-3" />
          <span>
            H: ${high.toLocaleString(undefined, { maximumFractionDigits: 0 })}
          </span>
        </div>
        <div>
          L: ${low.toLocaleString(undefined, { maximumFractionDigits: 0 })}
        </div>
      </div>
    </div>
  );
}
