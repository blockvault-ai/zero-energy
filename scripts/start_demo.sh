#!/usr/bin/env bash
# Start the DEMO node: an Anvil fork of Base mainnet with its own chain id.
#
# Differences with start_fork.sh (tests):
#   - chain id 845300 (ape network base:demo:node): demo signatures are not
#     valid on Base mainnet (no replay).
#   - optional pinned fork block (FORK_BLOCK) for reproducible addresses.
#   - optional state file (STATE_FILE): dumped on exit and loaded on start.
set -euo pipefail

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8545}"
RPC="${BASE_RPC:-https://mainnet.base.org}"
CHAIN_ID="${CHAIN_ID:-845300}"

args=(
  --fork-url "$RPC"
  --chain-id "$CHAIN_ID"
  --host "$HOST"
  --port "$PORT"
  --mnemonic "test test test test test test test test test test test junk"
  --accounts 10
  --derivation-path "m/44'/60'/0'/0/"
  --balance 1000000
  --block-base-fee-per-gas 0
  --gas-price 0
  --optimism
  --no-rate-limit
)

[[ -n "${FORK_BLOCK:-}" ]] && args+=(--fork-block-number "$FORK_BLOCK")
[[ -n "${STATE_FILE:-}" ]] && args+=(--state "$STATE_FILE" --state-interval 60)

exec anvil "${args[@]}"
