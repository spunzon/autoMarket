"use client";

import useSWR from "swr";

const ML_API = process.env.NEXT_PUBLIC_ML_API_URL || "http://localhost:8000";

const fetcher = (url: string) => fetch(url).then((r) => r.json());

export interface ModelInfo {
  model_name: string;
  version: number;
  trained_at: string | null;
  training_samples: number | null;
  val_brier_score: number | null;
  is_active: boolean;
}

export interface PredictionInfo {
  model_name: string;
  probability: number;
  edge: number | null;
  polymarket_price: number | null;
  direction: string;
}

export function useModels() {
  return useSWR<ModelInfo[]>(`${ML_API}/api/v1/models`, fetcher, {
    refreshInterval: 30_000,
  });
}

export function usePrediction() {
  return useSWR<PredictionInfo>(`${ML_API}/api/v1/predict`, fetcher, {
    refreshInterval: 10_000,
  });
}
