import { NextResponse, type NextRequest } from "next/server";
import { prisma } from "@/lib/db";
import { parseRange, serializeRows } from "@/lib/data-utils";

export async function GET(request: NextRequest) {
  const range = request.nextUrl.searchParams.get("range") || "7d";
  const since = parseRange(range);

  try {
    const data = await prisma.$queryRaw<
      { timestamp: Date; open_interest: number; value: number }[]
    >`
      SELECT timestamp, open_interest::float8 as open_interest,
             sum_open_interest_value::float8 as value
      FROM raw_open_interest
      WHERE symbol = 'BTCUSDT' AND timestamp >= ${since}
      ORDER BY timestamp ASC
    `;

    return NextResponse.json({ data: serializeRows(data) });
  } catch {
    return NextResponse.json({ error: "Failed to fetch open interest" }, { status: 500 });
  }
}
