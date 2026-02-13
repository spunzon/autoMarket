export interface Prediction {
  probability: number;
  uncertainty: number;
  regime: string;
  model: string;
  timestamp: string;
}

export interface MarketData {
  polymarket_price: number;
  spread: number;
  liquidity: number;
}

export interface Decision {
  should_bet: boolean;
  side: "YES" | "NO";
  edge: number;
  kelly_fraction: number;
  bet_amount: number;
}

export interface HealthStatus {
  status: "healthy" | "degraded" | "unhealthy";
  services: {
    ml_api: { status: string };
    database: { status: string };
    redis?: { status: string };
  };
}
