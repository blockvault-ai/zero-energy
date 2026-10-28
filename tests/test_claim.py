import ape
import pytest
from ape import chain

from tests.utils.merkle import leaf_hash, merkle_proof, merkle_root

PRESALE = 0
MERITS = 1


def _set_root(claim, admin, leaves):
    claim.setMerkleRoot(merkle_root(leaves), sender=admin)


def test_presale_claim_zdao(claim, zdao, zrec, admin, alice):
    amount = 1000
    leaves = [leaf_hash(0, alice.address, amount, PRESALE)]
    _set_root(claim, admin, leaves)
    proof = merkle_proof(leaves, 0)

    claim.claim(0, alice.address, amount, PRESALE, False, proof, sender=alice)

    assert zdao.balanceOf(alice.address) == amount * 10**8
    assert zrec.balanceOf(alice.address) == 0


def test_presale_claim_zrec(claim, zdao, zrec, admin, alice):
    amount = 1000
    leaves = [leaf_hash(0, alice.address, amount, PRESALE)]
    _set_root(claim, admin, leaves)
    proof = merkle_proof(leaves, 0)

    claim.claim(0, alice.address, amount, PRESALE, True, proof, sender=alice)

    assert zrec.balanceOf(alice.address) == amount * 10**3
    assert zrec.issued(0) == amount * 10**3  # PRESALE origin
    assert zdao.balanceOf(alice.address) == 0


def test_merits_claim_zrec_auto_staking(claim, zrec, staking, admin, alice):
    amount = 500
    leaves = [leaf_hash(0, alice.address, amount, MERITS)]
    _set_root(claim, admin, leaves)
    proof = merkle_proof(leaves, 0)

    claim.claim(0, alice.address, amount, MERITS, True, proof, sender=alice)

    assert zrec.balanceOf(alice.address) == 0  # deposited, not held
    assert zrec.issued(1) == amount * 10**3  # MERITS origin
    assert staking.meritsDeposited(alice.address) == amount * 10**3


def test_merits_requires_zrec(claim, admin, alice):
    amount = 500
    leaves = [leaf_hash(0, alice.address, amount, MERITS)]
    _set_root(claim, admin, leaves)
    proof = merkle_proof(leaves, 0)

    with ape.reverts("Claim: merits must be ZREC"):
        claim.claim(0, alice.address, amount, MERITS, False, proof, sender=alice)


def test_double_claim_reverts(claim, zdao, admin, alice):
    amount = 1000
    leaves = [leaf_hash(0, alice.address, amount, PRESALE)]
    _set_root(claim, admin, leaves)
    proof = merkle_proof(leaves, 0)

    claim.claim(0, alice.address, amount, PRESALE, False, proof, sender=alice)
    with ape.reverts("Claim: already claimed"):
        claim.claim(0, alice.address, amount, PRESALE, False, proof, sender=alice)


def test_invalid_proof_reverts(claim, admin, alice, bob):
    amount = 1000
    leaves = [leaf_hash(0, alice.address, amount, PRESALE)]
    _set_root(claim, admin, leaves)
    proof = merkle_proof(leaves, 0)

    with ape.reverts("Claim: invalid proof"):
        claim.claim(0, bob.address, amount, PRESALE, False, proof, sender=bob)


def test_not_owner_reverts(claim, admin, alice, bob):
    amount = 1000
    leaves = [leaf_hash(0, alice.address, amount, PRESALE)]
    _set_root(claim, admin, leaves)
    proof = merkle_proof(leaves, 0)

    with ape.reverts("Claim: not owner of allocation"):
        claim.claim(0, alice.address, amount, PRESALE, False, proof, sender=bob)


def test_window_closed_reverts(claim, admin, alice):
    amount = 1000
    leaves = [leaf_hash(0, alice.address, amount, PRESALE)]
    _set_root(claim, admin, leaves)
    proof = merkle_proof(leaves, 0)

    chain.pending_timestamp += 180 * 24 * 60 * 60 + 1
    with ape.reverts("Claim: window closed"):
        claim.claim(0, alice.address, amount, PRESALE, False, proof, sender=alice)


def test_multi_leaf_tree(claim, zdao, admin, alice, bob):
    leaves = [
        leaf_hash(0, alice.address, 100, PRESALE),
        leaf_hash(1, bob.address, 200, PRESALE),
        leaf_hash(2, alice.address, 300, MERITS),
    ]
    _set_root(claim, admin, leaves)

    claim.claim(1, bob.address, 200, PRESALE, False, merkle_proof(leaves, 1), sender=bob)
    assert zdao.balanceOf(bob.address) == 200 * 10**8

    claim.claim(0, alice.address, 100, PRESALE, False, merkle_proof(leaves, 0), sender=alice)
    assert zdao.balanceOf(alice.address) == 100 * 10**8