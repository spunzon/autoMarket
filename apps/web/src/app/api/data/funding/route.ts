import { NextResponse, type NextRequest } from "next/server";
import { prisma } from "@/lib/db";
import { parseRange, serializeRows } from "@/lib/data-utils";

export async function GET(request: NextRequest) {
  const range = request.nextUrl.searchParams.get("range") || "30d";
  const since = parseRange(range);

  try {
    const rates = await prisma.$queryRaw<
      { timestamp: Date; funding_rate: number; mark_price: number; index_price: number }[]
    >`
      SELECT timestamp, funding_rate::float8 as funding_rate,
             mark_price::float8 as mark_price, index_price::float8 as index_price
      FROM raw_funding
      WHERE symbol = 'BTCUSDT' AND timestamp >= ${since}
      ORDER BY timestamp ASC
    `;

    return NextResponse.json({ rates: serializeRows(rates) });
  } catch {
    return NextResponse.json({ error: "Failed to fetch funding rates" }, { status: 500 });
  }
}
