"""Integration test against a Base mainnet fork (Anvil).

Run: ape test --network base:mainnet-fork:foundry
"""
import pytest
from ape import chain

from tests.utils.merkle import leaf_hash, merkle_proof, merkle_root

PRESALE = 0


@pytest.fixture(autouse=True)
def _require_base_fork():
    if chain.chain_id != 8453:
        pytest.skip("requires Base mainnet fork (--network base:mainnet-fork:foundry)")


def test_fork_chain_id():
    assert chain.chain_id == 8453


def test_full_claim_flow_on_fork(admin, minter, zdao, zrec, staking, claim, alice):
    amount = 1000
    leaves = [leaf_hash(0, alice.address, amount, PRESALE)]
    claim.setMerkleRoot(merkle_root(leaves), sender=admin)
    proof = merkle_proof(leaves, 0)

    claim.claim(0, alice.address, amount, PRESALE, False, proof, sender=alice)

    assert zdao.balanceOf(alice.address) == amount * 10**8
    assert zdao.totalSupply() <= zdao.MAX_SUPPLY()  # invariant I-1