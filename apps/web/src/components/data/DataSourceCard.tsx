"use client";

import Link from "next/link";
import { cn } from "@/lib/utils";
import type { LucideIcon } from "lucide-react";

interface Props {
  title: string;
  description: string;
  href: string;
  status: string;
  icon: LucideIcon;
  stats?: string;
}

export function DataSourceCard({ title, description, href, status, icon: Icon, stats }: Props) {
  return (
    <Link
      href={href}
      className="group rounded-lg border border-border bg-card p-5 transition-colors hover:border-chart-2/50"
    >
      <div className="flex items-start justify-between">
        <div className="flex items-center gap-3">
          <div className="rounded-md bg-muted p-2">
            <Icon className="h-5 w-5 text-muted-foreground group-hover:text-chart-2 transition-colors" />
          </div>
          <div>
            <h3 className="text-sm font-medium">{title}</h3>
            <p className="text-xs text-muted-foreground mt-0.5">{description}</p>
          </div>
        </div>
        <div
          className={cn(
            "h-2.5 w-2.5 rounded-full mt-1",
            status === "healthy" && "bg-primary",
            status === "stale" && "bg-yellow-500",
            status === "degraded" && "bg-yellow-500",
            (status === "unhealthy" || status === "missing") && "bg-destructive",
            status === "unknown" && "bg-muted-foreground/30"
          )}
        />
      </div>
      {stats && (
        <p className="mt-3 text-xs text-muted-foreground font-mono">{stats}</p>
      )}
    </Link>
  );
}
