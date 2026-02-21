import { NextResponse } from "next/server";
import { prisma } from "@/lib/db";
import { serializeRows } from "@/lib/data-utils";

export async function GET() {
  const mlApiUrl = process.env.ML_API_URL || "http://ml-api:8000";

  try {
    const res = await fetch(`${mlApiUrl}/api/v1/data-health`, {
      signal: AbortSignal.timeout(5000),
    });
    if (!res.ok) throw new Error(`ml-api returned ${res.status}`);
    const health = await res.json();

    const gaps = await prisma.$queryRaw<
      { gap_start: Date; gap_end: Date; gap_hours: number }[]
    >`
      WITH ordered AS (
        SELECT timestamp, LEAD(timestamp) OVER (ORDER BY timestamp) as next_ts
        FROM raw_klines
        WHERE symbol = 'BTCUSDT' AND "interval" = '1h'
      )
      SELECT timestamp as gap_start, next_ts as gap_end,
             EXTRACT(EPOCH FROM (next_ts - timestamp))::float8 / 3600 as gap_hours
      FROM ordered
      WHERE next_ts - timestamp > INTERVAL '2 hours'
      ORDER BY timestamp DESC LIMIT 20
    `;

    const quality = await prisma.$queryRaw<
      { total: bigint; null_open: bigint; null_close: bigint; outlier_count: bigint }[]
    >`
      SELECT COUNT(*) as total,
             COUNT(*) FILTER (WHERE open IS NULL) as null_open,
             COUNT(*) FILTER (WHERE close IS NULL) as null_close,
             COUNT(*) FILTER (WHERE ABS((close - open) / NULLIF(open, 0)) > 0.10) as outlier_count
      FROM raw_klines WHERE symbol = 'BTCUSDT' AND "interval" = '1h'
    `;

    const q = quality[0];
    return NextResponse.json({
      ...health,
      gaps: serializeRows(gaps),
      quality: q
        ? {
            total: Number(q.total),
            null_open: Number(q.null_open),
            null_close: Number(q.null_close),
            outlier_count: Number(q.outlier_count),
          }
        : null,
    });
  } catch {
    try {
      const sources = await prisma.$queryRaw<
        {
          source: string;
          status: string;
          last_success_at: Date | null;
          total_records: bigint | null;
          gap_count: number | null;
        }[]
      >`SELECT source, status, last_success_at, total_records, gap_count
        FROM data_health ORDER BY source`;

      return NextResponse.json({
        overall_status: "unknown",
        sources: serializeRows(sources),
        error: "ml-api unavailable, showing cached health data",
      });
    } catch {
      return NextResponse.json({ error: "Failed to fetch health data" }, { status: 500 });
    }
  }
}
