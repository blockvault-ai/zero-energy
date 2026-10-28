#!/usr/bin/env bash
# Start an Anvil fork of Base mainnet for Ape tests.
# Ape connects to it (manage_process: false in ape-config.yaml).
set -euo pipefail

PORT="${PORT:-8545}"
RPC="${BASE_RPC:-https://mainnet.base.org}"

exec anvil \
  --fork-url "$RPC" \
  --chain-id 8453 \
  --port "$PORT" \
  --mnemonic "test test test test test test test test test test test junk" \
  --accounts 10 \
  --derivation-path "m/44'/60'/0'/0/" \
  --balance 1000000 \
  --steps-tracing \
  --block-base-fee-per-gas 0 \
  --gas-price 0 \
  --optimism