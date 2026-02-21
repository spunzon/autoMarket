"use client";

import { useState } from "react";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Legend,
} from "recharts";
import { usePolymarketContracts, usePolymarketContract } from "@/hooks/use-data-sentiment";
import { cn } from "@/lib/utils";
import { formatDistanceToNow } from "date-fns";

const ranges = ["7d", "30d", "all"];

export function PolymarketExplorer() {
  const [selected, setSelected] = useState<string | null>(null);
  const [range, setRange] = useState("7d");
  const { data: contractsData, isLoading } = usePolymarketContracts();
  const { data: timeline, isLoading: timelineLoading } = usePolymarketContract(selected, range);

  if (isLoading) {
    return (
      <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
        <div className="h-4 w-32 bg-muted rounded mb-4" />
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {[1, 2].map((i) => (
            <div key={i} className="h-20 bg-muted rounded" />
          ))}
        </div>
      </div>
    );
  }

  const contracts = contractsData?.contracts ?? [];

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <h3 className="text-sm font-medium text-muted-foreground mb-4">Polymarket Contracts</h3>

      {contracts.length === 0 ? (
        <p className="text-sm text-muted-foreground">No contract data available</p>
      ) : (
        <>
          {/* Contract cards */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {contracts.map((c) => (
              <button
                key={c.contract_id}
                onClick={() => setSelected(c.contract_id)}
                className={cn(
                  "rounded-lg border p-4 text-left transition-colors",
                  selected === c.contract_id
                    ? "border-chart-2 bg-accent"
                    : "border-border hover:border-chart-2/50"
                )}
              >
                <p className="text-sm font-mono truncate">{c.contract_id}</p>
                <div className="mt-2 flex items-center gap-3 text-xs">
                  <span className="text-primary font-mono">
                    YES {(c.latest_yes_price * 100).toFixed(1)}%
                  </span>
                  <span className="text-destructive font-mono">
                    NO {(c.latest_no_price * 100).toFixed(1)}%
                  </span>
                </div>
                <p className="text-xs text-muted-foreground mt-1">
                  {c.data_points.toLocaleString()} pts &middot;{" "}
                  {formatDistanceToNow(new Date(c.latest_timestamp), { addSuffix: true })}
                </p>
              </button>
            ))}
          </div>

          {/* Timeline chart */}
          {selected && (
            <div className="mt-6">
              <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
                <h4 className="text-sm font-medium text-muted-foreground">
                  Price History — <span className="font-mono">{selected}</span>
                </h4>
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

              {timelineLoading ? (
                <div className="h-64 bg-muted/30 rounded animate-pulse" />
              ) : timeline && timeline.data.length > 0 ? (
                <>
                  <ResponsiveContainer width="100%" height={250}>
                    <LineChart
                      data={timeline.data}
                      margin={{ top: 4, right: 4, left: 0, bottom: 0 }}
                    >
                      <CartesianGrid
                        strokeDasharray="3 3"
                        stroke="var(--border)"
                        vertical={false}
                      />
                      <XAxis
                        dataKey="timestamp"
                        tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
                        axisLine={false}
                        tickLine={false}
                        interval="preserveStartEnd"
                        tickFormatter={(v: string) =>
                          new Date(v).toLocaleDateString([], { month: "short", day: "numeric" })
                        }
                      />
                      <YAxis
                        domain={[0, 1]}
                        tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
                        axisLine={false}
                        tickLine={false}
                        tickFormatter={(v: number) => `${(v * 100).toFixed(0)}%`}
                        width={45}
                      />
                      <Tooltip
                        content={({ active, payload }) => {
                          if (!active || !payload?.length) return null;
                          const d = payload[0].payload as (typeof timeline.data)[0];
                          return (
                            <div className="rounded-md border border-border bg-card px-3 py-2 text-xs shadow-lg">
                              <p className="text-muted-foreground">
                                {new Date(d.timestamp).toLocaleString()}
                              </p>
                              <p className="text-primary font-mono">
                                YES: {(d.yes_price * 100).toFixed(1)}%
                              </p>
                              <p className="text-destructive font-mono">
                                NO: {(d.no_price * 100).toFixed(1)}%
                              </p>
                              <p className="font-mono text-muted-foreground">
                                Spread: {(d.spread * 100).toFixed(2)}%
                              </p>
                            </div>
                          );
                        }}
                      />
                      <Legend />
                      <Line
                        type="monotone"
                        dataKey="yes_price"
                        name="YES"
                        stroke="var(--chart-1)"
                        strokeWidth={2}
                        dot={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="no_price"
                        name="NO"
                        stroke="var(--destructive)"
                        strokeWidth={2}
                        dot={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>

                  {/* Contract stats */}
                  <div className="mt-4 flex flex-wrap gap-6 text-xs text-muted-foreground">
                    <div>
                      <span>Current YES: </span>
                      <span className="font-mono text-primary">
                        {(timeline.data[timeline.data.length - 1].yes_price * 100).toFixed(1)}%
                      </span>
                    </div>
                    <div>
                      <span>Spread: </span>
                      <span className="font-mono">
                        {(timeline.data[timeline.data.length - 1].spread * 100).toFixed(2)}%
                      </span>
                    </div>
                    <div>
                      <span>Data points: </span>
                      <span className="font-mono">{timeline.data.length}</span>
                    </div>
                  </div>
                </>
              ) : (
                <p className="text-sm text-muted-foreground">No timeline data for this range</p>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
