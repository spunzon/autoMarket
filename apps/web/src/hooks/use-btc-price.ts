import useSWR from "swr";

interface BtcTicker {
  lastPrice: string;
  priceChangePercent: string;
  highPrice: string;
  lowPrice: string;
  volume: string;
  quoteVolume: string;
}

const BINANCE_TICKER_URL =
  "https://api.binance.com/api/v3/ticker/24hr?symbol=BTCUSDT";

const fetcher = (url: string) => fetch(url).then((res) => res.json());

export function useBtcPrice() {
  return useSWR<BtcTicker>(BINANCE_TICKER_URL, fetcher, {
    refreshInterval: 30_000,
    dedupingInterval: 5_000,
  });
}
