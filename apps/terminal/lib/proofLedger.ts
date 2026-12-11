/* Where Proof-of-Print lives: the deployment /proof reads, and nothing else.

   ADDRESSES, NOT A NETWORK. Proof-of-Print runs on its own oracle and ledger on
   Arc's test network only, so these are constants rather than a per-chain
   table. The network itself (its id, RPC, explorer and name) is NEVER written
   here: it comes from `CHAINS.testnet.profile`, the one place the terminal
   keeps it, which is what `mainnetOnly.test.ts` holds every shipping file to.

   ONE SOURCE OF TRUTH, CHECKED. The Python verifier reads the same addresses
   from `packages/acr_evidence/acr_evidence/deployments.py`; `proofCheck.test.ts`
   parses that file and fails if any address here drifts from it. */

export const PROOF = {
  /** EvidenceLedger: one write-once entry per print and per payment. */
  ledger: "0x6F70B3332Ec98B6b954f55898CfAcD61C1B23433",
  /** The ledger's deploy block: no `Recorded` log (which carries each entry's
   *  Morse reference) can be older. */
  fromBlock: 76626264n,
  /** The dedicated ACROracleV2 whose every print is stored on Walrus. */
  oracle: "0x792Af16E9804968782b337a0b9D69C0de6b21CA6",
  /** PolicyWallets whose payments are on the ledger. */
  wallets: [
    "0xa67F188746f479A9d93D112BeeB7aadB90bE834b",
    "0xA755f87BD00c90DBFc9DdfD6651e4c3071665b32",
  ],
  /** A public Walrus aggregator. It answers any origin, so the reader's own
   *  browser fetches the stored bytes with nothing of ours in between. */
  aggregator: "https://aggregator.walrus-testnet.walrus.space",
  /** The Morse publication the bytes were published under. */
  publication: "acr-proof-of-print",
  indices: ["ACR-GPU", "ACR-INF", "ACR-DATA"],
} as const;

export const KIND_PRINT = 1;
export const KIND_DECISION = 2;

export const LEDGER_ABI = [
  {
    type: "function",
    name: "count",
    stateMutability: "view",
    inputs: [],
    outputs: [{ type: "uint256" }],
  },
  {
    type: "function",
    name: "subjectAt",
    stateMutability: "view",
    inputs: [{ name: "i", type: "uint256" }],
    outputs: [{ type: "bytes32" }],
  },
  {
    type: "function",
    name: "entryOf",
    stateMutability: "view",
    inputs: [{ name: "subject", type: "bytes32" }],
    outputs: [
      {
        type: "tuple",
        components: [
          { name: "contentHash", type: "bytes32" },
          { name: "blobId", type: "bytes32" },
          { name: "recordedAt", type: "uint64" },
          { name: "kind", type: "uint8" },
          { name: "recorder", type: "address" },
        ],
      },
    ],
  },
  {
    /* `morseRef` (the Morse entry: publication / collection / entry number)
       lives in this event only; storage keeps what a verifier checks. */
    type: "event",
    name: "Recorded",
    inputs: [
      { name: "subject", type: "bytes32", indexed: true },
      { name: "kind", type: "uint8", indexed: true },
      { name: "recorder", type: "address", indexed: true },
      { name: "contentHash", type: "bytes32", indexed: false },
      { name: "blobId", type: "bytes32", indexed: false },
      { name: "morseRef", type: "string", indexed: false },
    ],
  },
] as const;

const PRINT_TUPLE = {
  type: "tuple",
  components: [
    { name: "value", type: "uint256" },
    { name: "ciLo", type: "uint256" },
    { name: "ciHi", type: "uint256" },
    { name: "attackCostPerBp", type: "uint256" },
    { name: "humanAdjustedBound", type: "uint256" },
    { name: "policyHash", type: "bytes32" },
    { name: "windowStart", type: "uint64" },
    { name: "windowEnd", type: "uint64" },
    { name: "timestamp", type: "uint64" },
    { name: "postedAt", type: "uint64" },
    { name: "exists", type: "bool" },
  ],
} as const;

export const ORACLE_ABI = [
  {
    type: "function",
    name: "historyLength",
    stateMutability: "view",
    inputs: [{ name: "indexId", type: "bytes32" }],
    outputs: [{ type: "uint256" }],
  },
  {
    type: "function",
    name: "historyAt",
    stateMutability: "view",
    inputs: [
      { name: "indexId", type: "bytes32" },
      { name: "i", type: "uint256" },
    ],
    outputs: [PRINT_TUPLE],
  },
] as const;

/** PolicyWallet's `Spent`. `decisionHash` is the payment's commitment to the
 *  record of why it was allowed, which is what the stored bytes must hash to. */
export const SPENT_EVENT = {
  type: "event",
  name: "Spent",
  inputs: [
    { name: "category", type: "bytes32", indexed: true },
    { name: "to", type: "address", indexed: true },
    { name: "actor", type: "address", indexed: true },
    { name: "amount", type: "uint256", indexed: false },
    { name: "decisionHash", type: "bytes32", indexed: false },
    { name: "ownerApproved", type: "bool", indexed: false },
    { name: "spentInPeriod", type: "uint256", indexed: false },
    { name: "cap", type: "uint256", indexed: false },
    { name: "periodStart", type: "uint64", indexed: false },
  ],
} as const;
