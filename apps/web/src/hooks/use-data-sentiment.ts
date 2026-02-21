import useSWR from "swr";

export interface TrendsPoint {
  timestamp: string;
  interest: number;
}

interface TrendsResponse {
  data: TrendsPoint[];
}

export interface Contract {
  contract_id: string;
  latest_yes_price: number;
  latest_no_price: number;
  volume: number;
  spread: number;
  latest_timestamp: string;
  data_points: number;
}

interface ContractsResponse {
  contracts: Contract[];
}

export interface PolymarketPoint {
  timestamp: string;
  yes_price: number;
  no_price: number;
  volume: number;
  spread: number;
}

interface ContractDataResponse {
  data: PolymarketPoint[];
}

const fetcher = (url: string) => fetch(url).then((r) => r.json());

export function useGoogleTrends(range: string) {
  return useSWR<TrendsResponse>(`/api/data/trends?range=${range}`, fetcher, {
    refreshInterval: 60_000,
  });
}

export function usePolymarketContracts() {
  return useSWR<ContractsResponse>("/api/data/polymarket", fetcher, {
    refreshInterval: 60_000,
  });
}

export function usePolymarketContract(contractId: string | null, range: string) {
  return useSWR<ContractDataResponse>(
    contractId ? `/api/data/polymarket/${contractId}?range=${range}` : null,
    fetcher,
    { refreshInterval: 60_000 }
  );
}
