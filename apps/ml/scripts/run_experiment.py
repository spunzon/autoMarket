"""Phase 2: Automated experiment runner.

Usage:
    docker compose exec ml-api python scripts/run_experiment.py --hypothesis AUTO-001

TODO:
1. Load hypothesis from queue.json
2. Generate feature code from formula
3. Add to smart_money_5m.py
4. Run train_and_save_clean_logreg.py
5. Compare AUC vs baseline
6. Update queue.json with result
7. Commit result
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

QUEUE_PATH = Path("/app/docs/hypotheses/queue.json")


def load_hypothesis(hypothesis_id: str) -> dict | None:
    """Load a hypothesis from queue.json by ID."""
    if not QUEUE_PATH.exists():
        print(f"ERROR: {QUEUE_PATH} not found. Run scan_hypotheses.py first.")
        return None

    data = json.loads(QUEUE_PATH.read_text())
    for h in data.get("hypotheses", []):
        if h["id"] == hypothesis_id:
            return h

    print(f"ERROR: Hypothesis {hypothesis_id} not found in queue.")
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Run an automated experiment (Phase 2)")
    parser.add_argument("--hypothesis", required=True, help="Hypothesis ID (e.g., AUTO-001)")
    parser.add_argument("--dry-run", action="store_true", help="Print plan without executing")
    args = parser.parse_args()

    hypothesis = load_hypothesis(args.hypothesis)
    if hypothesis is None:
        sys.exit(1)

    print(f"Hypothesis: {hypothesis['id']}")
    print(f"  Signal: {hypothesis['signal_name']}")
    print(f"  Table: {hypothesis['source_table']}")
    print(f"  Formula: {hypothesis['formula']}")
    print(f"  Correlation: {hypothesis['correlation']}")
    print(f"  Status: {hypothesis['status']}")

    if hypothesis["status"] != "approved":
        print(f"\nWARNING: Hypothesis status is '{hypothesis['status']}', not 'approved'.")

    # TODO Phase 2: implement the following steps
    print("\n--- Phase 2 implementation pending ---")
    print("Steps that will be automated:")
    print("  1. Generate feature extraction code from formula")
    print("  2. Add feature to smart_money_5m.py pipeline")
    print("  3. Run train_and_save_clean_logreg.py with new feature")
    print("  4. Compare AUC vs current baseline")
    print("  5. Update queue.json with experiment result")
    print("  6. Generate commit with result")


if __name__ == "__main__":
    main()
