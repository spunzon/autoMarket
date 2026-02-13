import { NextResponse } from "next/server";

export async function GET() {
  const mlApiUrl = process.env.ML_API_URL || "http://ml-api:8000";

  let mlStatus = "unknown";
  let dbStatus = "unknown";

  // Check ML API
  try {
    const res = await fetch(`${mlApiUrl}/api/v1/health`, {
      signal: AbortSignal.timeout(3000),
    });
    mlStatus = res.ok ? "healthy" : "unhealthy";
  } catch {
    mlStatus = "unhealthy";
  }

  // Check DB via Prisma (basic connectivity)
  try {
    const { PrismaClient } = await import("@prisma/client");
    const prisma = new PrismaClient();
    await prisma.$queryRaw`SELECT 1`;
    await prisma.$disconnect();
    dbStatus = "healthy";
  } catch {
    dbStatus = "unhealthy";
  }

  const overall =
    mlStatus === "healthy" && dbStatus === "healthy"
      ? "healthy"
      : "degraded";

  return NextResponse.json({
    status: overall,
    services: {
      ml_api: { status: mlStatus },
      database: { status: dbStatus },
    },
  });
}
