from eth_account import Account
from .base import WalletInfo, BroadcastResult
from typing import Optional, Dict, Any, List

try:
    from web3 import Web3
except Exception:  # pragma: no cover
    Web3 = None


class EVMAdapter:
    family = "evm"
    CHAINS = {
        "ethereum": {"chain_id": 1, "native": "ETH", "fee_usd": 2.6, "decimals": 18},
        "arbitrum": {"chain_id": 42161, "native": "ETH", "fee_usd": 0.08, "decimals": 18},
        "optimism": {"chain_id": 10, "native": "ETH", "fee_usd": 0.07, "decimals": 18},
        "base": {"chain_id": 8453, "native": "ETH", "fee_usd": 0.012, "decimals": 18},
        # testnets
        "sepolia": {"chain_id": 11155111, "native": "ETH", "fee_usd": 0.01, "decimals": 18},
        "base_sepolia": {"chain_id": 84532, "native": "ETH", "fee_usd": 0.005, "decimals": 18},
        "arbitrum_sepolia": {"chain_id": 421614, "native": "ETH", "fee_usd": 0.005, "decimals": 18},
        "optimism_sepolia": {"chain_id": 11155420, "native": "ETH", "fee_usd": 0.005, "decimals": 18},
    }

    def __init__(
        self,
        rpc_map: Optional[Dict[str, str]] = None,
        rpc_fallbacks: Optional[Dict[str, List[str]]] = None,
        broadcast_enabled: bool = False,
    ):
        self.rpc_map = rpc_map or {}
        self.rpc_fallbacks = rpc_fallbacks or {}
        self.broadcast_enabled = broadcast_enabled

    def supports(self, chain: str) -> bool:
        return chain.lower() in self.CHAINS

    def new_wallet(self, chain: str = "ethereum") -> WalletInfo:
        acct = Account.create()
        c = chain.lower()
        return WalletInfo(
            address=acct.address,
            private_key=acct.key.hex(),
            family=self.family,
            spendable=True,
            meta={"chain": c, "chain_id": self.CHAINS[c]["chain_id"]},
        )

    def estimate_fee_usd(self, chain: str) -> float:
        return self.CHAINS.get(chain.lower(), {}).get("fee_usd", 0.1)

    def _rpc_list(self, chain: str) -> List[str]:
        c = chain.lower()
        urls = []
        primary = self.rpc_map.get(c)
        if primary:
            urls.append(primary)
        for u in self.rpc_fallbacks.get(c, []):
            if u and u not in urls:
                urls.append(u)
        return urls

    def _w3(self, chain: str):
        if Web3 is None:
            return None
        for rpc in self._rpc_list(chain):
            try:
                w3 = Web3(Web3.HTTPProvider(rpc, request_kwargs={"timeout": 12}))
                _ = w3.eth.chain_id
                return w3
            except Exception:
                continue
        return None

    def get_balance_native(self, chain: str, address: str) -> Optional[float]:
        """Return native balance in human units, or None if RPC unavailable."""
        w3 = self._w3(chain)
        if w3 is None or Web3 is None:
            return None
        try:
            if not w3.is_address(address):
                return None
            wei = w3.eth.get_balance(Web3.to_checksum_address(address))
            decimals = self.CHAINS[chain.lower()]["decimals"]
            return float(wei) / (10 ** decimals)
        except Exception:
            return None

    def prepare_native_transfer(
        self,
        chain: str,
        from_key: str,
        to: str,
        amount_native: float,
        min_reserve: float = 0.0,
    ) -> dict:
        chain = chain.lower()
        info = self.CHAINS[chain]
        acct = Account.from_key(from_key)
        decimals = info["decimals"]
        value = int(amount_native * (10 ** decimals))
        payload = {
            "family": self.family,
            "chain": chain,
            "chain_id": info["chain_id"],
            "from": acct.address,
            "to": to,
            "value": value,
            "amount_native": amount_native,
            "type": "native_transfer",
            "status": "prepared",
        }
        w3 = self._w3(chain)
        if w3 is None:
            payload["note"] = "No working RPC for this chain"
            payload["status"] = "no_rpc"
            return payload
        try:
            if not w3.is_address(to):
                payload["status"] = "invalid_to"
                payload["note"] = "Invalid destination address"
                return payload
            to_cs = Web3.to_checksum_address(to)
            nonce = w3.eth.get_transaction_count(acct.address)
            gas_price = w3.eth.gas_price
            # Arbitrum needs more than 21000 gas for a plain transfer
            gas_limit = w3.eth.estimate_gas({"from": acct.address, "to": to_cs, "value": 0})
            gas_cost = gas_limit * gas_price

            # Keep headroom for price moves and L2 data fees
            keep = max(2 * gas_cost, int(min_reserve * (10 ** decimals)))
            value = min(value, w3.eth.get_balance(acct.address) - keep)
            if value <= 0:
                payload["status"] = "no_funds"
                return payload
            payload["value"] = value
            payload["amount_native"] = float(value) / (10 ** decimals)

            tx = {
                "to": to_cs,
                "value": value,
                "nonce": nonce,
                "gas": gas_limit,
                "gasPrice": gas_price,
                "chainId": info["chain_id"],
            }
            signed = acct.sign_transaction(tx)
            raw = (
                signed.raw_transaction.hex()
                if hasattr(signed, "raw_transaction")
                else signed.rawTransaction.hex()
            )
            payload.update({
                "status": "signed",
                "nonce": nonce,
                "gasPrice": int(gas_price),
                "gas": gas_limit,
                "gas_cost_wei": int(gas_cost),
                "raw_transaction": raw if raw.startswith("0x") else "0x" + raw,
                "note": f"Signed nonce={nonce}",
            })
        except Exception as e:
            payload["status"] = "prepare_error"
            payload["note"] = str(e)
        return payload

    def tx_status(self, chain: str, tx_hash: str) -> Optional[bool]:
        """True mined ok, False reverted, None still pending or RPC unavailable."""
        w3 = self._w3(chain)
        if w3 is None:
            return None
        try:
            h = tx_hash if tx_hash.startswith("0x") else "0x" + tx_hash
            return w3.eth.get_transaction_receipt(h)["status"] == 1
        except Exception:
            return None

    def broadcast(self, prepared: dict) -> BroadcastResult:
        if not self.broadcast_enabled:
            return BroadcastResult(ok=False, error="broadcast_enabled=false in config", raw=prepared)
        chain = prepared.get("chain")
        raw = prepared.get("raw_transaction")
        if not raw:
            return BroadcastResult(ok=False, error="missing raw_transaction", raw=prepared)
        w3 = self._w3(chain)
        if w3 is None:
            return BroadcastResult(ok=False, error="RPC not configured / all endpoints failed", raw=prepared)
        try:
            hx = raw[2:] if isinstance(raw, str) and raw.startswith("0x") else raw
            tx_hash = w3.eth.send_raw_transaction(bytes.fromhex(hx))
            return BroadcastResult(ok=True, tx_hash=tx_hash.hex(), raw={"prepared": prepared})
        except Exception as e:
            return BroadcastResult(ok=False, error=str(e), raw=prepared)
