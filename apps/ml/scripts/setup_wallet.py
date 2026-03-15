#!/usr/bin/env python3
"""
setup_wallet.py — Verify Polymarket wallet configuration.

Checks:
  1. Private key is configured
  2. Wallet address derivation works
  3. USDC balance on Polygon
  4. USDC allowance for CTF Exchange
  5. API credentials derivation

Handles missing key gracefully with clear instructions.
"""

from __future__ import annotations

import sys


def main() -> int:
    print("=" * 60)
    print("  Polymarket Wallet Setup Verification")
    print("=" * 60)
    print()

    # 1. Check if private key is configured
    from src.trading.wallet import is_configured

    if not is_configured():
        print("[!] POLYMARKET_PRIVATE_KEY is NOT set.")
        print()
        print("To configure your wallet:")
        print("  1. Generate or export your Polygon wallet private key")
        print("  2. Add to docker-compose.yml under ml-api environment:")
        print("     - POLYMARKET_PRIVATE_KEY=<your-hex-key-without-0x>")
        print("  3. Restart the ml-api service: docker compose up -d ml-api")
        print(
            "  4. Run this script again: docker compose exec ml-api python scripts/setup_wallet.py"
        )
        print()
        print("IMPORTANT: Never commit real keys to git.")
        print("           Use .env file or environment variables.")
        print()
        print("Status: WALLET NOT CONFIGURED")
        return 1

    # 2. Derive wallet address
    print("[1/4] Deriving wallet address...")
    try:
        from src.trading.wallet import get_wallet_address

        address = get_wallet_address()
        print(f"  Address: {address}")
    except Exception as e:
        print(f"  ERROR: Could not derive address: {e}")
        return 1

    # 3. Check USDC balance
    print("[2/4] Checking USDC balance on Polygon...")
    try:
        from src.trading.wallet import get_usdc_balance

        balance = get_usdc_balance()
        print(f"  USDC Balance: ${balance:.2f}")
        if balance < 10:
            print("  WARNING: Balance is very low. Deposit USDC on Polygon before trading.")
    except Exception as e:
        print(f"  WARNING: Could not query balance (network issue?): {e}")
        print("  This is normal in dev/test environments without network access.")

    # 4. Check CTF Exchange allowance
    print("[3/4] Checking USDC allowance for CTF Exchange...")
    try:
        from src.trading.wallet import get_usdc_allowance

        allowance = get_usdc_allowance()
        print(f"  CTF Exchange Allowance: ${allowance:.2f}")
        if allowance < 500:
            print("  WARNING: Allowance < $500. You need to approve the CTF Exchange contract.")
            print("  Use the Polymarket UI or send an approve() transaction to USDC contract:")
            print("    Spender: 0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E")
            print("    Amount: max uint256 (unlimited) or desired limit")
    except Exception as e:
        print(f"  WARNING: Could not query allowance (network issue?): {e}")
        print("  This is normal in dev/test environments without network access.")

    # 5. Verify API credential derivation
    print("[4/4] Verifying CLOB API credential derivation...")
    try:
        from src.trading.clob_client import create_api_key

        creds = create_api_key()
        masked_key = creds["api_key"][:8] + "..." if len(creds["api_key"]) > 8 else "***"
        print(f"  API Key: {masked_key}")
        print("  API credentials derived successfully.")
    except Exception as e:
        print(f"  WARNING: Could not derive API credentials: {e}")
        print("  This may be a network issue or py-clob-client compatibility issue.")
        print("  Live trading will still work if you set API creds manually in env vars.")

    print()
    print("=" * 60)
    print("  Setup verification complete!")
    print(f"  Wallet: {address}")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
