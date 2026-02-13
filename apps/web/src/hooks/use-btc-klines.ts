import useSWR from "swr";

export interface KlinePoint {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

const BINANCE_KLINES_URL =
  "https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1h&limit=24";

async function fetchKlines(url: string): Promise<KlinePoint[]> {
  const res = await fetch(url);
  const raw: unknown[][] = await res.json();
  return raw.map((k) => ({
    time: new Date(k[0] as number).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    }),
    open: parseFloat(k[1] as string),
    high: parseFloat(k[2] as string),
    low: parseFloat(k[3] as string),
    close: parseFloat(k[4] as string),
    volume: parseFloat(k[5] as string),
  }));
}

export function useBtcKlines() {
  return useSWR<KlinePoint[]>(BINANCE_KLINES_URL, fetchKlines, {
    refreshInterval: 30_000,
    dedupingInterval: 10_000,
  });
}
