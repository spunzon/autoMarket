import useSWR from "swr";

export interface Candle {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

interface KlineStats {
  total_candles: number;
  first_capture: string | null;
  last_capture: string | null;
}

export interface KlineResponse {
  candles: Candle[];
  stats: KlineStats | null;
}

const fetcher = (url: string) => fetch(url).then((r) => r.json());

export function useDataKlines(interval: string, range: string) {
  return useSWR<KlineResponse>(
    `/api/data/klines?interval=${interval}&range=${range}`,
    fetcher,
    { refreshInterval: 60_000 }
  );
}
