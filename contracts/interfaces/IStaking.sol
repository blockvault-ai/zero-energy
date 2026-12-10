// SPDX-License-Identifier: MIT
pragma solidity 0.8.38;

/// @notice Minimal staking interface used by Claim for the Merits branch.
/// The full Official Staking System is implemented separately.
interface IStaking {
    /// @notice Register a Merits position for `account` with `amount` ZREC
    /// already minted to this contract. Applies the special withdrawal schedule.
    function depositMerits(address account, uint256 amount) external;

    /// @notice TGE reference date (t0). Claim derives its window from it.
    function genesis() external view returns (uint256);
}
