import useSWR from "swr";

interface DataSource {
  source: string;
  status: string;
  last_success_at: string | null;
  total_records: number;
  gap_count: number;
  gap_hours: number[];
}

interface GapInfo {
  gap_start: string;
  gap_end: string;
  gap_hours: number;
}

interface QualityInfo {
  total: number;
  null_open: number;
  null_close: number;
  outlier_count: number;
}

export interface DataHealthResponse {
  overall_status: string;
  sources: DataSource[];
  feature_count: number;
  latest_feature_at: string | null;
  gaps: GapInfo[];
  quality: QualityInfo | null;
  error?: string;
}

const fetcher = (url: string) => fetch(url).then((r) => r.json());

export function useDataHealth() {
  return useSWR<DataHealthResponse>("/api/data/health", fetcher, {
    refreshInterval: 60_000,
  });
}
