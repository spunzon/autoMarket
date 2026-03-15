"""Verify feature parity between training and inference paths.

Loads a real resolved market from the DB, computes features via both:
  1. Training path: smart_money_5m_loader.build_feature_matrix()
  2. Inference path: inference.compute_features_for_market()

Compares the two feature vectors — they must match within floating-point
tolerance. Prints PASS or lists mismatching features.
Exits with code 1 if any mismatch.
"""

from __future__ import annotations

import sys
from datetime import timedelta

import numpy as np
from sqlalchemy import text

from src.data.db.session import SessionLocal
from src.decision.inference import CLEAN_FEATURES, compute_features_for_market
from src.features.smart_money_5m_loader import (
    SERIES_ID_5M,
    build_feature_matrix,
    load_btc_klines_5m,
    load_perp_klines_5m,
    load_resolved_markets_batch,
)


def main() -> int:
    print("=== Feature Parity Verification ===\n")

    # 1) Load resolved markets (training path)
    print("Loading resolved markets...")
    bundles = load_resolved_markets_batch()
    if not bundles:
        print("ERROR: No resolved markets found in DB.")
        return 1

    # Use the last 5 markets for parity check
    test_bundles = bundles[-5:]
    print(f"Using {len(test_bundles)} markets for parity check.\n")

    # Load klines for training path
    earliest = min(b.snapshots[0]["snapshot_time"] for b in test_bundles if b.snapshots)
    latest = max(b.snapshots[-1]["snapshot_time"] for b in test_bundles if b.snapshots)
    klines = load_btc_klines_5m(earliest - timedelta(hours=2), latest)
    perp_klines = load_perp_klines_5m(earliest - timedelta(hours=2), latest)

    # Build training features for these bundles
    X_train, y_train, train_feature_names = build_feature_matrix(
        test_bundles, klines, perp_klines
    )

    if X_train.shape[0] == 0:
        print("ERROR: build_feature_matrix returned 0 rows.")
        return 1

    # 2) Compute inference features for the same markets
    session = SessionLocal()
    mismatches = 0
    compared = 0

    try:
        for i, bundle in enumerate(test_bundles):
            if not bundle.snapshots:
                continue

            # Training features for this market
            if i >= X_train.shape[0]:
                break
            train_row = X_train[i]

            # Inference features
            inf_feats = compute_features_for_market(
                bundle.condition_id, bundle.end_date, session
            )
            if inf_feats is None:
                print(f"  SKIP {bundle.condition_id[:12]}... — inference returned None")
                continue

            # Build inference row in same feature order
            inf_row = np.array([inf_feats.get(f, 0.0) for f in train_feature_names])

            # Compare
            compared += 1
            diffs = []
            for j, fname in enumerate(train_feature_names):
                t_val = train_row[j]
                i_val = inf_row[j]
                if not np.isclose(t_val, i_val, atol=1e-6, rtol=1e-4):
                    diffs.append((fname, t_val, i_val))

            if diffs:
                mismatches += 1
                print(f"  MISMATCH {bundle.condition_id[:12]}...")
                for fname, t_val, i_val in diffs:
                    print(f"    {fname}: train={t_val:.6f}  inference={i_val:.6f}")
            else:
                print(f"  OK {bundle.condition_id[:12]}...")
    finally:
        session.close()

    # 3) Summary
    print(f"\n--- Results ---")
    print(f"Markets compared: {compared}")
    print(f"Mismatches: {mismatches}")

    if compared == 0:
        print("\nERROR: No markets could be compared.")
        return 1

    if mismatches > 0:
        print("\nFAIL: Feature parity check failed.")
        return 1

    print("\nPASS: All feature vectors match between training and inference.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
