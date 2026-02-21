import { NextResponse, type NextRequest } from "next/server";
import { prisma } from "@/lib/db";
import { parseRange, serializeRows } from "@/lib/data-utils";

export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ contractId: string }> }
) {
  const { contractId } = await params;
  const range = request.nextUrl.searchParams.get("range") || "7d";
  const since = parseRange(range);

  try {
    const data = await prisma.$queryRaw<
      {
        timestamp: Date;
        yes_price: number;
        no_price: number;
        volume: number;
        spread: number;
      }[]
    >`
      SELECT timestamp, yes_price::float8 as yes_price, no_price::float8 as no_price,
             volume::float8 as volume, spread::float8 as spread
      FROM raw_polymarket
      WHERE contract_id = ${contractId} AND timestamp >= ${since}
      ORDER BY timestamp ASC
    `;

    return NextResponse.json({ data: serializeRows(data) });
  } catch {
    return NextResponse.json({ error: "Failed to fetch contract data" }, { status: 500 });
  }
}
