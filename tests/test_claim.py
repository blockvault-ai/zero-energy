import ape
import pytest
from ape import chain

from tests.utils.merkle import build_allocations, leaf_hash, merkle_proof, merkle_root

PRESALE = 0
MERITS = 1


def _single(claim, admin, account, amount, kind):
    leaves = [leaf_hash(account.address, amount, kind)]
    claim.setMerkleRoot(merkle_root(leaves), sender=admin)
    return merkle_proof(leaves, 0)


def test_presale_claim_zdao(claim, zdao, zrec, admin, alice):
    proof = _single(claim, admin, alice, 1000, PRESALE)
    claim.claim(1000, PRESALE, False, proof, sender=alice)

    assert zdao.balanceOf(alice.address) == 1000 * 10**8
    assert zrec.balanceOf(alice.address) == 0
    assert claim.claimed(alice.address, PRESALE)


def test_presale_claim_zrec(claim, zdao, zrec, admin, alice):
    proof = _single(claim, admin, alice, 1000, PRESALE)
    claim.claim(1000, PRESALE, True, proof, sender=alice)

    assert zrec.balanceOf(alice.address) == 1000 * 10**3
    assert zrec.issued(0) == 1000 * 10**3  # PRESALE origin
    assert zdao.balanceOf(alice.address) == 0


def test_merits_claim_zrec_auto_staking(claim, zrec, mock_staking, admin, alice):
    proof = _single(claim, admin, alice, 500, MERITS)
    claim.claim(500, MERITS, True, proof, sender=alice)

    assert zrec.balanceOf(alice.address) == 0  # deposited, not held
    assert zrec.issued(1) == 500 * 10**3  # MERITS origin
    assert mock_staking.meritsDeposited(alice.address) == 500 * 10**3


def test_merits_requires_zrec(claim, admin, alice):
    proof = _single(claim, admin, alice, 500, MERITS)
    with ape.reverts("Claim: merits must be ZREC"):
        claim.claim(500, MERITS, False, proof, sender=alice)


def test_double_claim_reverts(claim, admin, alice):
    proof = _single(claim, admin, alice, 1000, PRESALE)
    claim.claim(1000, PRESALE, False, proof, sender=alice)
    with ape.reverts("Claim: already claimed"):
        claim.claim(1000, PRESALE, False, proof, sender=alice)


def test_cannot_use_someone_elses_proof(claim, admin, alice, bob):
    proof = _single(claim, admin, alice, 1000, PRESALE)
    with ape.reverts("Claim: invalid proof"):
        claim.claim(1000, PRESALE, False, proof, sender=bob)


def test_wrong_amount_reverts(claim, admin, alice):
    proof = _single(claim, admin, alice, 1000, PRESALE)
    with ape.reverts("Claim: invalid proof"):
        claim.claim(1001, PRESALE, False, proof, sender=alice)


def test_claim_before_root_reverts(claim, alice):
    with ape.reverts("Claim: root not set"):
        claim.claim(1, PRESALE, False, [], sender=alice)


def test_window_closed_reverts(claim, admin, alice):
    proof = _single(claim, admin, alice, 1000, PRESALE)
    chain.pending_timestamp = claim.t0() + 180 * 24 * 60 * 60 + 1
    with ape.reverts("Claim: window closed"):
        claim.claim(1000, PRESALE, False, proof, sender=alice)


def test_t0_comes_from_staking(claim, mock_staking):
    assert claim.t0() == mock_staking.genesis()
    assert claim.staking() == mock_staking.address


def test_multi_leaf_odd_tree(claim, zdao, mock_staking, admin, alice, bob, accounts):
    """Every leaf of an odd tree is claimable, including the unpaired one."""
    carol = accounts[7]
    allocations = [
        (alice.address, 100, PRESALE),
        (bob.address, 200, PRESALE),
        (alice.address, 300, MERITS),
        (carol.address, 400, PRESALE),
        (bob.address, 50, MERITS),
    ]
    root, proofs = build_allocations(allocations)
    claim.setMerkleRoot(root, sender=admin)

    for account, amount, kind in allocations:
        user = next(u for u in (alice, bob, carol) if u.address == account)
        claim.claim(amount, kind, kind == MERITS, proofs[(account, kind)], sender=user)

    assert zdao.balanceOf(carol.address) == 400 * 10**8
    assert mock_staking.meritsDeposited(bob.address) == 50 * 10**3


def test_duplicate_allocation_rejected_offchain(alice):
    with pytest.raises(ValueError):
        build_allocations([(alice.address, 1, PRESALE), (alice.address, 2, PRESALE)])


# ─── root governance (AUD-01, AUD-02) ─────────────────────────────────────


def test_root_set_once(claim, admin):
    claim.setMerkleRoot(b"\x01" * 32, sender=admin)
    with ape.reverts():
        claim.setMerkleRoot(b"\x02" * 32, sender=admin)
    assert not claim.hasRole(claim.ROOT_SETTER_ROLE(), admin.address)


def test_root_setter_cannot_update(project, admin, alice, zdao, zrec, mock_staking):
    c = admin.deploy(project.Claim, admin.address, alice.address, zdao.address, zrec.address, mock_staking.address)
    c.setMerkleRoot(b"\x01" * 32, sender=alice)
    with ape.reverts():
        c.updateMerkleRoot(b"\x02" * 32, sender=alice)


def test_governance_update_emits_and_keeps_consumption(claim, zdao, admin, alice, bob):
    """A root update cannot re-enable a consumed allocation (I-5)."""
    proof = _single(claim, admin, alice, 1000, PRESALE)
    claim.claim(1000, PRESALE, False, proof, sender=alice)

    root2, proofs2 = build_allocations([(bob.address, 5, PRESALE), (alice.address, 1000, PRESALE)])
    receipt = claim.updateMerkleRoot(root2, sender=admin)
    assert len(list(receipt.decode_logs(claim.MerkleRootUpdated))) == 1

    with ape.reverts("Claim: already claimed"):
        claim.claim(1000, PRESALE, False, proofs2[(alice.address, PRESALE)], sender=alice)
    assert zdao.balanceOf(alice.address) == 1000 * 10**8