"use client";

import { TrendingUp, TrendingDown } from "lucide-react";
import { usePrediction } from "@/hooks/use-models";
import { cn } from "@/lib/utils";

export function PredictionCard() {
  const { data, isLoading, error } = usePrediction();

  if (isLoading) {
    return (
      <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
        <div className="h-4 w-32 bg-muted rounded mb-4" />
        <div className="h-12 w-24 bg-muted rounded mb-2" />
        <div className="h-4 w-40 bg-muted rounded" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">No prediction available</p>
      </div>
    );
  }

  const isUp = data.direction === "up";
  const pct = (data.probability * 100).toFixed(1);

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <h3 className="text-sm font-medium text-muted-foreground mb-4">Current Prediction</h3>
      <div className="flex items-center gap-3 mb-3">
        {isUp ? (
          <TrendingUp className="h-8 w-8 text-green-500" />
        ) : (
          <TrendingDown className="h-8 w-8 text-red-500" />
        )}
        <span className={cn("text-3xl font-bold", isUp ? "text-green-500" : "text-red-500")}>
          {pct}%
        </span>
        <span className="text-lg text-muted-foreground">{isUp ? "UP" : "DOWN"}</span>
      </div>
      <div className="space-y-1 text-sm text-muted-foreground">
        <p>Model: {data.model_name}</p>
        {data.edge != null && <p>Edge: {(data.edge * 100).toFixed(2)}%</p>}
        {data.polymarket_price != null && (
          <p>Polymarket: {(data.polymarket_price * 100).toFixed(1)}%</p>
        )}
      </div>
    </div>
  );
}
