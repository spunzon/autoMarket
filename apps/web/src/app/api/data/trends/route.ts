import { NextResponse, type NextRequest } from "next/server";
import { prisma } from "@/lib/db";
import { parseRange, serializeRows } from "@/lib/data-utils";

export async function GET(request: NextRequest) {
  const range = request.nextUrl.searchParams.get("range") || "90d";
  const since = parseRange(range);

  try {
    const data = await prisma.$queryRaw<{ timestamp: Date; interest: number }[]>`
      SELECT timestamp, interest
      FROM raw_google_trends
      WHERE keyword = 'Bitcoin' AND timestamp >= ${since}
      ORDER BY timestamp ASC
    `;

    return NextResponse.json({ data: serializeRows(data) });
  } catch {
    return NextResponse.json({ error: "Failed to fetch trends" }, { status: 500 });
  }
}
