import { NextResponse } from "next/server";
import { prisma } from "@/lib/db";

export async function GET() {
  try {
    const rows = await prisma.$queryRaw<{ keys: string[] }[]>`
      SELECT ARRAY(SELECT jsonb_object_keys(feature_data)) as keys
      FROM features
      ORDER BY timestamp DESC
      LIMIT 1
    `;

    const names = rows[0]?.keys ?? [];
    return NextResponse.json({ names: names.sort() });
  } catch {
    return NextResponse.json({ error: "Failed to fetch feature names" }, { status: 500 });
  }
}
