"use client";

import { useBtcPrice } from "@/hooks/use-btc-price";

interface Candle {
  high: number;
  low: number;
}

interface Stats {
  total_candles: number;
  first_capture: string | null;
  last_capture: string | null;
}

export function PriceStats({
  candles,
  stats,
  interval,
}: {
  candles: Candle[];
  stats: Stats | null;
  interval: string;
}) {
  const { data: ticker } = useBtcPrice();

  const rangeHigh = candles.length ? Math.max(...candles.map((c) => c.high)) : 0;
  const rangeLow = candles.length ? Math.min(...candles.map((c) => c.low)) : 0;

  const fmt = (v: number) =>
    "$" + v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  return (
    <div className="rounded-lg border border-border bg-card p-6 space-y-4">
      <h3 className="text-sm font-medium text-muted-foreground">Stats</h3>

      {ticker && (
        <div>
          <p className="text-xs text-muted-foreground">Current Price</p>
          <p className="text-xl font-mono font-bold">{fmt(Number(ticker.lastPrice))}</p>
        </div>
      )}

      <div>
        <p className="text-xs text-muted-foreground">Range High</p>
        <p className="text-sm font-mono">{fmt(rangeHigh)}</p>
      </div>
      <div>
        <p className="text-xs text-muted-foreground">Range Low</p>
        <p className="text-sm font-mono">{fmt(rangeLow)}</p>
      </div>

      {stats && (
        <>
          <div className="pt-4 border-t border-border">
            <p className="text-xs text-muted-foreground">Total {interval} Candles</p>
            <p className="text-sm font-mono">{stats.total_candles.toLocaleString()}</p>
          </div>
          {stats.first_capture && (
            <div>
              <p className="text-xs text-muted-foreground">First Capture</p>
              <p className="text-xs font-mono">
                {new Date(stats.first_capture).toLocaleDateString()}
              </p>
            </div>
          )}
          {stats.last_capture && (
            <div>
              <p className="text-xs text-muted-foreground">Last Capture</p>
              <p className="text-xs font-mono">
                {new Date(stats.last_capture).toLocaleString()}
              </p>
            </div>
          )}
        </>
      )}
    </div>
  );
}
