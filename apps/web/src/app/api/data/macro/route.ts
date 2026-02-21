import { NextResponse, type NextRequest } from "next/server";
import { prisma } from "@/lib/db";
import { parseRange } from "@/lib/data-utils";

export async function GET(request: NextRequest) {
  const range = request.nextUrl.searchParams.get("range") || "30d";
  const since = parseRange(range);

  try {
    const rows = await prisma.$queryRaw<
      { timestamp: Date; symbol: string; close: number }[]
    >`
      SELECT timestamp, symbol, close::float8 AS close
      FROM raw_klines
      WHERE symbol IN ('ES=F', 'GC=F', 'DX-Y.NYB', 'BTCUSDT')
        AND "interval" = '1h'
        AND timestamp >= ${since}
      ORDER BY timestamp ASC
    `;

    // Group by symbol
    const bySymbol: Record<string, { timestamp: string; close: number }[]> = {
      BTCUSDT: [],
      "ES=F": [],
      "GC=F": [],
      "DX-Y.NYB": [],
    };

    for (const row of rows) {
      if (bySymbol[row.symbol]) {
        bySymbol[row.symbol].push({
          timestamp: row.timestamp.toISOString(),
          close: row.close,
        });
      }
    }

    // Normalize to % return from first value in range
    function normalize(points: { timestamp: string; close: number }[]) {
      if (points.length === 0) return [];
      const firstClose = points[0].close;
      return points.map((p) => ({
        timestamp: p.timestamp,
        pct: firstClose !== 0 ? ((p.close / firstClose - 1) * 100) : 0,
      }));
    }

    const btcNorm = normalize(bySymbol["BTCUSDT"]);
    const sp500Norm = normalize(bySymbol["ES=F"]);
    const goldNorm = normalize(bySymbol["GC=F"]);
    const dxyNorm = normalize(bySymbol["DX-Y.NYB"]);

    // Build unified timeline from all timestamps
    const allTimestamps = new Set<string>();
    for (const arr of [btcNorm, sp500Norm, goldNorm, dxyNorm]) {
      for (const p of arr) allTimestamps.add(p.timestamp);
    }

    const btcMap = new Map(btcNorm.map((p) => [p.timestamp, p.pct]));
    const sp500Map = new Map(sp500Norm.map((p) => [p.timestamp, p.pct]));
    const goldMap = new Map(goldNorm.map((p) => [p.timestamp, p.pct]));
    const dxyMap = new Map(dxyNorm.map((p) => [p.timestamp, p.pct]));

    const series = Array.from(allTimestamps)
      .sort()
      .map((ts) => ({
        timestamp: ts,
        btc: btcMap.get(ts) ?? null,
        sp500: sp500Map.get(ts) ?? null,
        gold: goldMap.get(ts) ?? null,
        dxy: dxyMap.get(ts) ?? null,
      }));

    return NextResponse.json({ series });
  } catch {
    return NextResponse.json({ error: "Failed to fetch macro data" }, { status: 500 });
  }
}
