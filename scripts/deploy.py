"""Deploy ZDAO, ZREC, MockStaking and Claim; wire roles and root.

Usage:
    ape run deploy --network base:mainnet:node
"""
import click
from ape import accounts, chain, project


@click.command()
def cli():
    admin = accounts.load("deployer")

    zdao = admin.deploy(project.ZDAO, admin.address)
    zrec = admin.deploy(project.ZREC, admin.address)
    staking = admin.deploy(project.MockStaking)
    claim = admin.deploy(project.Claim, admin.address, zdao.address, zrec.address, chain.pending_timestamp)

    zdao.grantRole(zdao.MINTER_ROLE(), claim.address, sender=admin)
    zrec.grantRole(zrec.MINTER_ROLE(), claim.address, sender=admin)
    claim.setStaking(staking.address, sender=admin)

    click.echo(f"ZDAO:   {zdao.address}")
    click.echo(f"ZREC:   {zrec.address}")
    click.echo(f"Staking:{staking.address}")
    click.echo(f"Claim:  {claim.address}")
    click.echo(f"t0:     {claim.t0()}")
    click.echo("Set merkle root via claim.setMerkleRoot(...) before opening claims.")