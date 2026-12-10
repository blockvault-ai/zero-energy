// SPDX-License-Identifier: MIT
pragma solidity 0.8.38;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {
    ReentrancyGuard
} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {
    SafeERC20
} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {ZDAO} from "./ZDAO.sol";
import {IStaking} from "./interfaces/IStaking.sol";

/// @notice Official Staking System (§6). ZREC is deposited, ZDAO is received.
/// @dev
///  - Reward (§6.2, I-11): linear in time, annual rate 100% / 2^(n-1).
///    1 ZREC (1e3 units) staked for one full year accrues 1 ZDAO (1e8 units).
///  - Issuance limits (§6.3, I-3, I-4): 500M reserve (`stakingMinted`, also
///    enforced by ZDAO.mintStakingReward) and a halving annual ceiling (250M,
///    125M, ...). Applied as a HARD CAP at mint time: rewards above the year's
///    remaining ceiling stay owed to the position and can be minted later
///    against a following year's ceiling. Accepted risk: first-come-first-served
///    within a year and owed may exceed the reserve (AUDIT-01 AUD-06, AUD-10).
///  - Positions (§6.4): FREE (voluntary) or MERITS (created by Claim; 6-month
///    cliff + 2% monthly over 50 months, measured from the position start).
///  - Withdrawal (§6.6): requested (wait + execution window, 0% fee) or
///    immediate (fee on principal, rounded up, split among destinations).
///    A requested amount is reserved and stops earning at request time.
///  - Pause (§8.4): Committee pause up to 72h, then a cooldown before it can
///    pause again; only the DAO (admin) extends. Merits registration is never paused.
contract Staking is IStaking, AccessControl, ReentrancyGuard {
    using SafeERC20 for IERC20;

    // ─── Roles ───────────────────────────────────────────────────────────
    bytes32 public constant CLAIM_ROLE = keccak256("CLAIM_ROLE");
    bytes32 public constant PARAMS_ROLE = keccak256("PARAMS_ROLE");
    bytes32 public constant PAUSER_ROLE = keccak256("PAUSER_ROLE");

    // ─── Time ────────────────────────────────────────────────────────────
    uint256 public constant YEAR = 365 days;
    /// @dev Average calendar month: 365 days / 12 = 2,628,000 s.
    uint256 public constant MONTH = YEAR / 12;
    uint256 public constant MERITS_CLIFF = 6 * MONTH;
    uint256 public constant MERITS_TRANCHES = 50; // 2% each
    /// @dev Beyond this age the remaining accrual (< 2^-63 of principal) is ignored.
    uint256 public constant MAX_ACCRUAL_YEARS = 64;

    // ─── Units ───────────────────────────────────────────────────────────
    /// @dev ZREC has 3 decimals, ZDAO has 8: 1 ZREC unit -> 1e5 ZDAO units at 100%.
    uint256 public constant DECIMALS_FACTOR = 1e5;
    uint256 public constant STAKING_RESERVE = 500_000_000 * 1e8;
    uint256 public constant YEAR1_CEILING = 250_000_000 * 1e8;

    // ─── Parameter bounds (§11.2) ────────────────────────────────────────
    uint256 public constant BPS = 10_000;
    uint256 public constant MIN_FEE_BPS = 50; // 0.50%
    uint256 public constant MAX_FEE_BPS = 500; // 5.00%
    uint256 public constant MIN_WAIT = 1 days;
    uint256 public constant MAX_WAIT = 30 days;
    uint256 public constant MIN_WINDOW = 1 days;
    uint256 public constant MAX_WINDOW = 7 days;
    uint256 public constant MAX_PAUSE = 72 hours; // §8.4
    /// @dev Minimum gap between the end of a pause and the next Committee pause.
    uint256 public constant PAUSE_COOLDOWN = 7 days;

    enum Kind {
        FREE,
        MERITS
    }

    struct Position {
        address owner;
        Kind kind;
        uint64 start; // age reference (accrual and Merits vesting)
        uint64 lastUpdate; // last reward settlement
        uint256 amount; // current principal (ZREC units)
        uint256 initialAmount; // principal at creation (Merits vesting base)
        uint256 withdrawn; // principal withdrawn so far
        uint256 requested; // principal reserved by the active request (not earning)
        uint256 owed; // accrued ZDAO not yet minted
        uint256 claimed; // ZDAO minted to the owner
    }

    struct WithdrawalRequest {
        uint256 amount;
        uint64 executableAt;
        uint64 expiresAt;
    }

    // ─── Immutable wiring ────────────────────────────────────────────────
    IERC20 public immutable zrec;
    ZDAO public immutable zdao;
    /// @dev Start of staking year 0 for the annual ceiling (TGE, t0).
    uint256 public immutable genesis;

    // ─── State ───────────────────────────────────────────────────────────
    uint256 public nextPositionId = 1;
    mapping(uint256 => Position) public positions;
    mapping(uint256 => WithdrawalRequest) public withdrawalRequests;
    mapping(address => uint256[]) private _positionsOf;

    /// @dev Principal in custody (earning + reserved by withdrawal requests).
    uint256 public totalStaked;
    uint256 public totalMeritsStaked;

    /// @dev Cumulative ZDAO minted by staking. Only grows (burn does not rewind it).
    uint256 public stakingMinted;
    /// @dev ZDAO minted per staking year (0-based) against the halving ceiling.
    mapping(uint256 => uint256) public yearMinted;

    // Withdrawal parameters
    uint256 public immediateFeeBps = 200; // 2%
    uint256 public withdrawalWait = 14 days;
    uint256 public withdrawalWindow = 3 days;

    // Fee split (bps) and recipients
    uint256 public treasuryBps = 4_000;
    uint256 public burnBps = 4_000;
    uint256 public devBps = 2_000;
    uint256 public lpBps = 0;
    address public treasury;
    address public burnVault; // accumulates the ZDAO acquisition-and-burn share (§2.6)
    address public devFund;
    address public lpRecipient;

    uint256 public pausedUntil;

    // ─── Events ──────────────────────────────────────────────────────────
    event Deposited(
        uint256 indexed id,
        address indexed owner,
        Kind kind,
        uint256 amount
    );
    event RewardsClaimed(
        uint256 indexed id,
        address indexed owner,
        uint256 amount
    );
    event WithdrawalRequested(
        uint256 indexed id,
        uint256 amount,
        uint256 executableAt,
        uint256 expiresAt
    );
    event WithdrawalCancelled(uint256 indexed id);
    event Withdrawn(
        uint256 indexed id,
        address indexed owner,
        uint256 amount,
        uint256 fee,
        bool immediate
    );
    event FeeDistributed(
        uint256 treasuryAmount,
        uint256 burnAmount,
        uint256 devAmount,
        uint256 lpAmount
    );
    event ImmediateFeeSet(uint256 bps);
    event FeeSplitSet(
        uint256 treasuryBps,
        uint256 burnBps,
        uint256 devBps,
        uint256 lpBps
    );
    event FeeRecipientsSet(
        address treasury,
        address burnVault,
        address devFund,
        address lpRecipient
    );
    event WithdrawalTimingSet(uint256 wait, uint256 window);
    event Paused(uint256 until);
    event Unpaused();

    modifier whenNotPaused() {
        require(block.timestamp >= pausedUntil, "Staking: paused");
        _;
    }

    constructor(
        address admin,
        IERC20 zrec_,
        ZDAO zdao_,
        uint256 genesis_,
        address treasury_,
        address burnVault_,
        address devFund_
    ) {
        require(
            treasury_ != address(0) &&
                burnVault_ != address(0) &&
                devFund_ != address(0),
            "Staking: zero recipient"
        );
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(PARAMS_ROLE, admin);
        _grantRole(PAUSER_ROLE, admin);
        zrec = zrec_;
        zdao = zdao_;
        genesis = genesis_;
        treasury = treasury_;
        burnVault = burnVault_;
        devFund = devFund_;
    }

    // ═══ Deposits ═══════════════════════════════════════════════════════

    /// @notice Voluntary deposit: creates a FREE position.
    function deposit(
        uint256 amount
    ) external nonReentrant whenNotPaused returns (uint256 id) {
        require(amount > 0, "Staking: zero amount");
        zrec.safeTransferFrom(msg.sender, address(this), amount);
        id = _createPosition(msg.sender, Kind.FREE, amount);
    }

    /// @inheritdoc IStaking
    /// @dev Called by Claim after minting `amount` ZREC to this contract.
    ///      Not pausable: a pause must not block Merits claims inside the
    ///      fixed Claim window (AUD-08). It only records a locked position.
    function depositMerits(
        address account,
        uint256 amount
    ) external onlyRole(CLAIM_ROLE) nonReentrant {
        require(account != address(0), "Staking: zero account");
        require(amount > 0, "Staking: zero amount");
        require(
            zrec.balanceOf(address(this)) >= totalStaked + amount,
            "Staking: unfunded merits"
        );
        _createPosition(account, Kind.MERITS, amount);
    }

    function _createPosition(
        address owner,
        Kind kind,
        uint256 amount
    ) internal returns (uint256 id) {
        id = nextPositionId++;
        positions[id] = Position({
            owner: owner,
            kind: kind,
            start: uint64(block.timestamp),
            lastUpdate: uint64(block.timestamp),
            amount: amount,
            initialAmount: amount,
            withdrawn: 0,
            requested: 0,
            owed: 0,
            claimed: 0
        });
        _positionsOf[owner].push(id);
        totalStaked += amount;
        if (kind == Kind.MERITS) totalMeritsStaked += amount;
        emit Deposited(id, owner, kind, amount);
    }

    // ═══ Rewards ════════════════════════════════════════════════════════

    /// @notice Cumulative reward (ZDAO units) for `amount` ZREC units staked `elapsed` seconds.
    /// reward = amount · Σ_n r_n · t_n / YEAR, with r_n = 1 / 2^(n-1).
    /// Closed form with k full years and remainder rem:
    ///   Σ = ((2^(k+1) - 2) · YEAR + rem) / (YEAR · 2^k)
    function rewardFor(
        uint256 amount,
        uint256 elapsed
    ) public pure returns (uint256) {
        uint256 k = elapsed / YEAR;
        uint256 rem = elapsed % YEAR;
        if (k >= MAX_ACCRUAL_YEARS) {
            k = MAX_ACCRUAL_YEARS;
            rem = 0;
        }
        uint256 pow = 1 << k;
        uint256 num = ((pow << 1) - 2) * YEAR + rem;
        return Math.mulDiv(amount * DECIMALS_FACTOR, num, YEAR * pow);
    }

    /// @notice Accrued and not yet minted ZDAO for a position.
    function pendingRewards(uint256 id) public view returns (uint256) {
        Position storage p = positions[id];
        return p.owed + _accruedSinceUpdate(p);
    }

    /// @notice Claim rewards of several positions owned by the caller.
    /// @dev Mints at most the current minting capacity; the rest stays owed.
    function claimRewards(
        uint256[] calldata ids
    ) external nonReentrant whenNotPaused returns (uint256 total) {
        uint256 cap = mintingCapacity();
        for (uint256 i = 0; i < ids.length; i++) {
            Position storage p = positions[ids[i]];
            require(p.owner == msg.sender, "Staking: not owner");
            _settle(p);
            uint256 m = Math.min(p.owed, cap);
            if (m == 0) continue;
            p.owed -= m;
            p.claimed += m;
            cap -= m;
            total += m;
            emit RewardsClaimed(ids[i], msg.sender, m);
        }
        _mintRewards(msg.sender, total);
    }

    /// @notice ZDAO that can be minted right now: min(year ceiling left, reserve left, MAX_SUPPLY left).
    function mintingCapacity() public view returns (uint256) {
        uint256 y = currentYear();
        uint256 ceiling = yearCeiling(y);
        uint256 yearLeft = ceiling > yearMinted[y]
            ? ceiling - yearMinted[y]
            : 0;
        uint256 reserveLeft = STAKING_RESERVE - stakingMinted;
        uint256 supplyLeft = zdao.MAX_SUPPLY() - zdao.totalSupply();
        return Math.min(yearLeft, Math.min(reserveLeft, supplyLeft));
    }

    /// @notice Staking year (0-based) counted from `genesis`.
    function currentYear() public view returns (uint256) {
        return
            block.timestamp < genesis ? 0 : (block.timestamp - genesis) / YEAR;
    }

    /// @notice Issuance ceiling of staking year `y` (0-based): 250M >> y (I-4).
    function yearCeiling(uint256 y) public pure returns (uint256) {
        return y >= 256 ? 0 : YEAR1_CEILING >> y;
    }

    function pendingStakingReserve() external view returns (uint256) {
        return STAKING_RESERVE - stakingMinted;
    }

    function _accruedSinceUpdate(
        Position storage p
    ) internal view returns (uint256) {
        if (p.amount == 0) return 0;
        uint256 from = p.lastUpdate - p.start;
        uint256 to = block.timestamp - p.start;
        return rewardFor(p.amount, to) - rewardFor(p.amount, from);
    }

    function _settle(Position storage p) internal {
        p.owed += _accruedSinceUpdate(p);
        p.lastUpdate = uint64(block.timestamp);
    }

    function _mintRewards(address to, uint256 amount) internal {
        if (amount == 0) return;
        uint256 y = currentYear();
        yearMinted[y] += amount;
        stakingMinted += amount;
        require(
            yearMinted[y] <= yearCeiling(y),
            "Staking: year ceiling exceeded"
        ); // I-4
        require(stakingMinted <= STAKING_RESERVE, "Staking: reserve exceeded"); // I-3
        zdao.mintStakingReward(to, amount);
    }

    // ═══ Withdrawals ════════════════════════════════════════════════════

    /// @notice Principal that can be withdrawn or requested now.
    ///         FREE: earning principal. MERITS: vested minus withdrawn minus reserved.
    function withdrawable(uint256 id) public view returns (uint256) {
        Position storage p = positions[id];
        if (p.kind == Kind.FREE) return p.amount;
        uint256 vested = vestedAmount(id);
        uint256 used = p.withdrawn + p.requested;
        return vested > used ? vested - used : 0;
    }

    /// @notice Merits vesting (§5.5): 0 until the 6-month cliff, then 2% of the
    ///         initial allocation per completed month, 100% after 56 months.
    function vestedAmount(uint256 id) public view returns (uint256) {
        Position storage p = positions[id];
        if (p.kind == Kind.FREE) return p.initialAmount;
        uint256 elapsed = block.timestamp - p.start;
        if (elapsed < MERITS_CLIFF) return 0;
        uint256 tranches = (elapsed - MERITS_CLIFF) / MONTH;
        if (tranches >= MERITS_TRANCHES) return p.initialAmount;
        return (p.initialAmount * tranches) / MERITS_TRANCHES;
    }

    /// @notice Reserve `amount` for a fee-free withdrawal after the waiting period.
    /// @dev The reserved amount stops earning now (AUD-07). One request per position.
    function requestWithdrawal(
        uint256 id,
        uint256 amount
    ) external whenNotPaused {
        Position storage p = positions[id];
        require(p.owner == msg.sender, "Staking: not owner");
        require(p.requested == 0, "Staking: request pending");
        require(
            amount > 0 && amount <= withdrawable(id),
            "Staking: amount not withdrawable"
        );
        _settle(p);
        p.amount -= amount;
        p.requested = amount;
        uint256 executableAt = block.timestamp + withdrawalWait;
        uint256 expiresAt = executableAt + withdrawalWindow;
        withdrawalRequests[id] = WithdrawalRequest(
            amount,
            uint64(executableAt),
            uint64(expiresAt)
        );
        emit WithdrawalRequested(id, amount, executableAt, expiresAt);
    }

    /// @notice Cancel a request (also the way to recover an expired one).
    ///         The reserved amount returns to the earning principal.
    function cancelWithdrawal(uint256 id) external {
        Position storage p = positions[id];
        require(p.owner == msg.sender, "Staking: not owner");
        uint256 amount = p.requested;
        require(amount > 0, "Staking: no request");
        delete withdrawalRequests[id];
        _settle(p);
        p.requested = 0;
        p.amount += amount;
        emit WithdrawalCancelled(id);
    }

    /// @notice Execute a requested withdrawal inside its window. No fee.
    function executeWithdrawal(uint256 id) external nonReentrant whenNotPaused {
        Position storage p = positions[id];
        require(p.owner == msg.sender, "Staking: not owner");
        WithdrawalRequest memory r = withdrawalRequests[id];
        require(r.amount > 0, "Staking: no request");
        require(block.timestamp >= r.executableAt, "Staking: wait not elapsed");
        require(block.timestamp <= r.expiresAt, "Staking: request expired");
        delete withdrawalRequests[id];
        p.requested = 0;
        _payout(id, p, r.amount, 0, false);
    }

    /// @notice Immediate withdrawal with fee on the principal withdrawn.
    function withdrawImmediate(
        uint256 id,
        uint256 amount
    ) external nonReentrant whenNotPaused {
        Position storage p = positions[id];
        require(p.owner == msg.sender, "Staking: not owner");
        require(
            amount > 0 && amount <= withdrawable(id),
            "Staking: amount not withdrawable"
        );
        // Rounded up so splitting a withdrawal cannot skip the fee (AUD-05).
        uint256 fee = Math.mulDiv(
            amount,
            immediateFeeBps,
            BPS,
            Math.Rounding.Ceil
        );
        _settle(p); // accrue with the old principal before reducing it
        p.amount -= amount;
        _payout(id, p, amount, fee, true);
    }

    /// @dev `amount` must already be out of the earning principal.
    function _payout(
        uint256 id,
        Position storage p,
        uint256 amount,
        uint256 fee,
        bool immediate
    ) internal {
        p.withdrawn += amount;
        totalStaked -= amount;
        if (p.kind == Kind.MERITS) totalMeritsStaked -= amount;

        zrec.safeTransfer(p.owner, amount - fee);
        _distributeFee(fee);
        emit Withdrawn(id, p.owner, amount, fee, immediate);
    }

    function _distributeFee(uint256 fee) internal {
        if (fee == 0) return;
        uint256 b = (fee * burnBps) / BPS;
        uint256 d = (fee * devBps) / BPS;
        uint256 l = (fee * lpBps) / BPS;
        uint256 t = fee - b - d - l; // treasury takes the rounding dust
        if (t > 0) zrec.safeTransfer(treasury, t);
        if (b > 0) zrec.safeTransfer(burnVault, b);
        if (d > 0) zrec.safeTransfer(devFund, d);
        if (l > 0) zrec.safeTransfer(lpRecipient, l);
        emit FeeDistributed(t, b, d, l);
    }

    // ═══ Views ══════════════════════════════════════════════════════════

    function positionsOf(
        address owner
    ) external view returns (uint256[] memory) {
        return _positionsOf[owner];
    }

    // ═══ Governance parameters (§11.2) ══════════════════════════════════

    function setImmediateFee(uint256 bps) external onlyRole(PARAMS_ROLE) {
        require(
            bps >= MIN_FEE_BPS && bps <= MAX_FEE_BPS,
            "Staking: fee out of range"
        );
        immediateFeeBps = bps;
        emit ImmediateFeeSet(bps);
    }

    function setFeeSplit(
        uint256 t,
        uint256 b,
        uint256 d,
        uint256 l
    ) external onlyRole(PARAMS_ROLE) {
        require(t + b + d + l == BPS, "Staking: split must sum 100%");
        require(
            l == 0 || lpRecipient != address(0),
            "Staking: lp recipient not set"
        );
        treasuryBps = t;
        burnBps = b;
        devBps = d;
        lpBps = l;
        emit FeeSplitSet(t, b, d, l);
    }

    function setFeeRecipients(
        address t,
        address b,
        address d,
        address l
    ) external onlyRole(PARAMS_ROLE) {
        require(
            t != address(0) && b != address(0) && d != address(0),
            "Staking: zero recipient"
        );
        require(
            lpBps == 0 || l != address(0),
            "Staking: lp recipient required"
        );
        treasury = t;
        burnVault = b;
        devFund = d;
        lpRecipient = l;
        emit FeeRecipientsSet(t, b, d, l);
    }

    function setWithdrawalTiming(
        uint256 wait,
        uint256 window
    ) external onlyRole(PARAMS_ROLE) {
        require(
            wait >= MIN_WAIT && wait <= MAX_WAIT,
            "Staking: wait out of range"
        );
        require(
            window >= MIN_WINDOW && window <= MAX_WINDOW,
            "Staking: window out of range"
        );
        withdrawalWait = wait;
        withdrawalWindow = window;
        emit WithdrawalTimingSet(wait, window);
    }

    /// @notice Committee pause, max 72h, lifts automatically. A new Committee
    ///         pause requires PAUSE_COOLDOWN after the previous one ended (AUD-04).
    function pause(uint256 duration) external onlyRole(PAUSER_ROLE) {
        require(
            pausedUntil == 0 || block.timestamp >= pausedUntil + PAUSE_COOLDOWN,
            "Staking: paused or in cooldown"
        );
        require(
            duration > 0 && duration <= MAX_PAUSE,
            "Staking: pause too long"
        );
        pausedUntil = block.timestamp + duration;
        emit Paused(pausedUntil);
    }

    /// @notice Extension of an active pause requires the DAO (admin).
    function extendPause(uint256 extra) external onlyRole(DEFAULT_ADMIN_ROLE) {
        require(block.timestamp < pausedUntil, "Staking: not paused");
        require(extra > 0 && extra <= MAX_PAUSE, "Staking: extension too long");
        pausedUntil += extra;
        emit Paused(pausedUntil);
    }

    /// @notice Lift the pause early. The cooldown counts from now.
    function unpause() external onlyRole(PAUSER_ROLE) {
        require(block.timestamp < pausedUntil, "Staking: not paused");
        pausedUntil = block.timestamp;
        emit Unpaused();
    }
}
