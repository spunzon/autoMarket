import useSWR from "swr";

export interface FeatureRow {
  timestamp: string;
  feature_data: Record<string, number>;
  target: number | null;
}

interface FeaturesResponse {
  features: FeatureRow[];
}

interface NamesResponse {
  names: string[];
}

const fetcher = (url: string) => fetch(url).then((r) => r.json());

export function useFeatureData(range: string) {
  return useSWR<FeaturesResponse>(`/api/data/features?range=${range}`, fetcher, {
    refreshInterval: 60_000,
  });
}

export function useFeatureNames() {
  return useSWR<NamesResponse>("/api/data/features/names", fetcher);
}
