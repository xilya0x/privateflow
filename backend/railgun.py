"""
Railgun ZK privacy rail helpers for PrivateFlow.

Self-custody only: plan steps point at Railgun public app / known contracts.
ZK proofs are generated in the user's Railgun-compatible wallet environment —
this module does not run a prover or hold pool custody.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

# Chains where Railgun is commonly available (mainnet).
RAILGUN_CHAINS: Set[str] = {
    "ethereum",
    "arbitrum",
    "polygon",
    "bsc",
}

# Public app entry (user completes shield/unshield there).
RAILGUN_APP = "https://app.railgun.org"
RAILGUN_DOCS = "https://docs.railgun.org"

# Indicative extra cost / time for planner display (not live quotes).
RAILGUN_FEE_USD = {
    "ethereum": 4.5,
    "arbitrum": 0.35,
    "polygon": 0.25,
    "bsc": 0.30,
}
RAILGUN_TIME_HOURS = (0.15, 2.0)  # min, max typical for shield+unshield


def supports_railgun(chain: str) -> bool:
    return chain.lower() in RAILGUN_CHAINS


def both_support(src: str, dst: str) -> bool:
    return supports_railgun(src) and supports_railgun(dst)


def fee_usd(chain: str) -> float:
    return float(RAILGUN_FEE_USD.get(chain.lower(), 1.0))


def action_shield(chain: str) -> Dict[str, str]:
    c = chain.lower()
    return {
        "url": f"{RAILGUN_APP}/",
        "label": "Open Railgun · Shield",
        "note": (
            f"Shield native assets into Railgun private balance on {c}. "
            "Proofs are created in your Railgun wallet; PrivateFlow does not custody funds."
        ),
    }


def action_unshield(chain: str) -> Dict[str, str]:
    c = chain.lower()
    return {
        "url": f"{RAILGUN_APP}/",
        "label": "Open Railgun · Unshield",
        "note": (
            f"Unshield to a fresh public address on {c}. "
            "Use a new address for better unlinkability; amount/timing still matter."
        ),
    }


def should_use_railgun(mode: str, src: str, dst: str, force: Optional[bool] = None) -> bool:
    """
    Auto policy:
    - force True/False respects caller
    - else: balanced/max on Railgun-capable EVM pairs (including same-chain)
    - economy: only if force True (keep cheapest path by default)
    """
    if force is False:
        return False
    if force is True:
        return both_support(src, dst)
    if mode == "economy":
        return False
    return both_support(src, dst)


def privacy_score_bonus(used: bool) -> int:
    return 28 if used else 0
