// SPDX-License-Identifier: MIT
pragma solidity 0.8.38;

import {IStaking} from "../interfaces/IStaking.sol";

/// @notice Test double for the Official Staking System.
contract MockStaking is IStaking {
    mapping(address => uint256) public meritsDeposited;
    uint256 public immutable genesis;

    constructor(uint256 genesis_) {
        genesis = genesis_;
    }

    function depositMerits(address account, uint256 amount) external {
        meritsDeposited[account] += amount;
    }
}
