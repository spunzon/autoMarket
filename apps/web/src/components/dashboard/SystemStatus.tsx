"use client";

import { Database, Server, HardDrive } from "lucide-react";
import { useHealth } from "@/hooks/use-health";
import { cn } from "@/lib/utils";

interface ServiceRowProps {
  name: string;
  status: string;
  icon: React.ReactNode;
}

function ServiceRow({ name, status, icon }: ServiceRowProps) {
  const isHealthy = status === "healthy";
  const isUnhealthy = status === "unhealthy";

  return (
    <div className="flex items-center justify-between py-2">
      <div className="flex items-center gap-2 text-sm">
        <span className="text-muted-foreground">{icon}</span>
        <span>{name}</span>
      </div>
      <div className="flex items-center gap-2">
        <div
          className={cn(
            "h-2 w-2 rounded-full",
            isHealthy && "bg-primary",
            isUnhealthy && "bg-destructive",
            !isHealthy && !isUnhealthy && "bg-yellow-500"
          )}
        />
        <span
          className={cn(
            "text-xs capitalize",
            isHealthy && "text-primary",
            isUnhealthy && "text-destructive",
            !isHealthy && !isUnhealthy && "text-yellow-500"
          )}
        >
          {status}
        </span>
      </div>
    </div>
  );
}

export function SystemStatus() {
  const { data, isLoading, error } = useHealth();

  if (isLoading) {
    return (
      <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
        <div className="h-4 w-32 bg-muted rounded mb-4" />
        <div className="space-y-3">
          <div className="h-4 bg-muted rounded" />
          <div className="h-4 bg-muted rounded" />
          <div className="h-4 bg-muted rounded" />
        </div>
      </div>
    );
  }

  const services = data?.services;
  const overall = data?.status ?? (error ? "unhealthy" : "unknown");

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <div className="flex items-center justify-between mb-3">
        <span className="text-sm text-muted-foreground">System Status</span>
        <div className="flex items-center gap-1.5">
          <div
            className={cn(
              "h-2 w-2 rounded-full",
              overall === "healthy" && "bg-primary",
              overall === "degraded" && "bg-yellow-500",
              overall === "unhealthy" && "bg-destructive"
            )}
          />
          <span className="text-xs capitalize text-muted-foreground">
            {overall}
          </span>
        </div>
      </div>

      <div className="divide-y divide-border">
        <ServiceRow
          name="ML API"
          status={services?.ml_api?.status ?? "unknown"}
          icon={<Server className="h-3.5 w-3.5" />}
        />
        <ServiceRow
          name="Database"
          status={services?.database?.status ?? "unknown"}
          icon={<Database className="h-3.5 w-3.5" />}
        />
        <ServiceRow
          name="Redis"
          status={services?.redis?.status ?? "unknown"}
          icon={<HardDrive className="h-3.5 w-3.5" />}
        />
      </div>
    </div>
  );
}
