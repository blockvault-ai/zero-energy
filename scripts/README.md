# Scripts

| Script | Purpose |
| --- | --- |
| [`deploy.py`](deploy.py) | Deploy the core contracts and hand every admin right to the timelock |
| [`start_fork.sh`](start_fork.sh) | Start an Anvil fork of Base mainnet for `ape test` |
| [`start_demo.sh`](start_demo.sh) | Start the **demo** node: Anvil fork with its own chain id (845300) |
| [`deploy_demo.py`](deploy_demo.py) | Deploy + seed the demo and write the frontend runtime config |

## deploy.py

### Usage

```bash
.venv/bin/ape accounts import deployer          # once
GOVERNANCE=0x.. COMMITTEE=0x.. ROOT_SETTER=0x.. \
TREASURY=0x.. BURN_VAULT=0x.. DEV_FUND=0x.. \
.venv/bin/ape run deploy --network base:mainnet:node
```

| Variable | Receives |
| --- | --- |
| `GOVERNANCE` | Proposer and executor of `ZeroTimelock` (DAO multisig / voting contract) |
| `COMMITTEE` | `PAUSER_ROLE` on `Staking` (§8.4) |
| `ROOT_SETTER` | One-shot `ROOT_SETTER_ROLE` on `Claim` (publishes the Merkle root) |
| `TREASURY`, `BURN_VAULT`, `DEV_FUND` | Immediate-withdrawal fee recipients |

Any variable left unset defaults to the deployer address. **Development only**: in production every variable must be set.

The same logic is importable as `deploy(deployer, governance, committee, root_setter, treasury, burn_vault, dev_fund, t0=None)` and is exercised by `tests/audit/test_findings.py::test_aud03_deploy_leaves_no_individual_rights`.

### Sequence

```mermaid
sequenceDiagram
    participant Dp as Deployer
    participant T as ZeroTimelock
    participant D as ZDAO
    participant R as ZREC
    participant S as Staking
    participant C as Claim
    participant X as ZDAO · ZREC · Staking

    Dp->>T: deploy(48h, [GOVERNANCE], [GOVERNANCE])
    Dp->>D: deploy(admin = deployer)
    Dp->>R: deploy(admin = deployer)
    Dp->>S: deploy(deployer, ZREC, ZDAO, t0, fee sinks)
    Dp->>C: deploy(admin = timelock, ROOT_SETTER, ZDAO, ZREC, Staking)
    Note over C: t0 = Staking.genesis()

    Dp->>D: setStakingMinter(Staking)  (irreversible)
    Dp->>D: grantRole(MINTER_ROLE, Claim)
    Dp->>R: grantRole(GENESIS_MINTER_ROLE, Claim)
    Dp->>S: grantRole(CLAIM_ROLE, Claim)
    Dp->>S: grant PARAMS_ROLE → timelock, PAUSER_ROLE → COMMITTEE
    Dp->>S: renounce PARAMS_ROLE, PAUSER_ROLE

    loop each of ZDAO, ZREC, Staking
        Dp->>X: grantRole(DEFAULT_ADMIN_ROLE, timelock)
        Dp->>X: renounceRole(DEFAULT_ADMIN_ROLE, deployer)
    end
    Note over Dp: deployer holds no role
```

### Resulting roles

```mermaid
flowchart LR
    G[GOVERNANCE] -->|proposer · executor| T[ZeroTimelock]
    T -->|admin| D[ZDAO]
    T -->|admin| R[ZREC]
    T -->|admin · params| S[Staking]
    T -->|admin| C[Claim]
    K[COMMITTEE] -->|pauser| S
    O[ROOT_SETTER] -->|one-shot root| C
    C -->|MINTER_ROLE| D
    C -->|GENESIS_MINTER_ROLE| R
    C -->|CLAIM_ROLE| S
    S -->|stakingMinter| D
```

### After deployment

1. `ROOT_SETTER` calls `claim.setMerkleRoot(root)` once; the role is revoked automatically.
2. Publish the full allocation set so anyone can verify their leaf (§5.6).
3. When Energy Issuance exists: schedule `zrec.grantRole(ENERGY_MINTER_ROLE, energyIssuance)` through the timelock.

**About `t0`.** The CLI uses the deployment block time as the TGE (`t0`), so the Claim window opens immediately; claims still revert with `root not set` until step 1. To schedule a later TGE, call `deploy(..., t0=<timestamp>)` from a custom script.

## Demo environment: start_demo.sh + deploy_demo.py

A disposable environment for the frontend. Locally:

```bash
./scripts/start_demo.sh &                                   # chain 845300 on 127.0.0.1:8545
.venv/bin/ape run deploy_demo --network base:demo:node \
  --out deployments/demo.json --claimer 0xYourWallet
cp deployments/demo.json ../../ZERO-Energy-Frontend-Ultima/public/zero.runtime.json
```

On AWS the same two steps run as systemd units (see [`../terraform/README.md`](../terraform/README.md)).

**Own chain id.** `start_demo.sh` forks Base with chain id `845300` (Ape network `base:demo:node`, declared in `ape-config.yaml`), so a transaction signed against the demo is invalid on Base mainnet. Tests keep using `start_fork.sh` (8453).

`deploy_demo.py` refuses any other chain id and, on top of the unchanged `deploy()`:

| Step | Detail |
| --- | --- |
| Roles | Deployer (test account 0) is GOVERNANCE, COMMITTEE and ROOT_SETTER; fee sinks are accounts 7-9 |
| Faucet | `ENERGY_MINTER_ROLE` on ZREC for the deployer, granted **as the timelock** via `anvil_impersonateAccount` (skips the 48 h delay) |
| Genesis | Merkle tree for accounts 1-5 plus `--claimer` / `DEMO_CLAIMERS`: Presale 10 000 + Merits 5 000 each; root published |
| Seed | 1 000 ZREC to accounts 1-5; account 5 claims both branches and stakes 2 500 ZREC. Accounts 1-4 keep their allocation unclaimed |
| Output | `zero.runtime.json`: network, addresses, deploy block, `t0`, proofs per wallet, faucet |

`--skip-if-deployed` makes it idempotent: it exits if the output file exists and its ZDAO address has code (state reloaded with `STATE_FILE`).

| `start_demo.sh` variable | Default |
| --- | --- |
| `BASE_RPC` | `https://mainnet.base.org` |
| `HOST` / `PORT` | `127.0.0.1` / `8545` |
| `CHAIN_ID` | `845300` |
| `FORK_BLOCK` | latest |
| `STATE_FILE` | none (state lost on exit) |

## start_fork.sh

Starts Anvil on `127.0.0.1:8545` forking Base mainnet, with the flags Ape's foundry provider would use: Ape's test mnemonic and 10 funded accounts, zero gas price, step tracing and `--optimism` (Base is an OP Stack chain).

```bash
./scripts/start_fork.sh &                                   # BASE_RPC and PORT are optional
.venv/bin/ape test --network base:mainnet-fork:foundry
pkill -f "anvil --fork-url"
```

| Variable | Default |
| --- | --- |
| `BASE_RPC` | `https://mainnet.base.org` |
| `PORT` | `8545` |

**Why a manual start.** On WSL2, a TCP connection to a closed localhost port times out instead of being refused. Ape probes the port before launching Anvil and hangs for the 300 s fork timeout. [`ape-config.yaml`](../ape-config.yaml) therefore sets `foundry.manage_process: false` and connects to this already-running node.

```mermaid
flowchart LR
    A[start_fork.sh] -->|"anvil --fork-url BASE_RPC --chain-id 8453"| N["Anvil<br/>127.0.0.1:8545"]
    N -->|state on demand| B[Base mainnet RPC]
    T["ape test --network<br/>base:mainnet-fork:foundry"] -->|"manage_process: false"| N
```
