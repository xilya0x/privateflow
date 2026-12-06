"""
Non-custodial bridge execution using plan temporary keys.
EVM → EVM via deBridge DLN create-tx + local sign + broadcast.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple
import httpx

UA = "PrivateFlow/5.9 (auto-bridge)"
TIMEOUT = 25.0

# Mainnet deBridge chain ids
DEBRIDGE_CHAIN_ID = {
    "ethereum": 1,
    "optimism": 10,
    "bsc": 56,
    "polygon": 137,
    "arbitrum": 42161,
    "avalanche": 43114,
    "base": 8453,
}

# Testnets: deBridge public DLN is mainnet-oriented; we still attempt
# known public chain ids where documented. If API rejects, caller falls back.
DEBRIDGE_CHAIN_ID_TEST = {
    "sepolia": 11155111,
    "base_sepolia": 84532,
    "arbitrum_sepolia": 421614,
    "optimism_sepolia": 11155420,
}

EVM_NATIVE = "0x0000000000000000000000000000000000000000"
DECIMALS = 18

TESTNETS = set(DEBRIDGE_CHAIN_ID_TEST.keys())
MAINNET_EVM = set(DEBRIDGE_CHAIN_ID.keys())


def is_evm(chain: str) -> bool:
    c = chain.lower()
    return c in DEBRIDGE_CHAIN_ID or c in DEBRIDGE_CHAIN_ID_TEST


def chain_id(chain: str) -> Optional[int]:
    c = chain.lower()
    return DEBRIDGE_CHAIN_ID.get(c) or DEBRIDGE_CHAIN_ID_TEST.get(c)


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, headers={"User-Agent": UA}, follow_redirects=True)


def debridge_create_tx(
    from_chain: str,
    to_chain: str,
    amount_native: float,
    sender: str,
    recipient: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Returns (tx_payload, error).
    tx_payload includes raw fields needed to sign: to, data, value, chainId.
    """
    fc, tc = from_chain.lower(), to_chain.lower()
    src_id = chain_id(fc)
    dst_id = chain_id(tc)
    if not src_id or not dst_id:
        return None, f"unsupported chain pair {fc}->{tc}"
    if amount_native <= 0:
        return None, "amount must be positive"

    atomic = int(amount_native * (10 ** DECIMALS))
    if atomic <= 0:
        return None, "amount too small"

    params = {
        "srcChainId": str(src_id),
        "srcChainTokenIn": EVM_NATIVE,
        "srcChainTokenInAmount": str(atomic),
        "dstChainId": str(dst_id),
        "dstChainTokenOut": EVM_NATIVE,
        "dstChainTokenOutRecipient": recipient,
        "srcChainOrderAuthorityAddress": sender,
        "dstChainOrderAuthorityAddress": recipient,
        "senderAddress": sender,
        "prependOperatingExpenses": "true",
    }
    try:
        with _client() as c:
            r = c.get("https://dln.debridge.finance/v1.0/dln/order/create-tx", params=params)
            data = r.json()
            if r.status_code != 200:
                return None, str(data.get("errorMessage") or data.get("error") or data)[:300]
            tx = data.get("tx")
            if not tx:
                return None, "deBridge returned no tx (pair may be unsupported)"
            # Normalize
            out = {
                "to": tx.get("to"),
                "data": tx.get("data") or "0x",
                "value": int(tx.get("value") or 0),
                "chainId": src_id,
                "from": sender,
                "estimation": data.get("estimation"),
                "orderId": data.get("orderId"),
            }
            if not out["to"]:
                return None, "deBridge tx missing to"
            return out, None
    except Exception as e:
        return None, str(e)


def sign_and_prepare_evm_tx(
    private_key: str,
    to: str,
    value: int,
    data: str,
    chain: str,
    rpc_w3,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Sign arbitrary EVM tx with plan key. rpc_w3 is a live Web3 instance."""
    try:
        from eth_account import Account
        from web3 import Web3
    except Exception as e:
        return None, f"web3/eth_account missing: {e}"
    if rpc_w3 is None:
        return None, "no RPC"
    try:
        acct = Account.from_key(private_key)
        nonce = rpc_w3.eth.get_transaction_count(acct.address)
        gas_price = rpc_w3.eth.gas_price
        # estimate gas
        tx_for_est = {
            "from": acct.address,
            "to": Web3.to_checksum_address(to),
            "value": value,
            "data": data if data.startswith("0x") else "0x" + data,
            "nonce": nonce,
            "gasPrice": gas_price,
            "chainId": rpc_w3.eth.chain_id,
        }
        try:
            gas = rpc_w3.eth.estimate_gas(tx_for_est)
            gas = int(gas * 1.2)
        except Exception:
            gas = 350000
        tx_for_est["gas"] = gas
        signed = acct.sign_transaction(tx_for_est)
        raw = (
            signed.raw_transaction.hex()
            if hasattr(signed, "raw_transaction")
            else signed.rawTransaction.hex()
        )
        if not raw.startswith("0x"):
            raw = "0x" + raw
        return {
            "status": "signed",
            "chain": chain.lower(),
            "from": acct.address,
            "to": to,
            "value": value,
            "gas": gas,
            "gasPrice": int(gas_price),
            "nonce": nonce,
            "raw_transaction": raw,
            "type": "bridge_debridge",
        }, None
    except Exception as e:
        return None, str(e)


def execute_debridge_bridge(
    *,
    from_chain: str,
    to_chain: str,
    amount_native: float,
    from_private_key: str,
    recipient: str,
    get_w3,
    broadcast_fn,
) -> Dict[str, Any]:
    """
    Full auto bridge attempt.
    get_w3(chain) -> web3 or None
    broadcast_fn(prepared_dict) -> object with .ok .tx_hash .error
    """
    try:
        from eth_account import Account
    except Exception as e:
        return {"ok": False, "error": str(e)}

    acct = Account.from_key(from_private_key)
    sender = acct.address
    tx_spec, err = debridge_create_tx(from_chain, to_chain, amount_native, sender, recipient)
    if err:
        return {"ok": False, "error": err, "action": "bridge_api_failed"}

    w3 = get_w3(from_chain)
    prepared, err2 = sign_and_prepare_evm_tx(
        from_private_key,
        tx_spec["to"],
        tx_spec["value"],
        tx_spec["data"],
        from_chain,
        w3,
    )
    if err2:
        return {"ok": False, "error": err2, "action": "sign_failed"}

    result = broadcast_fn(prepared)
    ok = getattr(result, "ok", None)
    if ok is None and isinstance(result, dict):
        ok = result.get("ok")
    if not ok:
        err3 = getattr(result, "error", None) or (result.get("error") if isinstance(result, dict) else str(result))
        return {"ok": False, "error": str(err3), "action": "broadcast_failed", "prepared": prepared}

    tx_hash = getattr(result, "tx_hash", None) or (result.get("tx_hash") if isinstance(result, dict) else None)
    return {
        "ok": True,
        "tx_hash": tx_hash,
        "orderId": tx_spec.get("orderId"),
        "action": "bridge_submitted",
        "message": f"Bridge submitted {tx_hash}",
    }
