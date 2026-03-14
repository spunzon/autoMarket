"""
Wallet management for Polymarket trading.

Reads POLYMARKET_PRIVATE_KEY from environment. Never logs or writes the key to disk.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)

# Polygon USDC contract address
USDC_ADDRESS = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"
# Polymarket CTF Exchange on Polygon
CTF_EXCHANGE_ADDRESS = "0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E"

POLYGON_RPC = "https://polygon-rpc.com"


class WalletNotConfiguredError(Exception):
    """Raised when POLYMARKET_PRIVATE_KEY is not set."""


def _get_private_key() -> str:
    """Read private key from env. Raises WalletNotConfiguredError if missing."""
    key = os.environ.get("POLYMARKET_PRIVATE_KEY", "").strip()
    if not key:
        raise WalletNotConfiguredError(
            "POLYMARKET_PRIVATE_KEY not set. "
            "Add it to docker-compose.yml or .env (hex format, no 0x prefix)."
        )
    # Strip 0x prefix if present
    if key.startswith("0x") or key.startswith("0X"):
        key = key[2:]
    return key


def get_signer():
    """
    Return a Web3 account signer from the private key.

    Returns:
        eth_account.signers.local.LocalAccount
    """
    from eth_account import Account

    key = _get_private_key()
    return Account.from_key(f"0x{key}")


def get_wallet_address() -> str:
    """Return the wallet address derived from the private key."""
    signer = get_signer()
    return signer.address


def get_usdc_balance() -> float:
    """
    Query on-chain USDC balance on Polygon for the configured wallet.

    Returns:
        Balance in USDC (float, 6 decimals).
    """
    from web3 import Web3

    signer = get_signer()
    w3 = Web3(Web3.HTTPProvider(POLYGON_RPC))

    # Minimal ERC-20 ABI for balanceOf
    erc20_abi = [
        {
            "constant": True,
            "inputs": [{"name": "_owner", "type": "address"}],
            "name": "balanceOf",
            "outputs": [{"name": "balance", "type": "uint256"}],
            "type": "function",
        }
    ]
    usdc = w3.eth.contract(
        address=Web3.to_checksum_address(USDC_ADDRESS), abi=erc20_abi
    )
    raw_balance = usdc.functions.balanceOf(signer.address).call()
    return raw_balance / 1e6


def get_usdc_allowance() -> float:
    """
    Query USDC allowance granted to the CTF Exchange contract.

    Returns:
        Allowance in USDC (float).
    """
    from web3 import Web3

    signer = get_signer()
    w3 = Web3(Web3.HTTPProvider(POLYGON_RPC))

    erc20_abi = [
        {
            "constant": True,
            "inputs": [
                {"name": "_owner", "type": "address"},
                {"name": "_spender", "type": "address"},
            ],
            "name": "allowance",
            "outputs": [{"name": "remaining", "type": "uint256"}],
            "type": "function",
        }
    ]
    usdc = w3.eth.contract(
        address=Web3.to_checksum_address(USDC_ADDRESS), abi=erc20_abi
    )
    raw = usdc.functions.allowance(
        signer.address, Web3.to_checksum_address(CTF_EXCHANGE_ADDRESS)
    ).call()
    return raw / 1e6


def is_configured() -> bool:
    """Check if the wallet private key is configured (non-empty)."""
    key = os.environ.get("POLYMARKET_PRIVATE_KEY", "").strip()
    return bool(key)
