"""Deploy a DEMO environment on the Anvil fork and write the frontend runtime config.

DEMO ONLY. Uses Anvil's public test mnemonic and Anvil cheat codes. Never run it
against Base mainnet: it refuses any chain id other than the demo one.

Usage (node started with scripts/start_demo.sh):
    ape run deploy_demo --network base:demo:node
    ape run deploy_demo --network base:demo:node --out /var/www/zero/zero.runtime.json \
        --public-rpc https://rpc.example.com --claimer 0xYourWallet --claimer 0xOther

What it does, on top of scripts/deploy.py (unchanged production wiring):
  1. deploy() with the deployer (test account 0) as GOVERNANCE, COMMITTEE and
     ROOT_SETTER; fee sinks are test accounts 7, 8 and 9.
  2. Faucet: grants ZREC ENERGY_MINTER_ROLE to the deployer by impersonating
     the timelock (anvil_impersonateAccount), skipping the 48 h delay.
  3. Genesis: builds the Merkle tree (Presale + Merits) for test accounts 1-5
     and every --claimer / DEMO_CLAIMERS address, and publishes the root.
  4. Seeds activity for test account 5 (claims + one FREE staking position).
     Accounts 1-4 keep their Genesis allocation unclaimed (account 1 is the
     one the frontend connects by default).
  5. Writes zero.runtime.json (network, addresses, proofs) for the frontend.
"""
import importlib.util
import json
import os
import time
from pathlib import Path

import click
from ape import accounts, chain
from ape.cli import ConnectedProviderCommand
from eth_utils import to_checksum_address

ROOT = Path(__file__).resolve().parent.parent


def _load(name, relpath):
    """Import a project file by path (`tests` clashes with site-packages)."""
    spec = importlib.util.spec_from_file_location(name, ROOT / relpath)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


deploy = _load("zero_deploy", "scripts/deploy.py").deploy
build_allocations = _load("zero_merkle", "tests/utils/merkle.py").build_allocations

DEMO_CHAIN_ID = 845300
PRESALE, MERITS = 0, 1

# Whole-token amounts (Claim scales by decimals).
PRESALE_AMOUNT = 10_000
MERITS_AMOUNT = 5_000
FAUCET_ZREC = 1_000  # minted to each seeded test account (ZREC units = x1e3)

# Real Base mainnet stablecoins, present in the fork.
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
USDT = "0xfde4C96c8593536E31F229EA8f37b2ADa2699bb2"


def rpc(method, params):
    return chain.provider.make_request(method, params)


def as_timelock(timelock, contract_call, *args):
    """Execute a call FROM the timelock via Anvil impersonation (demo shortcut)."""
    tl = timelock.address
    rpc("anvil_setBalance", [tl, hex(10**18)])
    rpc("anvil_impersonateAccount", [tl])
    try:
        data = contract_call.encode_input(*args)
        tx_hash = rpc("eth_sendTransaction", [{"from": tl, "to": contract_call.contract.address, "data": data.hex() if isinstance(data, bytes) else data}])
        receipt = chain.provider.web3.eth.wait_for_transaction_receipt(tx_hash)
        assert receipt["status"] == 1, f"timelock call reverted: {tx_hash}"
    finally:
        rpc("anvil_stopImpersonatingAccount", [tl])


def has_code(address):
    return len(chain.provider.get_code(address)) > 0


@click.command(cls=ConnectedProviderCommand)
@click.option("--out", default="deployments/demo.json", show_default=True, help="Runtime config path.")
@click.option("--public-rpc", envvar="PUBLIC_RPC_URL", default="http://127.0.0.1:8545", show_default=True)
@click.option("--claimer", "claimers", multiple=True, help="Extra wallet with a Genesis allocation.")
@click.option("--skip-if-deployed", is_flag=True, help="Exit if --out exists and its contracts are live.")
def cli(out, public_rpc, claimers, skip_if_deployed):
    if chain.chain_id != DEMO_CHAIN_ID:
        raise click.ClickException(f"demo only: chain id {chain.chain_id} != {DEMO_CHAIN_ID}")

    out_path = Path(out)
    if skip_if_deployed and out_path.exists():
        previous = json.loads(out_path.read_text())
        if has_code(previous["contracts"]["zdao"]):
            click.echo(f"already deployed ({out_path}), skipping")
            return

    test = accounts.test_accounts
    deployer = test[0]
    sender = {"sender": deployer}

    c = deploy(
        deployer,
        governance=deployer.address,
        committee=deployer.address,
        root_setter=deployer.address,
        treasury=test[7].address,
        burn_vault=test[8].address,
        dev_fund=test[9].address,
    )
    timelock, zdao, zrec, staking, claim = (c[k] for k in ("timelock", "zdao", "zrec", "staking", "claim"))
    deploy_block = chain.blocks.head.number

    # 2. Faucet minter (demo shortcut through the timelock).
    as_timelock(timelock, zrec.grantRole, zrec.ENERGY_MINTER_ROLE(), deployer.address)

    # 3. Genesis allocations.
    extra = [a for a in os.environ.get("DEMO_CLAIMERS", "").replace(" ", "").split(",") if a]
    wallets = [t.address for t in test[1:6]] + [to_checksum_address(a) for a in (*claimers, *extra)]
    wallets = list(dict.fromkeys(wallets))  # dedupe, keep order
    allocations = [(w, PRESALE_AMOUNT, PRESALE) for w in wallets] + [(w, MERITS_AMOUNT, MERITS) for w in wallets]
    root, proofs = build_allocations(allocations)
    claim.setMerkleRoot(root, **sender)

    # 4. Seed: faucet ZREC for test accounts, activity for account 5 (account 1
    #    is the frontend default and must show the Presale ZDAO/ZREC choice).
    for t in test[1:6]:
        zrec.mint(t.address, FAUCET_ZREC * 10**3, 2, **sender)  # Origin.ENERGY
    alice = test[5]
    claim.claim(PRESALE_AMOUNT, PRESALE, True, proofs[(alice.address, PRESALE)], sender=alice)
    claim.claim(MERITS_AMOUNT, MERITS, True, proofs[(alice.address, MERITS)], sender=alice)
    stake = 2_500 * 10**3
    zrec.approve(staking.address, stake, sender=alice)
    staking.deposit(stake, sender=alice)

    # 5. Runtime config for the frontend.
    claims = {}
    for (account, kind), proof in proofs.items():
        entry = claims.setdefault(account, {})
        entry["presale" if kind == PRESALE else "merits"] = {
            "amount": PRESALE_AMOUNT if kind == PRESALE else MERITS_AMOUNT,
            "proof": ["0x" + p.hex() for p in proof],
        }

    runtime = {
        "version": 1,
        "generatedAt": int(time.time()),
        "network": {
            "chainId": chain.chain_id,
            "name": "ZERO Demo · Base fork",
            "rpcUrl": public_rpc,
            "explorerUrl": None,
            "demo": True,
        },
        "contracts": {
            "zdao": zdao.address,
            "zrec": zrec.address,
            "staking": staking.address,
            "claim": claim.address,
            "timelock": timelock.address,
            "usdc": USDC,
            "usdt": USDT,
        },
        "deployBlock": deploy_block,
        "t0": claim.t0(),
        "merkleRoot": "0x" + root.hex(),
        "claims": claims,
        "faucet": {"address": deployer.address, "zrec": FAUCET_ZREC, "eth": 1},
        "demoAccounts": [t.address for t in test[1:6]],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(runtime, indent=2))

    for name, contract in c.items():
        click.echo(f"{name:9} {contract.address}")
    click.echo(f"claimers  {len(wallets)}")
    click.echo(f"runtime   {out_path}")
