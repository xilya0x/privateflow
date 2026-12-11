"""
PrivateFlow v5.8
----------------
Legitimate multi-hop route planner for DeFi privacy hygiene.

Changes in 5.6:
- Economy mode restored
- Live fee quotes from deBridge + THORChain (fallback to model)
- Preflight min-amount blockers before plan build
- Max mode multiplies splits / middles / hops
- Native-coin rails only; more L1/L2 intermediates
- Logical guards: dust, halt-aware THOR, fee cascade
- Broadcast still disabled by default
"""

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Literal, Dict, Any
from pathlib import Path
from enum import Enum
import secrets
import time
import json
import html

from adapters import build_adapters
from live_quotes import best_live_quote, preflight_min_amount, fetch_thor_halted
from bridge_auto import execute_debridge_bridge, is_evm
from railgun import (
    should_use_railgun, action_shield, action_unshield,
    fee_usd as railgun_fee_usd, privacy_score_bonus, supports_railgun,
    RAILGUN_APP, both_support as railgun_both,
)

ROOT = Path(__file__).parent
CONFIG_PATH = ROOT / "config" / "settings.json"
EXAMPLE_PATH = ROOT / "config" / "settings.example.json"
VERSION = "5.12.0"


def load_settings() -> Dict[str, Any]:
    if CONFIG_PATH.exists():
        return json.loads(CONFIG_PATH.read_text())
    if EXAMPLE_PATH.exists():
        data = json.loads(EXAMPLE_PATH.read_text())
        CONFIG_PATH.write_text(json.dumps(data, indent=2))
        return data
    data = {
        "rpc": {
            "ethereum": "https://ethereum-rpc.publicnode.com",
            "arbitrum": "https://arbitrum-one-rpc.publicnode.com",
            "optimism": "https://optimism-rpc.publicnode.com",
            "base": "https://base-rpc.publicnode.com",
            "solana": "https://solana-rpc.publicnode.com",
        },
        "rpc_fallbacks": {
            "ethereum": ["https://eth.llamarpc.com"],
            "arbitrum": ["https://arb1.arbitrum.io/rpc"],
            "optimism": ["https://mainnet.optimism.io"],
            "base": ["https://mainnet.base.org"],
            "solana": ["https://api.mainnet-beta.solana.com"],
        },
        "broadcast_enabled": False,
    }
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(data, indent=2))
    return data


SETTINGS = load_settings()
get_adapter, EVM, SOL = build_adapters(SETTINGS)

app = FastAPI(title="PrivateFlow", version=VERSION)
app.add_middleware(
    CORSMiddleware,
    # The UI is served from this same origin; only allow the local UI, never arbitrary websites.
    allow_origins=["http://127.0.0.1:8787", "http://localhost:8787"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

CHAIN_PROFILE = {
    "solana":     {"native": "SOL",  "cost": "low",    "base_hops": 6, "avg_fee_usd": 0.004, "bridge_fee_usd": 0.35, "gas_reserve": 0.00001},
    "base":       {"native": "ETH",  "cost": "low",    "base_hops": 5, "avg_fee_usd": 0.02,  "bridge_fee_usd": 0.40, "gas_reserve": 0.00005},
    "tron":       {"native": "TRX",  "cost": "low",    "base_hops": 5, "avg_fee_usd": 0.08,  "bridge_fee_usd": 0.55, "gas_reserve": 1.0},
    "arbitrum":   {"native": "ETH",  "cost": "medium", "base_hops": 4, "avg_fee_usd": 0.05,  "bridge_fee_usd": 0.45, "gas_reserve": 0.00008},
    "optimism":   {"native": "ETH",  "cost": "medium", "base_hops": 4, "avg_fee_usd": 0.05,  "bridge_fee_usd": 0.45, "gas_reserve": 0.00008},
    "ethereum":   {"native": "ETH",  "cost": "high",   "base_hops": 2, "avg_fee_usd": 1.80,  "bridge_fee_usd": 2.80, "gas_reserve": 0.001},
    "bitcoin":    {"native": "BTC",  "cost": "high",   "base_hops": 2, "avg_fee_usd": 1.80,  "bridge_fee_usd": 3.50, "gas_reserve": 0.00005},
    "bsc":        {"native": "BNB",  "cost": "low",    "base_hops": 4, "avg_fee_usd": 0.04,  "bridge_fee_usd": 0.50, "gas_reserve": 0.0002},
    "avalanche":  {"native": "AVAX", "cost": "low",    "base_hops": 4, "avg_fee_usd": 0.02,  "bridge_fee_usd": 0.55, "gas_reserve": 0.01},
    "polygon":    {"native": "POL",  "cost": "low",    "base_hops": 4, "avg_fee_usd": 0.01,  "bridge_fee_usd": 0.45, "gas_reserve": 0.05},
    "litecoin":   {"native": "LTC",  "cost": "medium", "base_hops": 3, "avg_fee_usd": 0.04,  "bridge_fee_usd": 1.20, "gas_reserve": 0.001},
    "dogecoin":   {"native": "DOGE", "cost": "low",    "base_hops": 3, "avg_fee_usd": 0.03,  "bridge_fee_usd": 1.00, "gas_reserve": 1.0},
    "bitcoincash":{"native": "BCH",  "cost": "medium", "base_hops": 3, "avg_fee_usd": 0.02,  "bridge_fee_usd": 1.10, "gas_reserve": 0.0001},
    "cosmos":     {"native": "ATOM", "cost": "low",    "base_hops": 3, "avg_fee_usd": 0.03,  "bridge_fee_usd": 0.90, "gas_reserve": 0.01},
    "xrp":        {"native": "XRP",  "cost": "low",    "base_hops": 3, "avg_fee_usd": 0.001, "bridge_fee_usd": 0.80, "gas_reserve": 0.1},
    "zcash":      {"native": "ZEC",  "cost": "medium", "base_hops": 3, "avg_fee_usd": 0.02,  "bridge_fee_usd": 1.30, "gas_reserve": 0.0001},
    # EVM testnets (full auto deposit→hops→exit)
    "sepolia":         {"native": "ETH", "cost": "low", "base_hops": 2, "avg_fee_usd": 0.01, "bridge_fee_usd": 0.05, "gas_reserve": 0.0002},
    "base_sepolia":     {"native": "ETH", "cost": "low", "base_hops": 2, "avg_fee_usd": 0.005, "bridge_fee_usd": 0.03, "gas_reserve": 0.0001},
    "arbitrum_sepolia": {"native": "ETH", "cost": "low", "base_hops": 2, "avg_fee_usd": 0.005, "bridge_fee_usd": 0.03, "gas_reserve": 0.0001},
    "optimism_sepolia": {"native": "ETH", "cost": "low", "base_hops": 2, "avg_fee_usd": 0.005, "bridge_fee_usd": 0.03, "gas_reserve": 0.0001},
}


TESTNET_CHAINS = {"sepolia", "base_sepolia", "arbitrum_sepolia", "optimism_sepolia"}
FAUCETS = {
    "sepolia": "https://sepoliafaucet.com/",
    "base_sepolia": "https://www.coinbase.com/faucets/base-ethereum-sepolia-faucet",
    "arbitrum_sepolia": "https://faucet.quicknode.com/arbitrum/sepolia",
    "optimism_sepolia": "https://app.optimism.io/faucet",
}

MODE_PROFILE = {
    # Economy: single path, no middle conversion, lowest fee
    "economy":  {"split": 1, "hop_bonus": 0,  "min_middle_for_conv": 0},
    # Balanced: moderate split + one orthogonal middle
    "balanced": {"split": 3, "hop_bonus": 0,  "min_middle_for_conv": 1},
    # Max: 3x balanced — many paths, more middles, more hops
    "max":      {"split": 9, "hop_bonus": 4,  "min_middle_for_conv": 3},
}

# Rough relative rates for planner display only (not live market).
INDICATIVE_USD = {
    "ETH": 3400.0,
    "SOL": 175.0,
    "BTC": 97000.0,
    "TRX": 0.27,
    "BNB": 620.0,
    "AVAX": 28.0,
    "POL": 0.45,
    "LTC": 84.0,
    "DOGE": 0.18,
    "BCH": 440.0,
    "ATOM": 6.5,
    "XRP": 2.4,
    "ZEC": 48.0,
}

# Families used to pick an orthogonal middle rail
EVM_FAMILY = {"ethereum", "arbitrum", "optimism", "base"}
# Preferred cheap modern intermediate chains (order = preference)
CHEAP_MIDDLE_CANDIDATES = ["solana", "base", "tron", "bsc", "avalanche", "polygon", "litecoin", "dogecoin", "base_sepolia", "arbitrum_sepolia", "optimism_sepolia"]


def _to_usd(amount: float, asset: str) -> float:
    return amount * INDICATIVE_USD.get(asset.upper(), 1.0)


def _from_usd(usd: float, asset: str) -> float:
    rate = INDICATIVE_USD.get(asset.upper(), 1.0)
    return round(usd / rate, 8) if rate else usd


def _same_family(a: str, b: str) -> bool:
    """True if both chains belong to the same broad family (EVM etc.)."""
    a, b = a.lower(), b.lower()
    if a == b:
        return True
    if a in EVM_FAMILY and b in EVM_FAMILY:
        return True
    return False


def choose_middle_conversion(mode: str, source_chain: str, dest_chain: str) -> Optional[str]:
    """Orthogonal intermediate native asset for balanced/max. Economy → None."""
    if mode == "economy":
        return None
    src = source_chain.lower()
    dst = dest_chain.lower()
    candidates = []
    for chain in CHEAP_MIDDLE_CANDIDATES:
        if chain == src or chain == dst:
            continue
        if _same_family(chain, src) and _same_family(chain, dst):
            continue
        candidates.append(chain)
    if not candidates:
        for chain in CHEAP_MIDDLE_CANDIDATES:
            if chain != src and chain != dst:
                candidates.append(chain)
                break
    if not candidates:
        return None
    middle_chain = candidates[0]
    return CHAIN_PROFILE[middle_chain]["native"].upper()


BRIDGES = {
    ("ethereum", "arbitrum"): "Across / Official Arbitrum Bridge",
    ("ethereum", "optimism"): "Across / Official Optimism Bridge",
    ("ethereum", "base"): "Across / Official Base Bridge",
    ("arbitrum", "ethereum"): "Across",
    ("arbitrum", "base"): "Across / Hop",
    ("base", "ethereum"): "Across",
    ("base", "arbitrum"): "Across",
    ("solana", "ethereum"): "deBridge / Wormhole",
    ("ethereum", "solana"): "deBridge / Wormhole",
    ("solana", "arbitrum"): "deBridge",
    ("solana", "base"): "deBridge",
    ("bitcoin", "ethereum"): "Thorchain / atomic swap",
    ("ethereum", "bitcoin"): "Thorchain / atomic swap",
    ("monero", "bitcoin"): "BasicSwap / atomic",
    ("bitcoin", "monero"): "BasicSwap / atomic",
    ("monero", "ethereum"): "via BTC atomic path",
    ("ethereum", "monero"): "via BTC atomic path",
}
DEFAULT_BRIDGE = "deBridge / Across / Stargate"
PLANS: Dict[str, Any] = {}


class StepStatus(str, Enum):
    pending = "pending"
    waiting_deposit = "waiting_deposit"
    prepared = "prepared"
    done = "done"
    failed = "failed"


class RouteRequest(BaseModel):
    source_chain: str
    dest_chain: str
    amount: float = Field(gt=0)
    mode: Literal["economy", "balanced", "max"] = "balanced"
    final_address: str
    # auto | railgun | hops — auto picks Railgun on supported EVM for balanced/max
    privacy_rail: Literal["auto", "railgun", "hops"] = "auto"

    @field_validator("final_address")
    @classmethod
    def non_empty_addr(cls, v: str) -> str:
        v = (v or "").strip()
        if not v or len(v) < 8:
            raise ValueError("final_address too short")
        # Block obvious HTML injection in address field
        if any(c in v for c in "<>\"'"):
            raise ValueError("final_address contains invalid characters")
        return v


class Step(BaseModel):
    id: str
    path_id: int
    index: int
    type: str
    title: str
    chain: str
    asset: str
    amount: float
    address: str
    private_key: Optional[str] = None
    delay_hours: Optional[float] = None
    fee_usd: float = 0
    platform: Optional[str] = None
    action_url: Optional[str] = None
    action_label: Optional[str] = None
    note: str
    is_clean_zone: bool = False
    status: StepStatus = StepStatus.pending
    prepared_tx: Optional[Dict[str, Any]] = None
    spendable: bool = True


class SimulationSummary(BaseModel):
    total_steps: int
    total_paths: int
    split_enabled: bool
    conversion_asset: Optional[str]
    conversion_applied: bool
    total_fee_usd: float
    time_hours_min: float
    time_hours_max: float
    privacy_score: int
    clean_entry: bool = True
    clean_exit: bool = True
    bridges: int
    input_asset: str
    output_asset: str
    mode_profile: Dict[str, Any]
    rpc_configured: Dict[str, bool]
    risk_notes: List[str]
    indicative_rates: Dict[str, float]


class Plan(BaseModel):
    plan_id: str
    source_chain: str
    dest_chain: str
    input_asset: str
    output_asset: str
    amount: float
    mode: str
    split_count: int
    conversion_asset: Optional[str]
    steps: List[Step]
    simulation: SimulationSummary
    total_fee_usd: float
    total_time_hours_min: float
    total_time_hours_max: float
    privacy_score: int
    status: str
    warnings: List[str]
    created_at: float
    version: str = VERSION


def _id():
    return secrets.token_hex(6)


def _delay(mode: str) -> float:
    if mode == "max":
        return round(1.0 + secrets.randbelow(220) / 100, 1)
    if mode == "economy":
        return round(0.1 + secrets.randbelow(40) / 100, 1)
    return round(0.4 + secrets.randbelow(120) / 100, 1)


def _hops(source: str, mode: str, need_conversion: bool) -> int:
    base = CHAIN_PROFILE[source]["base_hops"] + MODE_PROFILE[mode]["hop_bonus"]
    hops = max(2, base)
    if need_conversion:
        # Guarantee at least 1 middle slot so conversion is actually inserted
        min_middle = MODE_PROFILE[mode].get("min_middle_for_conv", 1)
        # hops = clean_head(1) + middle + clean_tail(1)
        while max(0, hops - 2) < min_middle:
            hops += 1
    return hops


def _bridge(a: str, b: str) -> str:
    return BRIDGES.get((a, b)) or BRIDGES.get((b, a)) or DEFAULT_BRIDGE


def _action_for_bridge(platform: str, from_chain: str, to_chain: str) -> tuple:
    """Return (url, label) for the best public UI for this rail."""
    p = (platform or "").lower()
    fc, tc = from_chain.lower(), to_chain.lower()
    if "debridge" in p or "dln" in p:
        return ("https://app.debridge.finance/", "Open deBridge")
    if "thor" in p:
        return ("https://swap.thorchain.org/", "Open THORChain")
    if "across" in p:
        return ("https://app.across.to/bridge", "Open Across")
    if "mayan" in p:
        return ("https://swap.mayan.finance/", "Open Mayan")
    if "stargate" in p:
        return ("https://stargate.finance/bridge", "Open Stargate")
    if "wormhole" in p:
        return ("https://portalbridge.com/", "Open Portal")
    # Family heuristics when platform string is generic
    evm = {"ethereum", "arbitrum", "optimism", "base", "bsc", "polygon", "avalanche"}
    if fc in evm and tc in evm:
        return ("https://app.debridge.finance/", "Open deBridge")
    if fc in ("bitcoin", "litecoin", "dogecoin", "bitcoincash", "cosmos", "xrp", "zcash", "tron", "solana") or tc in (
        "bitcoin", "litecoin", "dogecoin", "bitcoincash", "cosmos", "xrp", "zcash", "tron", "solana"
    ):
        return ("https://swap.thorchain.org/", "Open THORChain")
    return ("https://app.debridge.finance/", "Open bridge")


def _action_for_step(step_type: str, platform: Optional[str], chain: str) -> tuple:
    if step_type == "bridge" or step_type == "conversion":
        if "→" in chain:
            parts = chain.split("→")
            return _action_for_bridge(platform or "", parts[0], parts[-1])
        return _action_for_bridge(platform or "", chain, chain)
    return (None, None)



def _split(total: float, n: int) -> List[float]:
    if n <= 1:
        return [round(total, 8)]
    weights = [secrets.randbelow(40) + 60 for _ in range(n)]
    s = sum(weights)
    parts = [round(total * w / s, 8) for w in weights]
    parts[-1] = round(total - sum(parts[:-1]), 8)
    # Guard against float dust
    if parts[-1] <= 0:
        parts[-1] = round(total / n, 8)
        parts[0] = round(total - sum(parts[1:]), 8)
    return parts


def _wallet(chain: str):
    adapter = get_adapter(chain)
    w = adapter.new_wallet(chain)
    return w


def _prepare(chain: str, key: Optional[str], to: str, amount: float):
    if not key:
        return None
    chain = chain.split("→")[0].strip().lower()
    adapter = get_adapter(chain)
    try:
        if chain in ("ethereum", "arbitrum", "optimism", "base") and hasattr(adapter, "prepare_native_transfer"):
            return adapter.prepare_native_transfer(chain, key, to, amount, reserve_gas=True)
        if chain == "solana" and hasattr(adapter, "prepare_native_transfer"):
            return adapter.prepare_native_transfer(key, to, amount)
    except Exception as e:
        return {"status": "prepare_failed", "error": str(e)}
    return None


def _apply_gas_reserve(chain: str, amount: float) -> float:
    """Subtract a small reserve so hop never tries to spend 100% of balance."""
    reserve = CHAIN_PROFILE.get(chain, {}).get("gas_reserve", 0)
    out = round(amount - reserve, 8)
    return out if out > 0 else amount


def compute_privacy_score(
    mode: str,
    split_n: int,
    conversion: Optional[str],
    conversion_applied: bool,
    needs_bridge: bool,
    actual_conv_steps: int,
    hop_count: int,
) -> int:
    """Honest score based on what the plan actually contains."""
    score = 42
    if mode == "max":
        score += 18
    elif mode == "balanced":
        score += 6
    elif mode == "economy":
        score -= 8
    if split_n >= 5:
        score += 12
    elif split_n >= 3:
        score += 8
    # Orthogonal middle conversion (Solana / Base / Tron) is valuable
    if conversion_applied and conversion in ("SOL", "ETH", "TRX"):
        score += 11
    if conversion and not conversion_applied:
        score -= 5  # claimed but missing
    if needs_bridge:
        score += 3
    if hop_count >= 8:
        score += 6
    elif hop_count >= 4:
        score += 3
    if actual_conv_steps >= split_n and conversion:
        score += 4  # all paths converted
    return max(20, min(94, score))


def build_plan(req: RouteRequest) -> Plan:
    src = req.source_chain.lower()
    dst = req.dest_chain.lower()
    if src not in CHAIN_PROFILE or dst not in CHAIN_PROFILE:
        raise HTTPException(400, f"Unsupported chain: {list(CHAIN_PROFILE)}")

    mode = req.mode
    if mode not in MODE_PROFILE:
        mode = "max"
    warnings: List[str] = []

    profile = MODE_PROFILE[mode]
    split_n = profile["split"]
    conversion = choose_middle_conversion(mode, src, dst)

    # Privacy rail selection (Railgun ZK when available)
    force_rg = None
    if getattr(req, "privacy_rail", "auto") == "railgun":
        force_rg = True
    elif getattr(req, "privacy_rail", "auto") == "hops":
        force_rg = False
    use_railgun = should_use_railgun(mode, src, dst, force=force_rg)
    if use_railgun:
        # Prefer ZK private pool over orthogonal middle hop theater
        conversion = None


    input_asset = CHAIN_PROFILE[src]["native"]
    pf = preflight_min_amount(src, dst, req.amount, split_n, INDICATIVE_USD, input_asset)
    if not pf.get("ok"):
        raise HTTPException(status_code=400, detail={
            "message": "preflight_failed",
            "blockers": pf.get("blockers") or [],
            "notes": pf.get("notes") or [],
            "min_share_usd": pf.get("min_share_usd"),
            "total_usd": pf.get("total_usd"),
            "split_n": split_n,
            "hint": "Increase the amount or switch to Economy mode",
        })
    for n in (pf.get("notes") or []):
        warnings.append(n)
    output_asset = CHAIN_PROFILE[dst]["native"]
    needs_bridge = src != dst
    parts = _split(req.amount, split_n)
    hops = _hops(src, mode, need_conversion=bool(conversion))

    clean_head, clean_tail = 1, 1
    middle = max(0, hops - clean_head - clean_tail)

    # Reset EVM nonce tracker for this plan
    if hasattr(EVM, "reset_nonce_tracker"):
        EVM.reset_nonce_tracker()

    steps: List[Step] = []
    total_fee = 0.0
    idx = 1
    bridges = 0
    conversion_applied = False
    actual_conv_steps = 0
    hop_count = 0

    # ENTRY
    w = _wallet(src)
    fee = CHAIN_PROFILE[src]["avg_fee_usd"]
    total_fee += fee
    entry_step = Step(
        id=_id(), path_id=0, index=idx, type="entry", title="Clean Entry",
        chain=src, asset=input_asset, amount=req.amount,
        address=w.address, private_key=w.private_key, fee_usd=round(fee, 4),
        note=(
            f"Mandatory clean entry. Deposit {req.amount} {input_asset}. "
            f"Keep a small extra for gas (~{CHAIN_PROFILE[src]['gas_reserve']} {input_asset})."
        ),
        is_clean_zone=True, status=StepStatus.waiting_deposit,
        spendable=getattr(w, "spendable", True),
    )
    steps.append(entry_step)
    idx += 1
    entry_key = entry_step.private_key

    for p_idx, part in enumerate(parts, start=1):
        current_chain, current_asset = src, input_asset
        current_amount = part
        prev_key = entry_key

        if split_n > 1:
            w = _wallet(src)
            fee = CHAIN_PROFILE[src]["avg_fee_usd"]
            total_fee += fee
            send_amt = _apply_gas_reserve(src, current_amount)
            steps.append(Step(
                id=_id(), path_id=p_idx, index=idx, type="split",
                title=f"Auto Split → Path {p_idx}",
                chain=src, asset=input_asset, amount=send_amt,
                address=w.address, private_key=w.private_key,
                delay_hours=_delay(mode), fee_usd=round(fee, 4),
                note=f"Mode {mode} auto-split share ≈ {part} (send {send_amt} after gas reserve)",
                is_clean_zone=True,
                prepared_tx=_prepare(src, prev_key, w.address, send_amt),
                spendable=getattr(w, "spendable", True),
            ))
            prev_key = w.private_key
            current_amount = send_amt
            idx += 1

        for i in range(clean_head):
            w = _wallet(current_chain)
            fee = CHAIN_PROFILE[current_chain]["avg_fee_usd"]
            total_fee += fee
            send_amt = _apply_gas_reserve(current_chain, current_amount)
            steps.append(Step(
                id=_id(), path_id=p_idx, index=idx, type="hop",
                title=(f"Path {p_idx} · Safe Hop {i+1}" if split_n > 1 else f"Safe Hop {i+1}"),
                chain=current_chain, asset=current_asset, amount=send_amt,
                address=w.address, private_key=w.private_key,
                delay_hours=_delay(mode), fee_usd=round(fee, 4),
                note="Clean zone near entry", is_clean_zone=True,
                prepared_tx=_prepare(current_chain, prev_key, w.address, send_amt),
                spendable=getattr(w, "spendable", True),
            ))
            prev_key = w.private_key
            current_amount = send_amt
            hop_count += 1
            idx += 1

        # Railgun ZK privacy leg (self-custody app actions)
        if use_railgun and p_idx == 1:
            # One shield/unshield pair per plan (not per path spam)
            sh = action_shield(current_chain)
            fee = railgun_fee_usd(current_chain)
            total_fee += fee
            steps.append(Step(
                id=_id(), path_id=p_idx, index=idx, type="railgun_shield",
                title=f"Railgun Shield · {current_chain.upper()}",
                chain=current_chain, asset=current_asset, amount=current_amount,
                address="", private_key=prev_key,
                delay_hours=_delay(mode), fee_usd=round(fee, 4),
                platform="Railgun ZK",
                action_url=sh["url"],
                action_label=sh["label"],
                note=sh["note"],
                is_clean_zone=False,
                spendable=True,
            ))
            idx += 1
            # Optional delay step (privacy timing)
            steps.append(Step(
                id=_id(), path_id=p_idx, index=idx, type="railgun_wait",
                title="Private balance · wait / optional private transfer",
                chain=current_chain, asset=current_asset, amount=current_amount,
                address="", private_key=prev_key,
                delay_hours=max(0.1, _delay(mode)), fee_usd=0.0,
                platform="Railgun ZK",
                action_url=RAILGUN_APP,
                action_label="Open Railgun",
                note="Keep funds private briefly. Avoid matching exact amount/time on unshield.",
                is_clean_zone=False,
                spendable=True,
            ))
            idx += 1
            us = action_unshield(current_chain)
            fee2 = railgun_fee_usd(current_chain) * 0.5
            total_fee += fee2
            # Unshield toward destination wallet we control on same chain, then bridge if needed
            w_out = _wallet(current_chain)
            steps.append(Step(
                id=_id(), path_id=p_idx, index=idx, type="railgun_unshield",
                title=f"Railgun Unshield · {current_chain.upper()}",
                chain=current_chain, asset=current_asset, amount=current_amount,
                address=w_out.address, private_key=w_out.private_key,
                delay_hours=_delay(mode), fee_usd=round(fee2, 4),
                platform="Railgun ZK",
                action_url=us["url"],
                action_label=us["label"],
                note=us["note"] + f" Receive to fresh plan address {w_out.address[:10]}…",
                is_clean_zone=False,
                spendable=True,
            ))
            prev_key = w_out.private_key
            idx += 1

        for i in range(middle):
            # Conversion on EVERY path when mode requests it
            do_conv = bool(conversion) and i == max(0, middle // 2)
            if do_conv:
                target = conversion  # e.g. "SOL", "ETH", "TRX"
                rail_map = {
                    "SOL": "solana",
                    "ETH": "base",
                    "TRX": "tron",
                    "BTC": "bitcoin",
                    "BNB": "bsc",
                    "AVAX": "avalanche",
                    "POL": "polygon",
                }
                rail = rail_map.get(target, "solana")
                w = _wallet(rail)
                from_leg = current_chain if current_chain in CHAIN_PROFILE else src
                amount_in = float(current_amount)
                fee = CHAIN_PROFILE.get(rail, {}).get("bridge_fee_usd", 0.35)
                usd_val = _to_usd(amount_in, current_asset)
                converted_amt = _from_usd(usd_val * 0.99, target)
                conv_platform = "deBridge DLN"
                try:
                    cq = best_live_quote(from_leg, rail, amount_in, INDICATIVE_USD)
                    if cq and cq.get("live") and "error" not in cq:
                        fee = float(cq.get("fee_usd") or fee)
                        conv_platform = cq.get("platform") or conv_platform
                        if cq.get("out_usd"):
                            converted_amt = _from_usd(float(cq["out_usd"]), target)
                except Exception:
                    pass
                total_fee += fee
                act_url, act_label = _action_for_bridge(conv_platform, from_leg, rail)
                steps.append(Step(
                    id=_id(), path_id=p_idx, index=idx, type="conversion",
                    title=f"Middle → {target} ({rail})",
                    chain=f"{from_leg}→{rail}",
                    asset=target, amount=converted_amt,
                    address=w.address, private_key=w.private_key,
                    delay_hours=_delay(mode), fee_usd=round(fee, 4),
                    platform=conv_platform,
                    action_url=act_url,
                    action_label=act_label,
                    note=f"Auto middle for {mode}. ~${usd_val:.2f} → {converted_amt} {target}.",
                    is_clean_zone=False,
                    spendable=getattr(w, "spendable", True),
                ))
                current_asset, current_chain = target, rail
                current_amount = converted_amt
                conversion_applied = True
                actual_conv_steps += 1
                prev_key = w.private_key
                idx += 1
            else:
                w = _wallet(current_chain if current_chain in CHAIN_PROFILE else src)
                fee = CHAIN_PROFILE.get(current_chain, CHAIN_PROFILE[src])["avg_fee_usd"]
                total_fee += fee
                send_amt = _apply_gas_reserve(
                    current_chain if current_chain in CHAIN_PROFILE else src,
                    current_amount,
                )
                steps.append(Step(
                    id=_id(), path_id=p_idx, index=idx, type="hop",
                    title=(f"Path {p_idx} · Core Hop {i+1}" if split_n > 1 else f"Core Hop {i+1}"),
                    chain=current_chain, asset=current_asset, amount=send_amt,
                    address=w.address, private_key=w.private_key,
                    delay_hours=_delay(mode), fee_usd=round(fee, 4),
                    note="Middle zone hop", is_clean_zone=False,
                    prepared_tx=_prepare(current_chain, prev_key, w.address, send_amt),
                    spendable=getattr(w, "spendable", True),
                ))
                prev_key = w.private_key
                current_amount = send_amt
                hop_count += 1
                idx += 1

        if needs_bridge or current_chain != dst:
            from_chain = current_chain if current_chain in CHAIN_PROFILE else src
            w = _wallet(dst)
            fee = CHAIN_PROFILE.get(from_chain, CHAIN_PROFILE[src])["bridge_fee_usd"]
            platform = _bridge(from_chain, dst)
            note = "Bridge remains outside clean entry/exit. Execution is manual on the chosen platform."
            live_used = False
            try:
                lq = best_live_quote(from_chain, dst, float(current_amount), INDICATIVE_USD)
                if lq and lq.get("live") and "error" not in lq:
                    fee = float(lq.get("fee_usd") or fee)
                    platform = lq.get("platform") or platform
                    note = lq.get("note") or note
                    live_used = True
                    if lq.get("out_usd") and INDICATIVE_USD.get(output_asset.upper()):
                        bridge_amt = _from_usd(float(lq["out_usd"]), output_asset)
                    elif current_asset.upper() != output_asset.upper():
                        usd_val = _to_usd(current_amount, current_asset)
                        bridge_amt = _from_usd(max(0.0, usd_val - fee), output_asset)
                    else:
                        bridge_amt = current_amount
                elif lq and lq.get("error") == "too_small":
                    warnings.append(
                        f"Path {p_idx}: amount too small for live rail — {lq.get('note') or 'min amount'}"
                    )
                    if current_asset.upper() != output_asset.upper():
                        usd_val = _to_usd(current_amount, current_asset)
                        bridge_amt = _from_usd(usd_val * 0.99, output_asset)
                    else:
                        bridge_amt = current_amount
                else:
                    if current_asset.upper() != output_asset.upper():
                        usd_val = _to_usd(current_amount, current_asset)
                        bridge_amt = _from_usd(usd_val * 0.99, output_asset)
                    else:
                        bridge_amt = current_amount
            except Exception:
                if current_asset.upper() != output_asset.upper():
                    usd_val = _to_usd(current_amount, current_asset)
                    bridge_amt = _from_usd(usd_val * 0.99, output_asset)
                else:
                    bridge_amt = current_amount
            total_fee += fee
            bridges += 1
            act_url, act_label = _action_for_bridge(platform, from_chain, dst)
            steps.append(Step(
                id=_id(), path_id=p_idx, index=idx, type="bridge",
                title=f"Bridge {from_chain.upper()} → {dst.upper()}" + (" · LIVE" if live_used else ""),
                chain=f"{from_chain}→{dst}", asset=output_asset, amount=bridge_amt,
                address=w.address, private_key=w.private_key,
                delay_hours=_delay(mode), fee_usd=round(fee, 4),
                platform=platform,
                action_url=act_url,
                action_label=act_label,
                note=note + (" [live]" if live_used else " [model]"),
                is_clean_zone=False,
                spendable=getattr(w, "spendable", True),
            ))
            prev_key = w.private_key
            current_chain, current_asset = dst, output_asset
            current_amount = bridge_amt
            idx += 1

        for i in range(clean_tail):
            w = _wallet(dst)
            fee = CHAIN_PROFILE[dst]["avg_fee_usd"]
            total_fee += fee
            send_amt = _apply_gas_reserve(dst, current_amount)
            steps.append(Step(
                id=_id(), path_id=p_idx, index=idx, type="hop",
                title=(f"Path {p_idx} · Safe Exit Hop {i+1}" if split_n > 1 else f"Safe Exit Hop {i+1}"),
                chain=dst, asset=output_asset, amount=send_amt,
                address=w.address, private_key=w.private_key,
                delay_hours=_delay(mode), fee_usd=round(fee, 4),
                note="Clean zone near exit", is_clean_zone=True,
                prepared_tx=_prepare(dst, prev_key, w.address, send_amt),
                spendable=getattr(w, "spendable", True),
            ))
            prev_key = w.private_key
            current_amount = send_amt
            hop_count += 1
            idx += 1

        fee = CHAIN_PROFILE[dst]["avg_fee_usd"]
        total_fee += fee
        send_amt = _apply_gas_reserve(dst, current_amount)
        steps.append(Step(
            id=_id(), path_id=p_idx, index=idx, type="merge" if split_n > 1 else "final_send",
            title=(f"Path {p_idx} · Merge to Final" if split_n > 1 else "Send to Final Destination"),
            chain=dst, asset=output_asset, amount=send_amt,
            address=req.final_address, private_key=None,
            delay_hours=_delay(mode), fee_usd=round(fee, 4),
            note="Reaches your destination", is_clean_zone=True,
            prepared_tx=_prepare(dst, prev_key, req.final_address, send_amt),
        ))
        idx += 1

    if split_n > 1:
        steps.append(Step(
            id=_id(), path_id=0, index=idx, type="final",
            title="Final Recombined Destination",
            chain=dst, asset=output_asset, amount=req.amount,
            address=req.final_address, private_key=None, fee_usd=0,
            note="All paths recombine here", is_clean_zone=True,
        ))

    delays = [s.delay_hours or 0.25 for s in steps]
    base = sum(delays) / max(1, split_n)
    if mode == "max":
        tmin, tmax = base * 0.95, base * 1.85
    elif mode == "economy":
        tmin, tmax = base * 0.6, base * 1.1
    else:
        tmin, tmax = base * 0.75, base * 1.35

    score = compute_privacy_score(
        mode, split_n, conversion, conversion_applied, needs_bridge,
        actual_conv_steps, hop_count,
    )
    if use_railgun:
        score = min(100, int(score) + privacy_score_bonus(True))

    rpc = SETTINGS.get("rpc", {})
    rpc_configured = {k: bool(rpc.get(k)) for k in ["ethereum", "arbitrum", "optimism", "base", "solana"]}

    risk_notes = [
        "This is a legitimate DeFi privacy hygiene planner, not a mixer service.",
        "Split count is automatic by mode (Economy = 1, Balanced = 3, Max = 9).",
        "Middle conversion uses a cheap orthogonal chain (prefer Solana) unrelated to source/dest.",
        "When source/dest support Railgun, balanced/max auto-insert shield→unshield (self-custody ZK).",
        "Bridge fees use live deBridge/THORChain quotes when available; otherwise model fees.",
        "EVM prepares use sequential nonces (no collision across splits).",
        "Gas reserve is subtracted so hops never send 100% of balance.",
        "Modern cheap rails (Solana / Base / Tron) keep total fees very low even with many hops.",
        "Broadcast stays off unless you enable it after tiny tests.",
        "Each bridge step includes an Open link. You sign in your own wallet.",
    ]

    sim = SimulationSummary(
        total_steps=len(steps),
        total_paths=split_n,
        split_enabled=split_n > 1,
        conversion_asset=conversion if conversion_applied else None,
        conversion_applied=conversion_applied,
        total_fee_usd=round(total_fee, 2),
        time_hours_min=round(tmin, 1),
        time_hours_max=round(tmax, 1),
        privacy_score=score,
        bridges=bridges,
        input_asset=input_asset,
        output_asset=output_asset,
        mode_profile=profile,
        rpc_configured=rpc_configured,
        risk_notes=risk_notes,
        indicative_rates=INDICATIVE_USD,
    )

    plan = Plan(
        plan_id=secrets.token_hex(8),
        source_chain=src,
        dest_chain=dst,
        input_asset=input_asset,
        output_asset=output_asset,
        amount=req.amount,
        mode=mode,
        split_count=split_n,
        conversion_asset=conversion if conversion_applied else None,
        steps=steps,
        simulation=sim,
        total_fee_usd=sim.total_fee_usd,
        total_time_hours_min=sim.time_hours_min,
        total_time_hours_max=sim.time_hours_max,
        privacy_score=score,
        status="waiting_deposit",
        warnings=warnings + [
            "LEGAL: This tool is intended only for legitimate privacy hygiene "
            "(reducing address reuse and unnecessary on-chain linkage of your own funds). "
            "It is not a money transmitter, mixer, or anonymity service. "
            "You are solely responsible for compliance with laws in your jurisdiction.",
            "Review full simulation before depositing.",
            "One-time keys live in session memory only — download the plan.",
            "Enable broadcast only after tiny test amounts.",
            "Native coins only — no token intermediate hops.",
        ],
        created_at=time.time(),
        version=VERSION,
    )
    PLANS[plan.plan_id] = plan.model_dump()
    return plan


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "version": VERSION,
        "active_plans": len(PLANS),
        "mode_profile": MODE_PROFILE,
        "rpc_configured": {
            k: bool(SETTINGS.get("rpc", {}).get(k))
            for k in ["ethereum", "arbitrum", "optimism", "base", "solana"]
        },
        "broadcast_enabled": bool(SETTINGS.get("broadcast_enabled", False)),
        "note": "v5.11 Railgun ZK rail (auto on balanced/max when supported) + deposit detect + EVM auto-bridge.",
    }


@app.get("/api/config")
def get_config():
    return {
        "rpc": SETTINGS.get("rpc", {}),
        "broadcast_enabled": bool(SETTINGS.get("broadcast_enabled", False)),
    }


class ConfigUpdate(BaseModel):
    rpc: Optional[Dict[str, str]] = None
    broadcast_enabled: Optional[bool] = None


@app.post("/api/config")
def update_config(body: ConfigUpdate):
    global SETTINGS, get_adapter, EVM, SOL
    if body.rpc is not None:
        for k, v in body.rpc.items():
            if v and not (v.startswith("http://") or v.startswith("https://")):
                raise HTTPException(400, f"Invalid RPC URL for {k}")
        SETTINGS.setdefault("rpc", {}).update(body.rpc)
    if body.broadcast_enabled is not None:
        SETTINGS["broadcast_enabled"] = body.broadcast_enabled
    CONFIG_PATH.write_text(json.dumps(SETTINGS, indent=2))
    get_adapter, EVM, SOL = build_adapters(SETTINGS)
    return {
        "ok": True,
        "settings": {
            "rpc": SETTINGS.get("rpc", {}),
            "broadcast_enabled": SETTINGS.get("broadcast_enabled", False),
        },
    }


@app.get("/api/chains")
def chains():
    return {
        k: {"native": v["native"], "cost": v["cost"], "base_hops": v["base_hops"]}
        for k, v in CHAIN_PROFILE.items()
    }



class PreflightRequest(BaseModel):
    source_chain: str
    dest_chain: str
    amount: float = Field(gt=0)
    mode: Literal["economy", "balanced", "max"] = "balanced"


@app.post("/api/preflight")
def api_preflight(req: PreflightRequest):
    src = req.source_chain.lower()
    dst = req.dest_chain.lower()
    if src not in CHAIN_PROFILE or dst not in CHAIN_PROFILE:
        raise HTTPException(400, f"Unsupported chain: {list(CHAIN_PROFILE)}")
    mode = req.mode if req.mode in MODE_PROFILE else "balanced"
    split_n = MODE_PROFILE[mode]["split"]
    asset = CHAIN_PROFILE[src]["native"]
    result = preflight_min_amount(src, dst, req.amount, split_n, INDICATIVE_USD, asset)
    result["mode"] = mode
    result["source_chain"] = src
    result["dest_chain"] = dst
    try:
        result["thor_halted"] = sorted(fetch_thor_halted())
    except Exception:
        result["thor_halted"] = []
    return result


@app.post("/api/simulate", response_model=Plan)
@app.post("/api/plan", response_model=Plan)
def create_plan(req: RouteRequest):
    return build_plan(req)


@app.get("/api/plan/{plan_id}")
def get_plan(plan_id: str):
    p = PLANS.get(plan_id)
    if not p:
        raise HTTPException(404, "Plan not found")
    return p


@app.post("/api/plan/{plan_id}/step/{step_id}/done")
def mark_done(plan_id: str, step_id: str):
    p = PLANS.get(plan_id)
    if not p:
        raise HTTPException(404, "Plan not found")
    for s in p["steps"]:
        if s["id"] == step_id:
            s["status"] = StepStatus.done.value
            break
    else:
        raise HTTPException(404, "Step not found")
    p["status"] = (
        "completed"
        if all(x["status"] == StepStatus.done.value for x in p["steps"])
        else "in_progress"
    )
    return p


@app.get("/api/plan/{plan_id}/next")
def plan_next(plan_id: str):
    """Return the next incomplete step and progress counts."""
    p = PLANS.get(plan_id)
    if not p:
        raise HTTPException(404, "Plan not found")
    steps = p.get("steps") or []
    done = sum(1 for s in steps if s.get("status") == StepStatus.done.value)
    total = len(steps)
    nxt = next((s for s in steps if s.get("status") != StepStatus.done.value), None)
    return {
        "plan_id": plan_id,
        "done": done,
        "total": total,
        "pct": round(100 * done / total, 1) if total else 0,
        "next": nxt,
        "status": p.get("status"),
    }




@app.get("/api/faucets")
def faucets():
    return {"testnets": sorted(TESTNET_CHAINS), "faucets": FAUCETS}


@app.get("/api/plan/{plan_id}/balance")
def plan_entry_balance(plan_id: str):
    p = PLANS.get(plan_id)
    if not p:
        raise HTTPException(404, "Plan not found")
    entry = next((s for s in p.get("steps") or [] if s.get("type") == "entry"), None)
    if not entry:
        raise HTTPException(404, "No entry step")
    chain = (entry.get("chain") or p.get("source_chain") or "").lower()
    adapter = get_adapter(chain)
    bal = None
    if hasattr(adapter, "get_balance_native"):
        bal = adapter.get_balance_native(chain, entry.get("address"))
    return {
        "address": entry.get("address"),
        "chain": chain,
        "balance": bal,
        "need": entry.get("amount"),
        "asset": entry.get("asset"),
        "funded": bal is not None and bal >= float(entry.get("amount") or 0) * 0.98,
        "faucet": FAUCETS.get(chain),
    }


@app.post("/api/plan/{plan_id}/execute-next")
def execute_next(plan_id: str):
    """
    Advance the plan by one step automatically when possible.
    - hop/split/final with signed prepared_tx → broadcast (if enabled)
    - bridge/conversion with action_url → returns open_url for client to open
    - entry waiting_deposit → returns deposit instructions
    Never moves funds from a third-party pool; only the plan's own temp keys.
    """
    p = PLANS.get(plan_id)
    if not p:
        raise HTTPException(404, "Plan not found")
    steps = p.get("steps") or []
    nxt = next((s for s in steps if s.get("status") != StepStatus.done.value), None)
    if not nxt:
        return {"ok": True, "done": True, "message": "Plan complete", "plan": p}

    stype = nxt.get("type")
    sid = nxt["id"]

    # Entry: auto-detect deposit via RPC when possible
    if stype == "entry" or nxt.get("status") == StepStatus.waiting_deposit.value:
        chain = (nxt.get("chain") or p.get("source_chain") or "").lower()
        addr = nxt.get("address")
        need = float(nxt.get("amount") or 0)
        bal = None
        try:
            adapter = get_adapter(chain)
            if hasattr(adapter, "get_balance_native") and addr:
                bal = adapter.get_balance_native(chain, addr)
        except Exception:
            bal = None
        if bal is not None and bal + 1e-12 >= need * 0.98:
            nxt["status"] = StepStatus.done.value
            nxt["note"] = (nxt.get("note") or "") + f" | funded bal={bal}"
            p["status"] = "in_progress"
            PLANS[plan_id] = p
            return {
                "ok": True,
                "done": False,
                "action": "deposit_detected",
                "balance": bal,
                "step": nxt,
                "message": f"Deposit detected ({bal} {nxt.get('asset')}). Continuing.",
                "plan": p,
            }
        return {
            "ok": True,
            "done": False,
            "action": "deposit",
            "step": nxt,
            "balance": bal,
            "need": need,
            "faucet": FAUCETS.get(chain),
            "message": f"Waiting for deposit of {need} {nxt.get('asset')} to entry address."
                       + (f" Balance now: {bal}" if bal is not None else " (RPC balance unavailable)"),
            "plan": p,
        }

    # Railgun self-custody steps — open app (ZK proofs in user wallet)
    if stype in ("railgun_shield", "railgun_unshield", "railgun_wait"):
        return {
            "ok": True,
            "done": False,
            "action": "open_railgun",
            "step": nxt,
            "open_url": nxt.get("action_url") or RAILGUN_APP,
            "message": nxt.get("note") or "Complete this Railgun step in the app, then continue.",
            "plan": p,
        }

    # Bridge / conversion: try full auto via deBridge + plan keys
    if stype in ("bridge", "conversion"):

        if not SETTINGS.get("broadcast_enabled", False):
            return {
                "ok": False,
                "done": False,
                "action": "enable_broadcast",
                "step": nxt,
                "message": "Enable broadcast for automatic bridge submission.",
                "plan": p,
            }
        # Source of funds = last completed step with a private key
        steps = p.get("steps") or []
        src_step = None
        for s in reversed(steps):
            if s.get("id") == nxt.get("id"):
                continue
            if s.get("status") == StepStatus.done.value and s.get("private_key"):
                src_step = s
                break
        if not src_step or not src_step.get("private_key"):
            # fallback: any prior step with key
            for s in steps:
                if s.get("id") == nxt.get("id"):
                    break
                if s.get("private_key"):
                    src_step = s
        chain_field = (nxt.get("chain") or "")
        if "→" in chain_field:
            from_chain, to_chain = [x.strip().lower() for x in chain_field.split("→", 1)]
        else:
            from_chain = (src_step.get("chain") if src_step else p.get("source_chain") or "").split("→")[0].strip().lower()
            to_chain = chain_field.lower() or (p.get("dest_chain") or "").lower()

        # Same chain conversion/bridge: just mark and continue (no external bridge)
        if from_chain == to_chain:
            nxt["status"] = StepStatus.done.value
            nxt["note"] = (nxt.get("note") or "") + " | same-chain skip"
            PLANS[plan_id] = p
            return {
                "ok": True,
                "done": False,
                "action": "bridge_skipped_same_chain",
                "step": nxt,
                "message": "Same-chain leg — skipped external bridge.",
                "plan": p,
            }

        amount = float(src_step.get("amount") if src_step else nxt.get("amount") or 0)
        recipient = nxt.get("address") or p.get("steps", [{}])[-1].get("address")
        # Prefer destination temp wallet on this bridge step
        recipient = nxt.get("address")

        if src_step and is_evm(from_chain) and is_evm(to_chain) and recipient:
            def _get_w3(ch):
                ad = get_adapter(ch)
                return ad._w3(ch) if hasattr(ad, "_w3") else None

            def _bcast(prepared):
                ad = get_adapter(from_chain)
                return ad.broadcast(prepared)

            result = execute_debridge_bridge(
                from_chain=from_chain,
                to_chain=to_chain,
                amount_native=amount,
                from_private_key=src_step["private_key"],
                recipient=recipient,
                get_w3=_get_w3,
                broadcast_fn=_bcast,
            )
            if result.get("ok"):
                nxt["status"] = StepStatus.done.value
                nxt["note"] = (nxt.get("note") or "") + f" | auto-bridge {result.get('tx_hash')}"
                p["status"] = (
                    "completed"
                    if all(x.get("status") == StepStatus.done.value for x in steps)
                    else "in_progress"
                )
                PLANS[plan_id] = p
                return {
                    "ok": True,
                    "done": p["status"] == "completed",
                    "action": "bridge_submitted",
                    "tx_hash": result.get("tx_hash"),
                    "step": nxt,
                    "message": result.get("message") or "Bridge submitted",
                    "plan": p,
                }
            # API/sign failed → fall open URL for manual, but keep auto loop possible
            return {
                "ok": False,
                "done": False,
                "action": "open_bridge",
                "step": nxt,
                "open_url": nxt.get("action_url"),
                "message": f"Auto-bridge failed ({result.get('error')}). Open bridge UI or retry.",
                "plan": p,
            }

        return {
            "ok": True,
            "done": False,
            "action": "open_bridge",
            "step": nxt,
            "open_url": nxt.get("action_url"),
            "message": f"Complete {nxt.get('platform') or 'bridge'} (non-EVM auto not available).",
            "plan": p,
        }

    # Prepared hop / split / final_send: try broadcast
    prepared = nxt.get("prepared_tx")
    if prepared and prepared.get("raw_transaction"):
        if not SETTINGS.get("broadcast_enabled", False):
            return {
                "ok": False,
                "done": False,
                "action": "enable_broadcast",
                "step": nxt,
                "message": "Enable broadcast in Advanced to auto-send signed hops.",
                "plan": p,
            }
        chain = (nxt.get("chain") or "").split("→")[0].strip().lower()
        adapter = get_adapter(chain if chain in CHAIN_PROFILE else p["source_chain"])
        if not hasattr(adapter, "broadcast"):
            return {
                "ok": False,
                "done": False,
                "action": "manual",
                "step": nxt,
                "message": "No broadcast adapter for this chain.",
                "plan": p,
            }
        result = adapter.broadcast(prepared)
        ok = getattr(result, "ok", None)
        if ok is None and isinstance(result, dict):
            ok = result.get("ok")
        if ok:
            nxt["status"] = StepStatus.done.value
            tx_hash = getattr(result, "tx_hash", None) or (result.get("tx_hash") if isinstance(result, dict) else None)
            nxt["note"] = (nxt.get("note") or "") + f" | broadcast {tx_hash or 'ok'}"
            p["status"] = (
                "completed"
                if all(x.get("status") == StepStatus.done.value for x in steps)
                else "in_progress"
            )
            PLANS[plan_id] = p
            return {
                "ok": True,
                "done": p["status"] == "completed",
                "action": "broadcasted",
                "tx_hash": tx_hash,
                "step": nxt,
                "message": f"Broadcasted step {nxt.get('title')}",
                "plan": p,
            }
        err = getattr(result, "error", None) or (result.get("error") if isinstance(result, dict) else str(result))
        return {
            "ok": False,
            "done": False,
            "action": "broadcast_failed",
            "step": nxt,
            "message": str(err),
            "plan": p,
        }

    # Fallback: markable manual step
    return {
        "ok": True,
        "done": False,
        "action": "manual",
        "step": nxt,
        "message": f"Complete manually: {nxt.get('title')}",
        "plan": p,
    }


@app.post("/api/plan/{plan_id}/step/{step_id}/broadcast")
def broadcast_step(plan_id: str, step_id: str):

    p = PLANS.get(plan_id)
    if not p:
        raise HTTPException(404, "Plan not found")
    step = next((s for s in p["steps"] if s["id"] == step_id), None)
    if not step:
        raise HTTPException(404, "Step not found")
    prepared = step.get("prepared_tx")
    if not prepared:
        raise HTTPException(400, "No prepared tx on this step")
    chain = step.get("chain", "").split("→")[0]
    adapter = get_adapter(chain if chain in CHAIN_PROFILE else p["source_chain"])
    if not hasattr(adapter, "broadcast"):
        raise HTTPException(400, "Broadcast not supported for this chain adapter")
    result = adapter.broadcast(prepared)
    return result.__dict__ if hasattr(result, "__dict__") else result


@app.post("/api/reset")
def reset():
    n = len(PLANS)
    PLANS.clear()
    if hasattr(EVM, "reset_nonce_tracker"):
        EVM.reset_nonce_tracker()
    return {"reset": True, "cleared_plans": n}


FRONTEND_DIR = Path(__file__).parent.parent / "frontend"


@app.get("/")
def index():
    f = FRONTEND_DIR / "index.html"
    return FileResponse(f) if f.exists() else {"msg": "frontend missing"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8787, reload=False)
