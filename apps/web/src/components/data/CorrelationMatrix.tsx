"use client";

import { useMemo } from "react";
import type { FeatureRow } from "@/hooks/use-data-features";

interface Props {
  features: FeatureRow[];
  names: string[];
}

const MAX_FEATURES = 15;

function pearson(x: number[], y: number[]): number {
  const n = x.length;
  if (n < 3) return 0;
  const mx = x.reduce((a, b) => a + b, 0) / n;
  const my = y.reduce((a, b) => a + b, 0) / n;
  let sxy = 0,
    sx2 = 0,
    sy2 = 0;
  for (let i = 0; i < n; i++) {
    const dx = x[i] - mx;
    const dy = y[i] - my;
    sxy += dx * dy;
    sx2 += dx * dx;
    sy2 += dy * dy;
  }
  const d = Math.sqrt(sx2 * sy2);
  return d === 0 ? 0 : sxy / d;
}

function correlationColor(r: number): string {
  const abs = Math.min(Math.abs(r), 1);
  if (r > 0) return `rgba(34, 197, 94, ${abs * 0.7})`;
  if (r < 0) return `rgba(239, 68, 68, ${abs * 0.7})`;
  return "transparent";
}

function shortName(name: string): string {
  return name
    .replace(/^(return_|vol_|volume_|funding_|pm_|regime_|oi_|liq_|trend_|ma_)/, "")
    .slice(0, 12);
}

export function CorrelationMatrix({ features, names }: Props) {
  const { selectedNames, matrix } = useMemo(() => {
    const sel = names.slice(0, MAX_FEATURES);
    const n = sel.length;
    if (n === 0 || features.length < 3) return { selectedNames: sel, matrix: [] as number[][] };

    // Extract column vectors
    const cols: number[][] = sel.map((name) =>
      features.map((f) => f.feature_data[name] ?? 0)
    );

    // Compute pairwise correlations
    const mat: number[][] = Array.from({ length: n }, () => Array(n).fill(0) as number[]);
    for (let i = 0; i < n; i++) {
      mat[i][i] = 1;
      for (let j = i + 1; j < n; j++) {
        const r = pearson(cols[i], cols[j]);
        mat[i][j] = r;
        mat[j][i] = r;
      }
    }
    return { selectedNames: sel, matrix: mat };
  }, [features, names]);

  if (selectedNames.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">No feature data for correlation analysis</p>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <h3 className="text-sm font-medium text-muted-foreground mb-4">
        Correlation Matrix (Top {selectedNames.length} features)
      </h3>

      <div className="overflow-x-auto">
        <table className="border-collapse">
          <thead>
            <tr>
              <th className="w-20" />
              {selectedNames.map((name) => (
                <th key={name} className="p-0">
                  <div
                    className="text-[8px] text-muted-foreground whitespace-nowrap origin-bottom-left -rotate-45 w-4 h-14 flex items-end"
                    title={name}
                  >
                    {shortName(name)}
                  </div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {selectedNames.map((rowName, i) => (
              <tr key={rowName}>
                <td
                  className="text-[9px] text-muted-foreground pr-2 whitespace-nowrap text-right"
                  title={rowName}
                >
                  {shortName(rowName)}
                </td>
                {selectedNames.map((colName, j) => {
                  const r = matrix[i]?.[j] ?? 0;
                  return (
                    <td
                      key={colName}
                      className="w-7 h-7 text-center text-[7px] font-mono border border-border/30"
                      style={{ backgroundColor: correlationColor(r) }}
                      title={`${rowName} × ${colName}: ${r.toFixed(3)}`}
                    >
                      {i !== j ? (r > 0 ? "+" : r < 0 ? "-" : "") : ""}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mt-3 flex items-center gap-4 text-[10px] text-muted-foreground">
        <div className="flex items-center gap-1">
          <div className="w-3 h-3 rounded" style={{ backgroundColor: "rgba(239, 68, 68, 0.7)" }} />
          <span>Negative</span>
        </div>
        <div className="flex items-center gap-1">
          <div className="w-3 h-3 rounded border border-border" />
          <span>~Zero</span>
        </div>
        <div className="flex items-center gap-1">
          <div className="w-3 h-3 rounded" style={{ backgroundColor: "rgba(34, 197, 94, 0.7)" }} />
          <span>Positive</span>
        </div>
      </div>
    </div>
  );
}
