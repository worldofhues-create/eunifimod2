# eunifimod2 - private agency OS handoff

## Canonical scope

The master handbook is the governing specification for the multi-account Hue Cycle agency OS. The two separate handbooks are historical supporting references. Where they differ, follow the master handbook, then reconcile actual source and evidence.

## Included implementation

- Financial OS R21, original commit `c766935e6cefb1d424437eeafd163abd5c783300`, including its historical commits, tags, application, tests and release gates.
- R21 source archive compared byte-for-byte with the 166 tracked files; no differences.
- Master Agency OS handbook and supporting Financial OS and Hue Intelligence handbooks.

## Not included or not qualified

- Original Hue Intelligence RC2.6 implementation: source archive not recovered. The existing `worldofhues-create/hue-intelligence` repository was public and empty when checked. Do not publish proprietary code there.
- Unfinished R22 changes: excluded from this canonical handoff; reconcile separately against R21 and qualify upgrades before integration.
- Full integrated CRM pipeline, campaign-to-task automation, live task stopwatch and multi-account marketing engine: mandatory engineering completion requirements, not claimed as finished.
- Live PostgreSQL application qualification, provider commissioning, business-data migration, independent security review and production deployment remain open. Preserve production startup protections.

## Repository handling

Use a private repository under the business account. Do not commit actual client data, credentials, financial exports or secrets. Keep the agency legal-entity ledger separate from each client's marketing data and ad accounts. Reuse the existing source and run actual authenticated end-to-end journeys before release.

This handoff commit adds documentation only. No application code was changed or newly qualified.
