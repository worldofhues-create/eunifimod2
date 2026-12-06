# Hue Cycle Financial OS / R19 final local commissioning candidate

R19 builds on canonical R18 `6c74d36`. It retains the existing Spectrum shell, relational sealed accounting journals, dedicated entity database, commercial/workforce workflows and external portals. **No Better Auth dependency. Production startup remains deliberately blocked.** This is a cumulative development candidate, not a finished production or globally compliant product.

## Run and verify

Use only a disposable isolated database and synthetic records until commissioning. Install `requirements.txt`, pytest, BeautifulSoup, Playwright and Chromium. Run `python verify.py --browser`. The runner isolates test modules and strips production credentials and external execution flags. PostgreSQL CI is prepared, not run in the local runtime. `python commissioning.py` shows non-secret configuration presence and exits nonzero because it is not production clearance. Preserve an actual backup before any upgrade. See prior R18 README for the inherited workspaces.

## R19 additions

- **CFO Studio:** select a completed reporting month, generate the live snapshot, then Generate board pack. The private archive contains a frozen 15-section PDF and JSON snapshot with exact ledger amounts, previous-period and budget comparisons, source manifest, checksums, finance/operations/tax schedules and quantified deterministic exceptions. Unavailable metrics are identified, not invented. Report pages can expand with real data; the synthetic fixture renders in 15 pages. App-level snapshot mutation is rejected; original saved bytes and checksums are validated at read time. Not an externally approved or independently audited Board report. Configure the opt-in Monthly CEO / Board pack rule in Automation Studio for one generation per completed month; no financial attachments or automatic Board distribution.
- **Named account control:** active administrative session inspection/revocation and sign-out everywhere including pending challenges. No Better Auth or shared authentication cookie. `AUTH_ARCHITECTURE.md` defines the decision and integration boundary.
- **Statement exchange:** owner-only signed export and trusted peer import, with Ed25519 signature, pinned source identity, recipient audience, short validity and duplicate/revision handling. Python and Node validation; provisional read model only. Provision keys outside source via `generate_exchange_key.py`; see integration README. No EUNIFI repository writes.
- **Project dependencies:** assign up to 20 same-project prerequisites on open todo/blocked tasks. Cycle detection includes parent/subtask completion. Block progress/review/completion until prerequisites are done; block reopening a prerequisite while dependent work has advanced. Audit changes; employees see blocker count, not private prerequisite metadata. Historical import retains existing task data and defaults to no explicit dependencies; bulk dependency migration is not implemented.
- **External tax invoice recording:** after independently approved GST/TDS draft assessment, upload the original externally issued text PDF with the exact reserved draft reference and both GSTINs; supply matching component amounts and reviewed external issuance/applicability evidence. A different named admin reviews before recording receivable, deferred revenue and aggregate GST. Preserve the original bytes; never generate, send or file a tax invoice in this flow. Text and amount checks plus reviewer attestation do not prove official registration/IRN/filing. Native issuance and statutory tax determination remain locked.

## Upgrade / recovery

R19 adds record categories in the existing record store and does not alter the sealed journal schema or chart. Stop workers; back up and rehearse on an isolated R18 copy first. Existing report and execution rows remain readable. Do not mix worker versions or roll back code alone after new postings. R18 provisioning requirements for its six payroll accounts still apply when upgrading older databases. See R18 and earlier evidence. Production mode is blocked until actual independent commissioning.

## Release gates

`RELEASE_GATE.json` is the authoritative list of unqualified capabilities. Remaining gates include real PostgreSQL and security, actual records and approved policies, CA qualification, live providers, workforce companion, full HRMS/workflow and AI depth, international accounting and the separate EUNIFI identity/application migration. No actual business transactions or external account changes have occurred. See `RELEASE_EVIDENCE.md`.
