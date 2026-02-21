"use client";

import { useEffect, useRef } from "react";
import { createChart, CandlestickSeries } from "lightweight-charts";
import type { Candle } from "@/hooks/use-data-klines";

interface Props {
  candles: Candle[];
}

export function CandlestickChart({ candles }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!containerRef.current || candles.length === 0) return;

    const container = containerRef.current;

    const chart = createChart(container, {
      layout: {
        background: { color: "transparent" },
        textColor: "var(--muted-foreground)",
      },
      grid: {
        vertLines: { color: "var(--border)" },
        horzLines: { color: "var(--border)" },
      },
      rightPriceScale: {
        borderColor: "var(--border)",
      },
      timeScale: {
        borderColor: "var(--border)",
        timeVisible: true,
        secondsVisible: false,
      },
      crosshair: {
        vertLine: { color: "var(--muted-foreground)" },
        horzLine: { color: "var(--muted-foreground)" },
      },
      width: container.clientWidth,
      height: 300,
    });

    const series = chart.addSeries(CandlestickSeries, {
      upColor: "var(--chart-1)",
      downColor: "var(--destructive)",
      borderUpColor: "var(--chart-1)",
      borderDownColor: "var(--destructive)",
      wickUpColor: "var(--chart-1)",
      wickDownColor: "var(--destructive)",
    });

    series.setData(
      candles.map((c) => ({
        time: Math.floor(new Date(c.timestamp).getTime() / 1000) as Parameters<
          typeof series.setData
        >[0][number]["time"],
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      }))
    );

    chart.timeScale().fitContent();

    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (entry) {
        chart.applyOptions({ width: entry.contentRect.width });
      }
    });
    observer.observe(container);

    return () => {
      observer.disconnect();
      chart.remove();
    };
  }, [candles]);

  return <div ref={containerRef} style={{ height: 300 }} />;
}
