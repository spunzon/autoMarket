"use client";

import { useModels } from "@/hooks/use-models";
import { cn } from "@/lib/utils";

export function ModelPerformance() {
  const { data, isLoading, error } = useModels();

  if (isLoading) {
    return (
      <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
        <div className="h-4 w-40 bg-muted rounded mb-4" />
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-8 bg-muted rounded" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !data || data.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <h3 className="text-sm font-medium text-muted-foreground mb-2">Model Performance</h3>
        <p className="text-sm text-muted-foreground">No models trained yet</p>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <h3 className="text-sm font-medium text-muted-foreground mb-4">Model Performance</h3>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-border">
              <th className="text-left py-2 font-medium">Model</th>
              <th className="text-left py-2 font-medium">Version</th>
              <th className="text-left py-2 font-medium">Brier Score</th>
              <th className="text-left py-2 font-medium">Samples</th>
              <th className="text-left py-2 font-medium">Status</th>
            </tr>
          </thead>
          <tbody>
            {data.map((m) => (
              <tr key={`${m.model_name}-${m.version}`} className="border-b border-border/50">
                <td className="py-2 font-mono">{m.model_name}</td>
                <td className="py-2">v{m.version}</td>
                <td className="py-2">
                  {m.val_brier_score != null ? m.val_brier_score.toFixed(4) : "—"}
                </td>
                <td className="py-2">{m.training_samples ?? "—"}</td>
                <td className="py-2">
                  <span
                    className={cn(
                      "inline-block rounded-full px-2 py-0.5 text-xs font-medium",
                      m.is_active
                        ? "bg-green-500/20 text-green-400"
                        : "bg-muted text-muted-foreground"
                    )}
                  >
                    {m.is_active ? "Active" : "Inactive"}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
