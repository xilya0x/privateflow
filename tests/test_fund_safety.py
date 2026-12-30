import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from web3 import Web3

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
import main  # noqa: E402

DEST = "0x" + "11" * 20


class FakeEth:
    gas_price = 10**9
    balance = 10**18

    def __init__(self):
        self.sent = []
        self.receipt = None

    def get_transaction_count(self, _):
        return 0

    def get_balance(self, _):
        return self.balance

    def estimate_gas(self, _):
        return 21000

    def send_raw_transaction(self, raw):
        self.sent.append(raw)
        return b"\xab" * 32

    def get_transaction_receipt(self, _):
        if self.receipt is None:
            raise LookupError("pending")
        return {"status": self.receipt}


@pytest.fixture
def eth(monkeypatch):
    class W3:
        eth = FakeEth()

        def is_address(self, a):
            return Web3.is_address(a)

    w3 = W3()
    monkeypatch.setattr(main.EVM, "_w3", lambda chain: w3)
    monkeypatch.setattr(main.EVM, "broadcast_enabled", True)
    monkeypatch.setitem(main.SETTINGS, "broadcast_enabled", True)
    return w3.eth


def plan(chain="ethereum", mode="economy", amount=0.5):
    req = main.RouteRequest(source_chain=chain, dest_chain=chain, amount=amount,
                            mode=mode, final_address=DEST, privacy_rail="hops")
    return main.build_plan(req)


def test_every_offered_chain_has_a_spendable_wallet():
    for chain in main.CHAIN_PROFILE:
        assert main._wallet(chain).spendable, chain


def test_unknown_chain_never_gets_an_address():
    with pytest.raises(ValueError):
        main.get_adapter("xrp")


@pytest.mark.parametrize("chain", ["ethereum", "sepolia"])
def test_hop_sends_real_amount_and_waits_for_receipt(eth, chain):
    p = main.PLANS[plan(chain).plan_id]
    hop = p["steps"][1]
    assert main.send_step(p, hop)["action"] == "pending"
    assert hop["status"] != "done"
    main.send_step(p, hop)
    assert len(eth.sent) == 1  # never signed twice while pending
    eth.receipt = 1
    main.send_step(p, hop)
    assert hop["status"] == "done"


def test_signed_value_is_not_zero(eth):
    p = plan()
    tx = main.EVM.prepare_native_transfer("ethereum", p.steps[0].private_key, DEST, 0.4)
    assert tx["value"] == 4 * 10**17


def test_empty_source_sends_nothing(eth):
    eth.balance = 0
    p = main.PLANS[plan().plan_id]
    assert main.send_step(p, p["steps"][1])["action"] == "pending"
    assert not eth.sent


def test_split_paths_link_to_their_own_funds(eth):
    p = plan(mode="balanced", amount=5)
    by_id = {s.id: s for s in p.steps}
    for s in p.steps[1:]:
        source = by_id[s.source_step_id]
        assert source.type == "entry" or source.path_id == s.path_id or s.type == "final"


@pytest.mark.parametrize("bad", ["not-an-address", "0x" + "11" * 19])
def test_bad_destination_is_rejected(bad):
    with pytest.raises(HTTPException):
        main.build_plan(main.RouteRequest(source_chain="ethereum", dest_chain="ethereum",
                                          amount=0.5, final_address=bad))


def test_foreign_host_header_is_rejected():
    from fastapi.testclient import TestClient
    assert TestClient(main.app, base_url="http://evil.example").get("/api/config").status_code == 400
    assert TestClient(main.app, base_url="http://127.0.0.1:8787").get("/api/config").status_code == 200
