import { NextResponse, type NextRequest } from "next/server";
import { prisma } from "@/lib/db";
import { parseRange, serializeRows } from "@/lib/data-utils";

export async function GET(request: NextRequest) {
  const range = request.nextUrl.searchParams.get("range") || "30d";
  const since = parseRange(range);

  try {
    const liquidations = await prisma.$queryRaw<
      {
        timestamp: Date;
        buy_notional: number;
        sell_notional: number;
        count: number;
      }[]
    >`
      SELECT
        date_trunc('hour', timestamp) AS timestamp,
        SUM(CASE WHEN side = 'BUY'  THEN notional ELSE 0 END)::float8 AS buy_notional,
        SUM(CASE WHEN side = 'SELL' THEN notional ELSE 0 END)::float8 AS sell_notional,
        COUNT(*)::int AS count
      FROM raw_liquidations
      WHERE symbol = 'BTCUSDT' AND timestamp >= ${since}
      GROUP BY 1
      ORDER BY 1 ASC
    `;

    return NextResponse.json({ liquidations: serializeRows(liquidations) });
  } catch {
    return NextResponse.json({ error: "Failed to fetch liquidations" }, { status: 500 });
  }
}
