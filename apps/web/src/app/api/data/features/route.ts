import { NextResponse, type NextRequest } from "next/server";
import { prisma } from "@/lib/db";
import { parseRange } from "@/lib/data-utils";

export async function GET(request: NextRequest) {
  const range = request.nextUrl.searchParams.get("range") || "30d";
  const since = parseRange(range);

  try {
    const features = await prisma.$queryRaw<
      { timestamp: Date; feature_data: Record<string, number>; target: number | null }[]
    >`
      SELECT timestamp, feature_data, target
      FROM features
      WHERE timestamp >= ${since}
      ORDER BY timestamp ASC
    `;

    return NextResponse.json({
      features: features.map((f) => ({
        timestamp: f.timestamp.toISOString(),
        feature_data: f.feature_data,
        target: f.target,
      })),
    });
  } catch {
    return NextResponse.json({ error: "Failed to fetch features" }, { status: 500 });
  }
}
