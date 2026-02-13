import { NextResponse } from "next/server";
import { prisma } from "@/lib/db";

export async function GET() {
  const mlApiUrl = process.env.ML_API_URL || "http://ml-api:8000";
  const redisUrl = process.env.REDIS_URL || "redis://redis:6379";

  let mlStatus = "unknown";
  let dbStatus = "unknown";
  let redisStatus = "unknown";

  // Check ML API
  try {
    const res = await fetch(`${mlApiUrl}/api/v1/health`, {
      signal: AbortSignal.timeout(3000),
    });
    mlStatus = res.ok ? "healthy" : "unhealthy";
  } catch {
    mlStatus = "unhealthy";
  }

  // Check Database via Prisma singleton
  try {
    await prisma.$queryRaw`SELECT 1`;
    dbStatus = "healthy";
  } catch {
    dbStatus = "unhealthy";
  }

  // Check Redis
  try {
    const { createClient } = await import("redis");
    const client = createClient({ url: redisUrl });
    await client.connect();
    await client.ping();
    await client.disconnect();
    redisStatus = "healthy";
  } catch {
    redisStatus = "unhealthy";
  }

  const allHealthy =
    mlStatus === "healthy" &&
    dbStatus === "healthy" &&
    redisStatus === "healthy";

  const allUnhealthy =
    mlStatus === "unhealthy" &&
    dbStatus === "unhealthy" &&
    redisStatus === "unhealthy";

  const overall = allHealthy
    ? "healthy"
    : allUnhealthy
      ? "unhealthy"
      : "degraded";

  return NextResponse.json({
    status: overall,
    services: {
      ml_api: { status: mlStatus },
      database: { status: dbStatus },
      redis: { status: redisStatus },
    },
  });
}
