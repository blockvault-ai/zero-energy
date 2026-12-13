# ZERO Energy — Protocol contracts

Smart contracts of **ZERO Energy**, an energy DePIN on **Base**: certified renewable production becomes ZREC (1 ZREC = 1 MWh), and ZREC staking is rewarded in ZDAO, the governance token.

Built with [ApeWorX](https://github.com/ApeWorX/ape) (Python), Solidity `0.8.38` and OpenZeppelin Contracts `5.2.0`. The functional specification lives in [`docs/`](docs/) and is the reference for every rule implemented here.

## Repository layout

| Path | Content |
| --- | --- |
| [`contracts/`](contracts/) | Solidity sources: ZDAO, ZREC, Claim, Staking, timelock — **start here** |
| [`scripts/`](scripts/) | Deployment, Base-fork and demo-environment helpers |
| [`terraform/`](terraform/) | AWS demo environment: Anvil fork node + frontend hosting |
| [`tests/`](tests/) | Unit, integration, fork and audit test suites |
| [`audit/`](audit/) | Internal security review reports |
| [`docs/`](docs/) | Protocol Technical Specification (authoritative) |
| [`ape-config.yaml`](ape-config.yaml) | Compiler, dependencies, Base networks, Anvil fork |

## How the pieces fit

```mermaid
flowchart TB
    subgraph OffChain["Off-chain"]
        PS["Presale · TOKEN ZERO rights"]
        MR["Merits allocations"]
        MT["Merkle tree<br/>tests/utils/merkle.py"]
        PS --> MT
        MR --> MT
    end

    subgraph Base["Base"]
        CL[Claim]
        ZD["ZDAO · 1B cap<br/>500M staking reserve"]
        ZR["ZREC · energy asset"]
        ST[Staking]
        EI["Energy Issuance<br/>(not implemented)"]
    end

    MT -- "root (once)" --> CL
    CL -- "Presale → ZDAO" --> ZD
    CL -- "Presale / Merits → ZREC" --> ZR
    CL -- "Merits positions" --> ST
    ST -- "rewards" --> ZD
    EI -. "Energy ZREC" .-> ZR
```

All contracts are administered by `ZeroTimelock` (48 h public delay); no individual holds minting rights.

Lifecycle of a participant:

```mermaid
flowchart LR
    A["TGE · t0"] --> B["Claim window<br/>180 days"]
    B --> C{allocation}
    C -- Presale --> D["ZDAO or ZREC<br/>free"]
    C -- Merits --> E["ZREC in staking<br/>6-month cliff + 2%/month"]
    D -- "optional deposit" --> F["Staking position<br/>earns ZDAO: 100%, 50%, 25% … per year"]
    E --> F
    F --> G["withdraw: requested (0% fee)<br/>or immediate (2% fee)"]
```

Details, diagrams and invariant mapping: [`contracts/README.md`](contracts/README.md).

## Quick start

Requirements: Linux or macOS (WSL2 works), Python 3.10–3.13, [Foundry](https://book.getfoundry.sh/) for Anvil (fork tests only).

```bash
python3 -m venv .venv
.venv/bin/pip install "eth-ape[recommended-plugins]" hypothesis
.venv/bin/ape plugins install base
.venv/bin/ape pm install            # OpenZeppelin 5.2.0

.venv/bin/ape compile
.venv/bin/ape test                  # local suites
```

Base mainnet fork:

```bash
./scripts/start_fork.sh &
.venv/bin/ape test --network base:mainnet-fork:foundry
pkill -f "anvil --fork-url"
```

Deployment: see [`scripts/README.md`](scripts/README.md).

## Status

| Component | Spec | State |
| --- | --- | --- |
| ZDAO token, 500M reserve enforced on-chain | §2 | Implemented |
| ZREC token, accounting by origin | §3 | Implemented (no burn yet) |
| Genesis Claim | §5 | Implemented |
| Official Staking System | §6 | Implemented (annual ceiling as hard cap) |
| Governance timelock | §8.3 | Implemented (48 h floor) |
| Energy Issuance, Oracles, Proof of Energy | §4 | Pending |
| Energy Certification / Genesis Offset NFT | §3.6, §3.7 | Pending |
| DAO voting, Treasury multisig, ZDAO buy-and-burn | §2.6, §8, §10.3 | Pending |

Test status: 119 passed / 2 accepted-risk xfail on the Base fork; internal review in [`audit/AUDIT-01.md`](audit/AUDIT-01.md). An independent audit is required before production (§10.1).
