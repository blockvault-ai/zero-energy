import ape
import pytest


def test_decimals(zrec):
    assert zrec.decimals() == 3


def test_name_symbol(zrec):
    assert zrec.name() == "ZERO REC"
    assert zrec.symbol() == "ZREC"


def test_mint_presale(zrec, minter, alice):
    zrec.mint(alice.address, 1000, 0, sender=minter)  # Origin.PRESALE
    assert zrec.balanceOf(alice.address) == 1000
    assert zrec.issued(0) == 1000


def test_mint_merits(zrec, minter, alice):
    zrec.mint(alice.address, 500, 1, sender=minter)  # Origin.MERITS
    assert zrec.issued(1) == 500


def test_mint_energy(zrec, minter, alice):
    zrec.mint(alice.address, 250, 2, sender=minter)  # Origin.ENERGY
    assert zrec.issued(2) == 250


def test_accounting_accumulates(zrec, minter, alice):
    zrec.mint(alice.address, 100, 0, sender=minter)
    zrec.mint(alice.address, 200, 0, sender=minter)
    assert zrec.issued(0) == 300


def test_mint_reverts_for_non_minter(zrec, alice):
    with ape.reverts():
        zrec.mint(alice.address, 1, 0, sender=alice)


def test_admin_has_no_minting_rights(zrec, admin):
    assert not zrec.hasRole(zrec.GENESIS_MINTER_ROLE(), admin.address)
    assert not zrec.hasRole(zrec.ENERGY_MINTER_ROLE(), admin.address)


def test_genesis_minter_cannot_mint_energy(zrec, admin, bob):
    """§3.4: a Genesis minter cannot inflate the Energy aggregate."""
    zrec.grantRole(zrec.GENESIS_MINTER_ROLE(), bob.address, sender=admin)
    zrec.mint(bob.address, 1, 0, sender=bob)  # PRESALE ok
    with ape.reverts():
        zrec.mint(bob.address, 1, 2, sender=bob)  # ENERGY


def test_energy_minter_cannot_mint_genesis(zrec, admin, bob):
    zrec.grantRole(zrec.ENERGY_MINTER_ROLE(), bob.address, sender=admin)
    zrec.mint(bob.address, 1, 2, sender=bob)
    with ape.reverts():
        zrec.mint(bob.address, 1, 1, sender=bob)  # MERITS


def test_mint_event(zrec, minter, alice):
    receipt = zrec.mint(alice.address, 1000, 0, sender=minter)
    logs = list(receipt.decode_logs(zrec.Minted))
    assert len(logs) == 1
    assert logs[0].to == alice.address
    assert logs[0].amount == 1000
    assert logs[0].origin == 0