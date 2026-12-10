// SPDX-License-Identifier: MIT
pragma solidity 0.8.38;

import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";

/// @notice ZERO REC (ZREC) — energy asset. 3 decimals. No max supply.
/// @dev Differentiated accounting by origin (§3.4). The minting role depends on
///      the origin, so a minter cannot falsify the published aggregates:
///      PRESALE / MERITS -> GENESIS_MINTER_ROLE (Claim), ENERGY -> ENERGY_MINTER_ROLE
///      (Energy Issuance). No minting role is granted at construction (§8.2).
contract ZREC is ERC20, AccessControl {
    bytes32 public constant GENESIS_MINTER_ROLE =
        keccak256("GENESIS_MINTER_ROLE");
    bytes32 public constant ENERGY_MINTER_ROLE =
        keccak256("ENERGY_MINTER_ROLE");

    enum Origin {
        PRESALE,
        MERITS,
        ENERGY
    }

    /// @dev Cumulative ZREC issued per origin (accounting only, not fungibility).
    mapping(Origin => uint256) public issued;

    event Minted(address indexed to, uint256 amount, Origin indexed origin);

    constructor(address admin) ERC20("ZERO REC", "ZREC") {
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
    }

    function decimals() public pure override returns (uint8) {
        return 3;
    }

    function mint(address to, uint256 amount, Origin origin) external {
        _checkRole(
            origin == Origin.ENERGY ? ENERGY_MINTER_ROLE : GENESIS_MINTER_ROLE
        );
        issued[origin] += amount;
        _mint(to, amount);
        emit Minted(to, amount, origin);
    }
}
