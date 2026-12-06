from typing import Optional, Dict, Any
from .base import WalletInfo, BroadcastResult
from .crypto_utils import solana_keypair

try:
    import httpx
except Exception:
    httpx = None


class SolanaAdapter:
    family = "solana"

    def __init__(self, rpc_url: Optional[str] = None, rpc_fallbacks: Optional[list] = None, broadcast_enabled: bool = False):
        self.rpc_url = rpc_url
        self.rpc_fallbacks = rpc_fallbacks or []
        self.broadcast_enabled = broadcast_enabled

    def supports(self, chain: str) -> bool:
        return chain.lower() == "solana"

    def new_wallet(self, chain: str = "solana") -> WalletInfo:
        address, seed_hex = solana_keypair()
        return WalletInfo(
            address=address,
            private_key=seed_hex,
            family=self.family,
            spendable=True,
            meta={
                "chain": "solana",
                "note": "Real Ed25519 keypair. private_key is 32-byte seed hex. "
                        "Import via solders/solana-py as Keypair.from_seed(bytes.fromhex(...)).",
            },
        )

    def estimate_fee_usd(self, chain: str = "solana") -> float:
        return 0.002

    def prepare_native_transfer(self, from_key: str, to: str, amount_native: float) -> dict:
        lamports = int(amount_native * 1_000_000_000)
        # Leave a small fee buffer note; actual fee ~5000 lamports
        return {
            "family": self.family,
            "chain": "solana",
            "to": to,
            "value_lamports": lamports,
            "amount_native": amount_native,
            "type": "native_transfer",
            "status": "prepared",
            "note": (
                "Prepared Solana transfer intent. Full serialized sign needs solders. "
                "Leave ≥0.000005 SOL for fees when funding."
            ),
            "rpc": self.rpc_url,
        }

    def rpc_health(self) -> Dict[str, Any]:
        urls = []
        if self.rpc_url:
            urls.append(self.rpc_url)
        urls.extend(self.rpc_fallbacks)
        if not urls or httpx is None:
            return {"ok": False, "error": "RPC or httpx missing"}
        last = None
        for url in urls:
            try:
                r = httpx.post(
                    url,
                    json={"jsonrpc": "2.0", "id": 1, "method": "getHealth"},
                    timeout=12,
                )
                body = r.json()
                if r.status_code == 200:
                    return {"ok": True, "body": body, "rpc": url}
                last = body
            except Exception as e:
                last = str(e)
        return {"ok": False, "error": last}

    def broadcast(self, prepared: dict) -> BroadcastResult:
        if not self.broadcast_enabled:
            return BroadcastResult(ok=False, error="broadcast_enabled=false in config", raw=prepared)
        return BroadcastResult(
            ok=False,
            error="Solana live sign/broadcast still needs solders keypair integration",
            raw=prepared,
        )
