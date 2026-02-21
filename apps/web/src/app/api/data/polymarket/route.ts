import { NextResponse } from "next/server";
import { prisma } from "@/lib/db";
import { serializeRows } from "@/lib/data-utils";

export async function GET() {
  try {
    const contracts = await prisma.$queryRaw<
      {
        contract_id: string;
        latest_yes_price: number;
        latest_no_price: number;
        volume: number;
        spread: number;
        latest_timestamp: Date;
        data_points: bigint;
      }[]
    >`
      WITH latest AS (
        SELECT DISTINCT ON (contract_id)
          contract_id, yes_price::float8 as latest_yes_price,
          no_price::float8 as latest_no_price,
          volume::float8 as volume, spread::float8 as spread,
          timestamp as latest_timestamp
        FROM raw_polymarket ORDER BY contract_id, timestamp DESC
      ),
      counts AS (
        SELECT contract_id, COUNT(*)::bigint as data_points
        FROM raw_polymarket GROUP BY contract_id
      )
      SELECT l.*, c.data_points
      FROM latest l JOIN counts c ON l.contract_id = c.contract_id
      ORDER BY l.latest_timestamp DESC
    `;

    return NextResponse.json({ contracts: serializeRows(contracts) });
  } catch {
    return NextResponse.json({ error: "Failed to fetch contracts" }, { status: 500 });
  }
}
