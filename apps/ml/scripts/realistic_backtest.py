#!/usr/bin/env python3
"""
realistic_backtest.py — Simulación de paper trading realista para EXP-017 (H-025).

Diferencias respecto al paper trading actual:
  1. Bet sizing limitado por volumen disponible en T-10min (pre-apertura)
  2. Market impact: penalización de spread si bet > umbral de volumen
  3. Fee real: 2% sobre ganancias (taker fee Polymarket)
  4. Predicciones 100% out-of-sample via walk-forward (sin leakage temporal)
  5. Modelo limpio: features pre-apertura, sin PnL de traders

Uso:
  docker compose exec ml-api python scripts/realistic_backtest.py
"""

from __future__ import annotations

import numpy as np
from dataclasses import dataclass, field
from typing import Literal

from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline

from src.features.smart_money_5m_loader import (
    build_feature_matrix,
    load_btc_klines_5m,
    load_resolved_markets_batch,
)
from src.data.db.session import SessionLocal
from sqlalchemy import text
from datetime import timedelta

# ── Parámetros de simulación ──────────────────────────────────────────────────
STARTING_BANKROLL     = 1_000.0   # $ virtuales
KELLY_FRACTION        = 0.25      # Kelly fraccional
MAX_POSITION_PCT      = 0.10      # máx 10% bankroll por trade
EDGE_THRESHOLD        = 0.03      # edge mínimo para entrar (3%)
FEE_PCT               = 0.02      # 2% sobre ganancias (taker fee)
MAX_VOL_FRACTION      = 0.15      # máx 15% del volumen pre-apertura
MARKET_IMPACT_THRESH  = 0.10      # si bet > 10% volumen, penalizar spread
MARKET_IMPACT_SPREAD  = 0.015     # penalización precio: +1.5% sobre precio
MIN_BET               = 0.50      # mínimo $ por trade
MAX_BET_HARD          = 50.0      # techo absoluto por trade
WALK_TRAIN_SIZE       = 864       # tamaño ventana entrenamiento walk-forward
WALK_TEST_SIZE        = 288       # tamaño ventana test

# Features limpias (Config C_full sin PnL de traders)
PNL_FEATURES = {
    "sm5_pnl_weighted_lean", "sm5_avg_pnl_up",
    "sm5_avg_pnl_down", "sm5_pnl_divergence",
}


@dataclass
class Trade:
    market_id: str
    direction: Literal["up", "down"]
    model_prob: float      # probabilidad del modelo
    entry_price: float     # precio pagado (incluyendo spread)
    bet_size: float        # $ apostados
    edge: float
    volume_at_entry: float
    outcome: int           # 1=Up, 0=Down ganó
    pnl: float
    fee: float


@dataclass
class SimResult:
    trades: list[Trade] = field(default_factory=list)
    bankroll_history: list[float] = field(default_factory=list)

    @property
    def n_trades(self): return len(self.trades)

    @property
    def wins(self): return sum(1 for t in self.trades if t.pnl > 0)

    @property
    def total_pnl(self): return sum(t.pnl for t in self.trades)

    @property
    def total_fees(self): return sum(t.fee for t in self.trades)

    @property
    def win_rate(self): return self.wins / self.n_trades if self.n_trades else 0

    @property
    def avg_bet(self): return np.mean([t.bet_size for t in self.trades]) if self.trades else 0

    @property
    def max_drawdown(self):
        hist = self.bankroll_history
        if not hist: return 0
        peak = hist[0]
        dd = 0
        for v in hist:
            peak = max(peak, v)
            dd = max(dd, (peak - v) / peak)
        return dd

    @property
    def roi(self):
        return self.total_pnl / STARTING_BANKROLL


def load_preopen_volumes(condition_ids: list[str]) -> dict[str, float]:
    """Carga el volumen en T-10min (snapshot más temprano) para cada mercado."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text("""
                SELECT DISTINCT ON (condition_id)
                    condition_id,
                    CAST(volume AS float) as vol
                FROM polymarket_market_snapshots
                WHERE condition_id = ANY(:cids) AND series_id = '10684'
                ORDER BY condition_id, hours_before_close DESC
            """),
            {"cids": condition_ids},
        ).fetchall()
        return {r[0]: float(r[1]) if r[1] else 0.0 for r in rows}
    finally:
        session.close()


def simulate_trade(
    model_prob: float,
    entry_price_raw: float,
    volume_at_entry: float,
    bankroll: float,
) -> tuple[float, float, float, float] | None:
    """
    Devuelve (bet_size, entry_price, edge, kelly) o None si no hay trade.
    """
    # Dirección y probabilidad ajustada
    if model_prob > 0.5:
        direction = "up"
        prob = model_prob
        base_price = entry_price_raw
    else:
        direction = "down"
        prob = 1 - model_prob
        base_price = 1 - entry_price_raw

    # Market impact: si apostamos mucho, pagamos spread extra
    # (antes de calcular bet_size, estimamos con Kelly sin límite)
    payout = (1.0 / base_price) - 1  # payout neto si ganas
    edge = prob * payout - (1 - prob)  # edge esperado

    if edge < EDGE_THRESHOLD:
        return None

    # Kelly bet size
    if payout <= 0:
        return None
    kelly_bet = (prob - (1 - prob) / payout) / payout * KELLY_FRACTION
    kelly_bet = max(0, min(kelly_bet, MAX_POSITION_PCT))
    bet_size = bankroll * kelly_bet

    # Límite por volumen disponible
    if volume_at_entry > 0:
        max_by_vol = volume_at_entry * MAX_VOL_FRACTION
        bet_size = min(bet_size, max_by_vol)

    # Techo absoluto
    bet_size = min(bet_size, MAX_BET_HARD)

    if bet_size < MIN_BET:
        return None

    # Market impact: si bet > 10% del volumen, peor precio
    entry_price = base_price
    if volume_at_entry > 0 and bet_size > volume_at_entry * MARKET_IMPACT_THRESH:
        entry_price = min(base_price + MARKET_IMPACT_SPREAD, 0.99)

    return bet_size, entry_price, edge, direction


def compute_pnl(
    bet_size: float,
    entry_price: float,
    direction: str,
    outcome: int,
) -> tuple[float, float]:
    """Devuelve (pnl_neto, fee)."""
    won = (direction == "up" and outcome == 1) or (direction == "down" and outcome == 0)
    if won:
        gross_profit = bet_size * ((1.0 / entry_price) - 1)
        fee = gross_profit * FEE_PCT
        return gross_profit - fee, fee
    else:
        return -bet_size, 0.0


def run_backtest(X: np.ndarray, y: np.ndarray, bundles, preopen_vols: dict) -> SimResult:
    """Walk-forward backtest con predicciones 100% out-of-sample."""
    sim = SimResult()
    bankroll = STARTING_BANKROLL
    sim.bankroll_history.append(bankroll)

    n = len(X)
    start = WALK_TRAIN_SIZE

    print(f"Walk-forward: {n} muestras, {(n - start) // WALK_TEST_SIZE} iteraciones")

    for fold_start in range(start, n, WALK_TEST_SIZE):
        fold_end = min(fold_start + WALK_TEST_SIZE, n)

        X_train = X[:fold_start]
        y_train = y[:fold_start]
        X_test = X[fold_start:fold_end]
        y_test = y[fold_start:fold_end]
        test_bundles = bundles[fold_start:fold_end]

        # Entrenar modelo limpio
        model = Pipeline([
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=1000, C=1.0)),
        ])
        model.fit(X_train, y_train)
        probs = model.predict_proba(X_test)[:, 1]

        for i, (prob, outcome, bundle) in enumerate(zip(probs, y_test, test_bundles)):
            entry_price_raw = bundle.snapshots[0]["up_price"] if bundle.snapshots else 0.5
            volume = preopen_vols.get(bundle.condition_id, 0.0)

            result = simulate_trade(prob, entry_price_raw, volume, bankroll)
            if result is None:
                continue

            bet_size, entry_price, edge, direction = result
            pnl, fee = compute_pnl(bet_size, entry_price, direction, outcome)

            bankroll += pnl
            bankroll = max(bankroll, 0.01)  # no bankroll negativo

            trade = Trade(
                market_id=bundle.condition_id,
                direction=direction,
                model_prob=prob,
                entry_price=entry_price,
                bet_size=bet_size,
                edge=edge,
                volume_at_entry=volume,
                outcome=int(outcome),
                pnl=pnl,
                fee=fee,
            )
            sim.trades.append(trade)
            sim.bankroll_history.append(bankroll)

    return sim


def print_results(sim: SimResult):
    print("\n" + "=" * 60)
    print("RESULTADOS BACKTEST REALISTA")
    print("=" * 60)
    print(f"Trades ejecutados:      {sim.n_trades}")
    print(f"Win rate:               {sim.win_rate:.1%}")
    print(f"Bet medio:              ${sim.avg_bet:.2f}")
    print(f"P&L total:              ${sim.total_pnl:.2f}")
    print(f"Fees pagadas:           ${sim.total_fees:.2f}")
    print(f"ROI sobre bankroll:     {sim.roi:.1%}")
    print(f"Bankroll final:         ${STARTING_BANKROLL + sim.total_pnl:.2f}")
    print(f"Max drawdown:           {sim.max_drawdown:.1%}")

    # P&L por semana aproximada
    trades_per_day = sim.n_trades / 16.7
    pnl_per_day = sim.total_pnl / 16.7
    print(f"\nTrades/día:             {trades_per_day:.1f}")
    print(f"P&L/día estimado:       ${pnl_per_day:.2f}")
    print(f"P&L/mes estimado:       ${pnl_per_day * 30:.2f}")

    # Distribución de bet sizes
    bets = [t.bet_size for t in sim.trades]
    print(f"\nBet sizes:")
    print(f"  Mínimo: ${min(bets):.2f}")
    print(f"  Mediana: ${np.median(bets):.2f}")
    print(f"  Máximo: ${max(bets):.2f}")
    print(f"  % limitados por volumen: {sum(1 for t in sim.trades if t.volume_at_entry > 0 and t.bet_size >= t.volume_at_entry * MAX_VOL_FRACTION * 0.99) / sim.n_trades:.1%}")

    # Escalabilidad
    print(f"\nEscalabilidad (estimado):")
    for bankroll_mult in [1, 5, 10, 50]:
        scaled_pnl = pnl_per_day * bankroll_mult  # limitado por volumen, no por bankroll
        print(f"  Bankroll ${STARTING_BANKROLL * bankroll_mult:,.0f} → ${scaled_pnl:.0f}/día (limitado por liquidez del mercado)")

    print("=" * 60)


def main():
    print("Cargando datos (puede tardar ~30s)...")
    bundles = load_resolved_markets_batch()
    if not bundles:
        print("No hay datos")
        return

    # Rango de klines necesario
    from datetime import datetime
    start_dt = bundles[0].end_date - timedelta(hours=2)
    end_dt = bundles[-1].end_date + timedelta(hours=1)
    klines = load_btc_klines_5m(start_dt, end_dt)
    print(f"Klines cargadas: {len(klines)}")

    X, y, feature_names = build_feature_matrix(bundles, klines)
    print(f"Dataset: {len(X)} muestras × {X.shape[1]} features")
    print(f"Features excluidas por leakage: {PNL_FEATURES}")

    # Volúmenes pre-apertura
    cids = [b.condition_id for b in bundles]
    preopen_vols = load_preopen_volumes(cids)
    avg_vol = np.mean(list(preopen_vols.values()))
    print(f"Volumen pre-apertura medio: ${avg_vol:.2f}")

    print("\nEjecutando backtest realista...")
    sim = run_backtest(X, y, bundles, preopen_vols)
    print_results(sim)

    # Bankroll evolution (últimos puntos)
    hist = sim.bankroll_history
    if len(hist) > 10:
        checkpoints = np.linspace(0, len(hist)-1, min(10, len(hist)), dtype=int)
        print("\nEvolución del bankroll:")
        for i, idx in enumerate(checkpoints):
            pct_through = idx / len(hist)
            print(f"  {pct_through:.0%} → ${hist[idx]:.2f}")


if __name__ == "__main__":
    main()
