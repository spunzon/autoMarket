import useSWR from "swr";

export interface MacroRow {
  timestamp: string;
  btc: number | null;
  sp500: number | null;
  gold: number | null;
  dxy: number | null;
}

interface MacroResponse {
  series: MacroRow[];
}

const fetcher = (url: string) => fetch(url).then((r) => r.json());

export function useMacroData(range = "30d") {
  return useSWR<MacroResponse>(`/api/data/macro?range=${range}`, fetcher, {
    refreshInterval: 60_000,
  });
}
