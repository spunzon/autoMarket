export function parseRange(range: string): Date {
  if (range === "all") return new Date(0);
  const now = new Date();
  const match = range.match(/^(\d+)(h|d)$/);
  if (!match) return new Date(now.getTime() - 7 * 86400_000);
  const value = parseInt(match[1], 10);
  const unit = match[2];
  if (unit === "h") return new Date(now.getTime() - value * 3600_000);
  return new Date(now.getTime() - value * 86400_000);
}

export function serializeRows(rows: Record<string, unknown>[]): Record<string, unknown>[] {
  return rows.map((row) => {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(row)) {
      if (v instanceof Date) out[k] = v.toISOString();
      else if (typeof v === "bigint") out[k] = Number(v);
      else if (v !== null && typeof v === "object" && "toNumber" in v)
        out[k] = (v as { toNumber(): number }).toNumber();
      else out[k] = v;
    }
    return out;
  });
}
