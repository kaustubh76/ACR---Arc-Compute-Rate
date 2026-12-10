// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// @title EvidenceLedger — which bytes a print or a payment was made from.
/// @notice A print on `ACROracleV2` says which policy cleaned it and which
///         window it summarizes. It does not carry the inputs, so until now a
///         verifier could only re-derive it from a different source (the
///         subgraph) and hope the two agreed. This ledger closes that: for each
///         print it records the sha256 of a bundle holding the exact inputs the
///         estimator ran on, and the Walrus blob that bundle was stored in. For
///         each PolicyWallet payment it records the same for the decision
///         record whose keccak is the payment's `decisionHash`.
///
///         WHAT THIS PROVES, AND WHAT IT DOES NOT. Arc cannot read Sui, so an
///         entry proves which bytes were committed, never that Walrus still
///         serves them. A verifier fetches the blob off-chain and checks it
///         against `contentHash`; an unavailable blob is a different failure
///         from a mismatched one, and the verifier reports them differently.
///
/// @dev    Write-once. There is no update and no delete: a recorded subject can
///         never be pointed at different bytes, which is the whole property.
///         One entry may cover several subjects (one bundle per fixing holds
///         every index), so `record` takes a batch; a subject already recorded
///         reverts the whole batch rather than half-applying it.
///
///         Subjects are domain-separated by kind AND by the contract they
///         describe, so a print subject can never collide with a decision
///         subject, nor one oracle's print with another's.
contract EvidenceLedger {
    uint8 public constant KIND_PRINT = 1;
    uint8 public constant KIND_DECISION = 2;

    /// @notice The most subjects one `record` call may cover. A fixing holds
    ///         three indices today; the bound keeps a batch from becoming a gas
    ///         grief while leaving room to grow.
    uint256 public constant MAX_BATCH = 16;

    struct Entry {
        bytes32 contentHash; // sha256 of the stored bytes, exactly as stored
        bytes32 blobId; // the Walrus blob id (32 bytes; base64url off-chain)
        uint64 recordedAt; // block.timestamp of the record
        uint8 kind; // KIND_PRINT | KIND_DECISION
        address recorder; // who recorded it
    }

    address public owner;
    address public pendingOwner;
    mapping(address => bool) public isRecorder;

    mapping(bytes32 => Entry) private _entries;
    bytes32[] private _subjects;

    /// @notice `morseRef` names the Morse entry the bytes were published as
    ///         (publication / collection / entry id). It lives in the event
    ///         only: storage keeps what a verifier needs to check, the log keeps
    ///         where to look.
    event Recorded(
        bytes32 indexed subject,
        uint8 indexed kind,
        address indexed recorder,
        bytes32 contentHash,
        bytes32 blobId,
        string morseRef
    );
    event RecorderSet(address indexed recorder, bool allowed);
    event OwnershipTransferStarted(address indexed from, address indexed to);
    event OwnerTransferred(address indexed from, address indexed to);

    modifier onlyOwner() {
        require(msg.sender == owner, "not owner");
        _;
    }

    constructor() {
        owner = msg.sender;
        isRecorder[msg.sender] = true;
        emit RecorderSet(msg.sender, true);
    }

    // --- admin ---

    function setRecorder(address recorder, bool allowed) external onlyOwner {
        require(recorder != address(0), "zero recorder");
        isRecorder[recorder] = allowed;
        emit RecorderSet(recorder, allowed);
    }

    function transferOwnership(address to) external onlyOwner {
        require(to != address(0), "zero owner");
        pendingOwner = to;
        emit OwnershipTransferStarted(owner, to);
    }

    function acceptOwnership() external {
        require(msg.sender == pendingOwner, "not pending owner");
        emit OwnerTransferred(owner, pendingOwner);
        owner = pendingOwner;
        pendingOwner = address(0);
    }

    // --- recording ---

    /// @notice Record that every subject in `subjects` was made from the bytes
    ///         hashing to `contentHash`, stored on Walrus as `blobId`.
    function record(
        uint8 kind,
        bytes32[] calldata subjects,
        bytes32 contentHash,
        bytes32 blobId,
        string calldata morseRef
    ) external {
        require(isRecorder[msg.sender], "not recorder");
        require(kind == KIND_PRINT || kind == KIND_DECISION, "bad kind");
        require(subjects.length > 0 && subjects.length <= MAX_BATCH, "bad batch");
        require(contentHash != bytes32(0), "no content");
        require(blobId != bytes32(0), "no blob");
        for (uint256 i = 0; i < subjects.length; i++) {
            bytes32 subject = subjects[i];
            require(subject != bytes32(0), "zero subject");
            // Checked against storage written earlier in THIS loop too, so a
            // subject repeated inside one batch reverts like a repeat across calls.
            require(_entries[subject].recordedAt == 0, "already recorded");
            _entries[subject] = Entry({
                contentHash: contentHash,
                blobId: blobId,
                recordedAt: uint64(block.timestamp),
                kind: kind,
                recorder: msg.sender
            });
            _subjects.push(subject);
            emit Recorded(subject, kind, msg.sender, contentHash, blobId, morseRef);
        }
    }

    // --- reads ---

    /// @notice The entry for `subject`, or the zero struct when none exists.
    ///         Never reverts, so "not recorded" stays distinguishable from an
    ///         RPC failure in a verifier.
    function entryOf(bytes32 subject) external view returns (Entry memory) {
        return _entries[subject];
    }

    function isRecorded(bytes32 subject) external view returns (bool) {
        return _entries[subject].recordedAt != 0;
    }

    function count() external view returns (uint256) {
        return _subjects.length;
    }

    function subjectAt(uint256 i) external view returns (bytes32) {
        return _subjects[i];
    }

    /// @notice The subject for print `ts` of `indexId` on `oracle`. `ts` is the
    ///         print's own economic timestamp, as `ACROracleV2` stores it.
    function printSubject(address oracle, bytes32 indexId, uint64 ts) public pure returns (bytes32) {
        return keccak256(abi.encode(KIND_PRINT, oracle, indexId, ts));
    }

    /// @notice The subject for the payment `wallet` made under `decisionHash`.
    function decisionSubject(address wallet, bytes32 decisionHash) public pure returns (bytes32) {
        return keccak256(abi.encode(KIND_DECISION, wallet, decisionHash));
    }
}
