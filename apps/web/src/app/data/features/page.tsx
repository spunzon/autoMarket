"use client";

import { useState } from "react";
import { useFeatureData, useFeatureNames } from "@/hooks/use-data-features";
import { FeatureTimeline } from "@/components/data/FeatureTimeline";
import { FeatureDistribution } from "@/components/data/FeatureDistribution";
import { CorrelationMatrix } from "@/components/data/CorrelationMatrix";
import { cn } from "@/lib/utils";

const ranges = ["7d", "30d", "90d", "all"];

export default function DataFeaturesPage() {
  const [range, setRange] = useState("30d");
  const [selectedFeature, setSelectedFeature] = useState<string>("");
  const { data: featuresData, isLoading, error } = useFeatureData(range);
  const { data: namesData } = useFeatureNames();

  const names = namesData?.names ?? [];
  const features = featuresData?.features ?? [];

  // Auto-select first feature
  const activeName = selectedFeature || names[0] || "";

  if (isLoading) {
    return (
      <div className="space-y-6">
        <h1 className="text-2xl font-bold">Feature Explorer</h1>
        <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
          <div className="h-4 w-40 bg-muted rounded mb-4" />
          <div className="h-64 bg-muted/30 rounded" />
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="space-y-6">
        <h1 className="text-2xl font-bold">Feature Explorer</h1>
        <div className="rounded-lg border border-border bg-card p-6">
          <p className="text-sm text-muted-foreground">Failed to load feature data</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Feature Explorer</h1>

      {/* Controls */}
      <div className="flex flex-wrap items-center gap-4">
        <select
          value={activeName}
          onChange={(e) => setSelectedFeature(e.target.value)}
          className="rounded-lg border border-border bg-card px-3 py-2 text-sm font-mono focus:outline-none focus:ring-1 focus:ring-chart-2"
        >
          {names.map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>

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

        <span className="text-xs text-muted-foreground">
          {features.length} rows &middot; {names.length} features
        </span>
      </div>

      {activeName && features.length > 0 && (
        <>
          <FeatureTimeline features={features} selectedFeature={activeName} />
          <FeatureDistribution features={features} selectedFeature={activeName} />
        </>
      )}

      {names.length > 0 && features.length > 0 && (
        <CorrelationMatrix features={features} names={names} />
      )}
    </div>
  );
}
