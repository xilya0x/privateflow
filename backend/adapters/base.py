from dataclasses import dataclass, field
from typing import Optional, Dict, Any


@dataclass
class WalletInfo:
    address: str
    private_key: str
    family: str
    spendable: bool = True
    meta: Optional[Dict[str, Any]] = None


@dataclass
class BroadcastResult:
    ok: bool
    tx_hash: Optional[str] = None
    error: Optional[str] = None
    raw: Optional[Dict[str, Any]] = None
