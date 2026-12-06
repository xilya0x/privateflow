"""
Live fee quotes for PrivateFlow.
- deBridge DLN: native EVM / SOL when API answers
- THORChain: native L1 when the chain is not halted

Never broadcasts. Quote-only addresses are placeholders and must never
be shown to the user as deposit targets.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Set, Tuple

import httpx

UA = "PrivateFlow/5.6 (route-planner; quote-only)"
TIMEOUT = 12.0

# Quote-only placeholders — never deposit user funds here
_EVM_DUMMY = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"

DEBRIDGE_CHAIN_ID = {
    "ethereum": 1,
    "optimism": 10,
    "bsc": 56,
    "polygon": 137,
    "arbitrum": 42161,
    "avalanche": 43114,
    "base": 8453,
    "solana": 7565164,
    "tron": 100000026,
}

DEBRIDGE_NATIVE = {
    "ethereum": ("0x0000000000000000000000000000000000000000", 18),
    "optimism": ("0x0000000000000000000000000000000000000000", 18),
    "bsc": ("0x0000000000000000000000000000000000000000", 18),
    "polygon": ("0x0000000000000000000000000000000000000000", 18),
    "arbitrum": ("0x0000000000000000000000000000000000000000", 18),
    "avalanche": ("0x0000000000000000000000000000000000000000", 18),
    "base": ("0x0000000000000000000000000000000000000000", 18),
    "solana": ("11111111111111111111111111111111", 9),
    "tron": ("T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb", 6),
}

THOR_ASSET = {
    "bitcoin": "BTC.BTC",
    "ethereum": "ETH.ETH",
    "bsc": "BSC.BNB",
    "solana": "SOL.SOL",
    "tron": "TRON.TRX",
    "dogecoin": "DOGE.DOGE",
    "litecoin": "LTC.LTC",
    "avalanche": "AVAX.AVAX",
    "cosmos": "GAIA.ATOM",
    "xrp": "XRP.XRP",
    "base": "BASE.ETH",
    "bitcoincash": "BCH.BCH",
    "zcash": "ZEC.ZEC",
}

THOR_HOSTS = [
    "https://gateway.liquify.com/chain/thorchain_api",
]

_cache: Dict[str, Tuple[float, Any]] = {}
_CACHE_TTL = 25.0


def _cache_get(key: str) -> Any:
    row = _cache.get(key)
    if not row:
        return None
    ts, val = row
    if time.time() - ts > _CACHE_TTL:
        return None
    return val


def _cache_set(key: str, val: Any) -> None:
    _cache[key] = (time.time(), val)


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, headers={"User-Agent": UA}, follow_redirects=True)


def fetch_thor_halted() -> Set[str]:
    """Return set of PrivateFlow chain ids whose THOR inbound is halted."""
    cached = _cache_get("thor_halted")
    if cached is not None:
        return set(cached)

    halted: Set[str] = set()
    reverse = {v.split(".")[0]: k for k, v in THOR_ASSET.items()}
    # Map THOR chain codes → our ids
    code_map = {
        "BTC": "bitcoin",
        "ETH": "ethereum",
        "BSC": "bsc",
        "SOL": "solana",
        "TRON": "tron",
        "DOGE": "dogecoin",
        "LTC": "litecoin",
        "AVAX": "avalanche",
        "GAIA": "cosmos",
        "XRP": "xrp",
        "BASE": "base",
        "BCH": "bitcoincash",
        "ZEC": "zcash",
    }
    try:
        with _client() as c:
            for host in THOR_HOSTS:
                r = c.get(f"{host}/thorchain/inbound_addresses")
                if r.status_code != 200:
                    continue
                data = r.json()
                if not isinstance(data, list):
                    continue
                for row in data:
                    chain = str(row.get("chain") or "").upper()
                    our = code_map.get(chain)
                    if our and row.get("halted") is True:
                        halted.add(our)
                break
    except Exception:
        pass

    _cache_set("thor_halted", list(halted))
    return halted


def quote_debridge(
    from_chain: str,
    to_chain: str,
    amount_native: float,
) -> Optional[Dict[str, Any]]:
    """Return live deBridge estimate or None."""
    from_chain = from_chain.lower()
    to_chain = to_chain.lower()
    if from_chain not in DEBRIDGE_CHAIN_ID or to_chain not in DEBRIDGE_CHAIN_ID:
        return None
    if from_chain == to_chain or amount_native <= 0:
        return None

    token_in, dec_in = DEBRIDGE_NATIVE[from_chain]
    token_out, _ = DEBRIDGE_NATIVE[to_chain]
    # SOL recipient handling is flaky on public API; skip live SOL for now
    if from_chain == "solana" or to_chain == "solana":
        return None
    if from_chain == "tron" or to_chain == "tron":
        return None

    atomic = int(amount_native * (10**dec_in))
    if atomic <= 0:
        return None

    key = f"dln:{from_chain}:{to_chain}:{atomic}"
    cached = _cache_get(key)
    if cached is not None:
        return cached

    params = {
        "srcChainId": str(DEBRIDGE_CHAIN_ID[from_chain]),
        "srcChainTokenIn": token_in,
        "srcChainTokenInAmount": str(atomic),
        "dstChainId": str(DEBRIDGE_CHAIN_ID[to_chain]),
        "dstChainTokenOut": token_out,
        "dstChainTokenOutRecipient": _EVM_DUMMY,
        "srcChainOrderAuthorityAddress": _EVM_DUMMY,
        "dstChainOrderAuthorityAddress": _EVM_DUMMY,
        "prependOperatingExpenses": "false",
    }
    try:
        with _client() as c:
            r = c.get("https://dln.debridge.finance/v1.0/dln/order/create-tx", params=params)
            if r.status_code != 200:
                return None
            data = r.json()
            est = data.get("estimation") or {}
            src = est.get("srcChainTokenIn") or {}
            dst = est.get("dstChainTokenOut") or {}
            in_usd = float(src.get("approximateUsdValue") or 0)
            out_usd = float(dst.get("approximateUsdValue") or 0)
            if in_usd <= 0 or out_usd <= 0 or out_usd > in_usd * 1.02:
                return None
            fee_usd = max(0.0, in_usd - out_usd)
            out = {
                "rail": "debridge",
                "platform": "deBridge DLN",
                "fee_usd": round(fee_usd, 4),
                "in_usd": round(in_usd, 4),
                "out_usd": round(out_usd, 4),
                "minutes": 3,
                "live": True,
                "note": "Live deBridge quote — native coin only",
            }
            _cache_set(key, out)
            return out
    except Exception:
        return None


def quote_thor(
    from_chain: str,
    to_chain: str,
    amount_native: float,
    price_usd: Dict[str, float],
) -> Optional[Dict[str, Any]]:
    """Return live THORChain quote or None. amount is human units of source asset."""
    from_chain = from_chain.lower()
    to_chain = to_chain.lower()
    if from_chain not in THOR_ASSET or to_chain not in THOR_ASSET:
        return None
    if from_chain == to_chain or amount_native <= 0:
        return None

    halted = fetch_thor_halted()
    if from_chain in halted or to_chain in halted:
        return {
            "rail": "thorchain",
            "platform": "THORChain",
            "error": "halted",
            "live": False,
            "note": f"THORChain temporarily halted on {from_chain}/{to_chain}",
        }

    # THOR amounts are 1e8
    amount_1e8 = int(amount_native * 1e8)
    if amount_1e8 <= 0:
        return None

    key = f"thor:{from_chain}:{to_chain}:{amount_1e8}"
    cached = _cache_get(key)
    if cached is not None:
        return cached

    from_asset = THOR_ASSET[from_chain]
    to_asset = THOR_ASSET[to_chain]
    try:
        with _client() as c:
            data = None
            for host in THOR_HOSTS:
                r = c.get(
                    f"{host}/thorchain/quote/swap",
                    params={
                        "from_asset": from_asset,
                        "to_asset": to_asset,
                        "amount": str(amount_1e8),
                    },
                )
                if r.status_code != 200:
                    # Try to surface min-amount / halt errors
                    try:
                        err = r.json()
                        msg = str(err.get("message") or err.get("error") or "")
                        if "halt" in msg.lower():
                            out = {
                                "rail": "thorchain",
                                "platform": "THORChain",
                                "error": "halted",
                                "live": False,
                                "note": "THORChain trading halted",
                            }
                            _cache_set(key, out)
                            return out
                        if "too small" in msg.lower() or "minimum" in msg.lower() or "dust" in msg.lower():
                            out = {
                                "rail": "thorchain",
                                "platform": "THORChain",
                                "error": "too_small",
                                "live": True,
                                "recommended_min_1e8": None,
                                "note": msg[:200],
                            }
                            _cache_set(key, out)
                            return out
                    except Exception:
                        pass
                    continue
                data = r.json()
                break
            if not data or "expected_amount_out" not in data:
                return None

            out_1e8 = int(data["expected_amount_out"])
            out_native = out_1e8 / 1e8
            # Map chain → asset symbol for price table
            asset_map = {
                "bitcoin": "BTC",
                "ethereum": "ETH",
                "base": "ETH",
                "bsc": "BNB",
                "solana": "SOL",
                "tron": "TRX",
                "dogecoin": "DOGE",
                "litecoin": "LTC",
                "avalanche": "AVAX",
                "cosmos": "ATOM",
                "xrp": "XRP",
                "bitcoincash": "BCH",
                "zcash": "ZEC",
            }
            pin = price_usd.get(asset_map.get(from_chain, ""), 0) or 0
            pout = price_usd.get(asset_map.get(to_chain, ""), 0) or 0
            in_usd = amount_native * pin if pin else 0
            out_usd = out_native * pout if pout else 0
            fee_usd = max(0.0, in_usd - out_usd) if in_usd and out_usd else 0.0
            minutes = max(1, int((data.get("total_swap_seconds") or 60) / 60))
            min_in = data.get("recommended_min_amount_in")
            out = {
                "rail": "thorchain",
                "platform": "THORChain",
                "fee_usd": round(fee_usd, 4),
                "in_usd": round(in_usd, 4),
                "out_usd": round(out_usd, 4),
                "out_native": out_native,
                "minutes": minutes,
                "live": True,
                "recommended_min_1e8": int(min_in) if min_in is not None else None,
                "note": "Live THORChain quote — native coin, no wrapped asset",
            }
            _cache_set(key, out)
            return out
    except Exception:
        return None


def best_live_quote(
    from_chain: str,
    to_chain: str,
    amount_native: float,
    price_usd: Dict[str, float],
) -> Optional[Dict[str, Any]]:
    """Pick the cheaper usable live quote between deBridge and THOR."""
    candidates: List[Dict[str, Any]] = []
    d = quote_debridge(from_chain, to_chain, amount_native)
    if d and d.get("live") and "error" not in d:
        candidates.append(d)
    t = quote_thor(from_chain, to_chain, amount_native, price_usd)
    if t and t.get("live") and "error" not in t:
        candidates.append(t)
    if not candidates:
        # Surface structured error if only error responses
        if t and t.get("error"):
            return t
        return None
    return min(candidates, key=lambda x: x.get("fee_usd", 1e18))


def preflight_min_amount(
    source: str,
    dest: str,
    amount: float,
    split_n: int,
    price_usd: Dict[str, float],
    asset: str,
) -> Dict[str, Any]:
    """
    Fast client-facing precheck before full plan build.
    Returns blockers list and suggested min total amount.
    """
    blockers: List[str] = []
    notes: List[str] = []
    if amount <= 0:
        return {"ok": False, "blockers": ["Amount must be greater than zero"], "notes": []}

    rate = price_usd.get(asset.upper(), 0) or 0
    total_usd = amount * rate if rate else 0
    # Uneven split can leave one path ~65% of average
    min_share = amount / max(1, split_n) * 0.55
    min_share_usd = min_share * rate if rate else 0

    needs_bridge = source.lower() != dest.lower()
    thor_pair = source.lower() in THOR_ASSET and dest.lower() in THOR_ASSET
    dln_pair = source.lower() in DEBRIDGE_CHAIN_ID and dest.lower() in DEBRIDGE_CHAIN_ID

    if needs_bridge and thor_pair and not dln_pair:
        # THOR-only style route — enforce practical floor
        THOR_FLOOR_USD = 25.0
        if min_share_usd and min_share_usd < THOR_FLOOR_USD:
            need_total = (THOR_FLOOR_USD / 0.55) * split_n / rate if rate else 0
            blockers.append(
                f"Smallest path share is about ${min_share_usd:.2f}. "
                f"THORChain needs roughly ${THOR_FLOOR_USD:.0f} per path. "
                f"{'Raise amount to ~' + format(need_total, '.6g') + ' ' + asset if need_total else 'Increase the amount'} "
                f"or switch to Economy (1 path)."
            )
        # Probe live recommended min if possible
        q = quote_thor(source, dest, min_share, price_usd)
        if q and q.get("error") == "too_small":
            blockers.append("THORChain rejects this size (below minimum swap).")
        if q and q.get("error") == "halted":
            blockers.append(q.get("note") or "THORChain is halted for this pair.")
        if q and q.get("recommended_min_1e8"):
            min_native = int(q["recommended_min_1e8"]) / 1e8
            if min_share < min_native:
                blockers.append(
                    f"THORChain recommended minimum for this pair is about {min_native} {asset} per path."
                )

    if needs_bridge and dln_pair and not thor_pair:
        # deBridge flat fees make very small transfers wasteful
        if min_share_usd and min_share_usd < 5:
            blockers.append(
                "Each path is under ~$5; fixed deBridge fees would dominate. "
                "Increase the amount or use Economy mode."
            )

    if total_usd and total_usd < 3:
        blockers.append("Total amount is too small relative to network fees.")

    # Soft notes
    halted = fetch_thor_halted()
    if source.lower() in halted or dest.lower() in halted:
        notes.append(
            "One leg is halted on THORChain; a fallback rail (deBridge/Across) will be used when possible."
        )

    return {
        "ok": len(blockers) == 0,
        "blockers": blockers,
        "notes": notes,
        "min_share_usd": round(min_share_usd, 2) if min_share_usd else None,
        "total_usd": round(total_usd, 2) if total_usd else None,
        "split_n": split_n,
    }
