// SPDX-License-Identifier: MIT
pragma solidity 0.8.38;

import {
    TimelockController
} from "@openzeppelin/contracts/governance/TimelockController.sol";

/// @notice Governance timelock (§8.3). Holds DEFAULT_ADMIN_ROLE of the core
///         contracts, so every administrative change is publicly queued first.
/// @dev Self-administered (no admin). `minDelay` is the global floor (48h for
///      parameters); longer per-operation delays of §8.3 (72h treasury, 7d
///      strategic/oracles, 14d upgrades) are not enforced per selector yet.
contract ZeroTimelock is TimelockController {
    constructor(
        uint256 minDelay,
        address[] memory proposers,
        address[] memory executors
    ) TimelockController(minDelay, proposers, executors, address(0)) {}
}
