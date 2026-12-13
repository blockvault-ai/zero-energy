"""Deploy the core contracts and hand every administrative right to the timelock.

Usage:
    GOVERNANCE=0x.. COMMITTEE=0x.. ROOT_SETTER=0x.. \
    TREASURY=0x.. BURN_VAULT=0x.. DEV_FUND=0x.. \
    ape run deploy --network base:mainnet:node

Roles after deployment (§8.2):
    ZeroTimelock   proposer/executor = GOVERNANCE, self-administered, 48h floor
    ZDAO           admin = timelock; MINTER_ROLE = Claim; stakingMinter = Staking
    ZREC           admin = timelock; GENESIS_MINTER_ROLE = Claim
    Staking        admin + PARAMS_ROLE = timelock; PAUSER_ROLE = COMMITTEE; CLAIM_ROLE = Claim
    Claim          admin = timelock; ROOT_SETTER_ROLE = ROOT_SETTER (one shot)
The deployer ends with no role. Env vars default to the deployer (dev only).
"""
import os

import click
from ape import accounts, chain, project

MIN_DELAY = 48 * 3600  # §8.3, parameters within range


def deploy(deployer, governance, committee, root_setter, treasury, burn_vault, dev_fund, t0=None):
    """Deploy and wire everything. Returns a dict of contracts."""
    t0 = chain.pending_timestamp if t0 is None else t0
    sender = {"sender": deployer}

    timelock = deployer.deploy(project.ZeroTimelock, MIN_DELAY, [governance], [governance])
    zdao = deployer.deploy(project.ZDAO, deployer.address)
    zrec = deployer.deploy(project.ZREC, deployer.address)
    staking = deployer.deploy(
        project.Staking, deployer.address, zrec.address, zdao.address, t0, treasury, burn_vault, dev_fund
    )
    claim = deployer.deploy(project.Claim, timelock.address, root_setter, zdao.address, zrec.address, staking.address)

    # Minting permissions: contracts only.
    zdao.setStakingMinter(staking.address, **sender)
    zdao.grantRole(zdao.MINTER_ROLE(), claim.address, **sender)
    zrec.grantRole(zrec.GENESIS_MINTER_ROLE(), claim.address, **sender)
    staking.grantRole(staking.CLAIM_ROLE(), claim.address, **sender)

    # Operational roles.
    staking.grantRole(staking.PARAMS_ROLE(), timelock.address, **sender)
    staking.grantRole(staking.PAUSER_ROLE(), committee, **sender)
    staking.renounceRole(staking.PARAMS_ROLE(), deployer.address, **sender)
    staking.renounceRole(staking.PAUSER_ROLE(), deployer.address, **sender)

    # Hand admin to the timelock and drop the deployer.
    for c in (zdao, zrec, staking):
        admin_role = c.DEFAULT_ADMIN_ROLE()
        c.grantRole(admin_role, timelock.address, **sender)
        c.renounceRole(admin_role, deployer.address, **sender)

    return dict(timelock=timelock, zdao=zdao, zrec=zrec, staking=staking, claim=claim)


@click.command()
def cli():
    deployer = accounts.load("deployer")
    env = lambda k: os.environ.get(k, deployer.address)  # noqa: E731

    c = deploy(
        deployer,
        governance=env("GOVERNANCE"),
        committee=env("COMMITTEE"),
        root_setter=env("ROOT_SETTER"),
        treasury=env("TREASURY"),
        burn_vault=env("BURN_VAULT"),
        dev_fund=env("DEV_FUND"),
    )
    for name, contract in c.items():
        click.echo(f"{name:9} {contract.address}")
    click.echo(f"t0        {c['claim'].t0()}")
    click.echo("Next: ROOT_SETTER calls claim.setMerkleRoot(root) once.")