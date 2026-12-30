from .evm import EVMAdapter
from .solana import SolanaAdapter
from .base import WalletInfo
from .crypto_utils import bitcoin_p2wpkh_address, tron_address_from_priv
from eth_account import Account
from typing import Dict, Any


class BitcoinAdapter:
    family = "bitcoin"

    def supports(self, chain: str) -> bool:
        return chain.lower() == "bitcoin"

    def new_wallet(self, chain: str = "bitcoin") -> WalletInfo:
        acct = Account.create()
        priv = acct.key.hex()
        addr = bitcoin_p2wpkh_address(priv)
        return WalletInfo(
            address=addr,
            private_key=priv,
            family=self.family,
            spendable=True,
            meta={
                "chain": "bitcoin",
                "type": "p2wpkh",
                "note": "Real secp256k1 + bech32 P2WPKH. Use as WIF/hex in a BTC wallet that accepts raw keys.",
            },
        )

    def estimate_fee_usd(self, chain: str = "bitcoin") -> float:
        return 1.9


class TronAdapter:
    family = "tron"

    def supports(self, chain: str) -> bool:
        return chain.lower() == "tron"

    def new_wallet(self, chain: str = "tron") -> WalletInfo:
        acct = Account.create()
        priv = acct.key.hex()
        addr = tron_address_from_priv(priv)
        return WalletInfo(
            address=addr,
            private_key=priv,
            family=self.family,
            spendable=True,
            meta={
                "chain": "tron",
                "note": "Real Tron address (base58check 0x41). Same secp256k1 key as ETH-style.",
            },
        )

    def estimate_fee_usd(self, chain: str = "tron") -> float:
        return 0.05


def build_adapters(settings: Dict[str, Any]):
    rpc = settings.get("rpc", {})
    fallbacks = settings.get("rpc_fallbacks", {})
    broadcast = bool(settings.get("broadcast_enabled", False))
    evm = EVMAdapter(rpc_map=rpc, rpc_fallbacks=fallbacks, broadcast_enabled=broadcast)
    sol = SolanaAdapter(
        rpc_url=rpc.get("solana"),
        rpc_fallbacks=fallbacks.get("solana", []),
        broadcast_enabled=broadcast,
    )
    specialized = {
        "bitcoin": BitcoinAdapter(),
        "tron": TronAdapter(),
    }

    def get_adapter(chain: str):
        c = chain.lower().split("→")[0].strip()
        if evm.supports(c):
            return evm
        if sol.supports(c):
            return sol
        if c in specialized:
            return specialized[c]
        # Never hand out an address nobody can spend from
        raise ValueError(f"unsupported chain: {chain}")

    return get_adapter, evm, sol
