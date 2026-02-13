import useSWR from "swr";
import type { HealthStatus } from "@/types";

const fetcher = (url: string) => fetch(url).then((res) => res.json());

export function useHealth() {
  return useSWR<HealthStatus>("/api/health", fetcher, {
    refreshInterval: 30_000,
    dedupingInterval: 10_000,
  });
}
