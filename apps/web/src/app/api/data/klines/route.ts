import { NextResponse, type NextRequest } from "next/server";
import { prisma } from "@/lib/db";
import { parseRange, serializeRows } from "@/lib/data-utils";

const ALLOWED_SYMBOLS = ["BTCUSDT", "ETHUSDT"] as const;
type AllowedSymbol = (typeof ALLOWED_SYMBOLS)[number];

export async function GET(request: NextRequest) {
  const searchParams = request.nextUrl.searchParams;
  const interval = searchParams.get("interval") || "1h";
  const range = searchParams.get("range") || "7d";
  const symbolParam = searchParams.get("symbol") || "BTCUSDT";

  if (!["5m", "1h"].includes(interval)) {
    return NextResponse.json({ error: "Invalid interval. Use 5m or 1h." }, { status: 400 });
  }

  if (!(ALLOWED_SYMBOLS as readonly string[]).includes(symbolParam)) {
    return NextResponse.json({ error: "Invalid symbol. Use BTCUSDT or ETHUSDT." }, { status: 400 });
  }

  const symbol = symbolParam as AllowedSymbol;
  const since = parseRange(range);

  try {
    const candles = await prisma.$queryRaw<
      { timestamp: Date; open: number; high: number; low: number; close: number; volume: number }[]
    >`
      SELECT timestamp, open::float8 as open, high::float8 as high,
             low::float8 as low, close::float8 as close, volume::float8 as volume
      FROM raw_klines
      WHERE symbol = ${symbol} AND "interval" = ${interval} AND timestamp >= ${since}
      ORDER BY timestamp ASC
    `;

    const stats = await prisma.$queryRaw<
      { total_candles: bigint; first_capture: Date | null; last_capture: Date | null }[]
    >`
      SELECT COUNT(*)::bigint as total_candles,
             MIN(timestamp) as first_capture, MAX(timestamp) as last_capture
      FROM raw_klines WHERE symbol = ${symbol} AND "interval" = ${interval}
    `;

    const s = stats[0];
    return NextResponse.json({
      candles: serializeRows(candles),
      stats: s
        ? {
            total_candles: Number(s.total_candles),
            first_capture: s.first_capture?.toISOString() ?? null,
            last_capture: s.last_capture?.toISOString() ?? null,
          }
        : null,
    });
  } catch {
    return NextResponse.json({ error: "Failed to fetch klines" }, { status: 500 });
  }
}
