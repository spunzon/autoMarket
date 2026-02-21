import useSWR from "swr";

export interface FundingRate {
  timestamp: string;
  funding_rate: number;
  mark_price: number;
  index_price: number;
}

interface FundingResponse {
  rates: FundingRate[];
}

export interface OIPoint {
  timestamp: string;
  open_interest: number;
  value: number;
}

interface OIResponse {
  data: OIPoint[];
}

const fetcher = (url: string) => fetch(url).then((r) => r.json());

export function useFundingRates(range: string) {
  return useSWR<FundingResponse>(`/api/data/funding?range=${range}`, fetcher, {
    refreshInterval: 60_000,
  });
}

export function useOpenInterest(range: string) {
  return useSWR<OIResponse>(`/api/data/oi?range=${range}`, fetcher, {
    refreshInterval: 60_000,
  });
}

export interface LiquidationRow {
  timestamp: string;
  buy_notional: number;
  sell_notional: number;
  count: number;
}

interface LiquidationsResponse {
  liquidations: LiquidationRow[];
}

export function useLiquidations(range = "30d") {
  return useSWR<LiquidationsResponse>(`/api/data/liquidations?range=${range}`, fetcher, {
    refreshInterval: 60_000,
  });
}
