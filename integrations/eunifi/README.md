# EUNIFI statement interchange candidate

Read-only inspection of `worldofhues-create/eunifebeta1` package manifest confirmed Next.js 16.2.12, Prisma 6.19.3, Better Auth 1.6.25 and React 19.2.8. This adapter runs server-side on Node; no modifications were made to that repository. It is deliberately not a second identity provider or a sync service.

1. An authorised Financial OS administrator exports a completed period via `/api/exchange/statement?month=YYYY-MM`.
2. In an isolated EUNIFI integration branch, an independently authenticated and authorised receiver establishes the expected organisation and entity mapping before calling `readStatement(bundle,{organisationId,entityId})` from `statement.mjs`. Do not derive these expected IDs from the uploaded bundle.
3. Use the returned decimal strings as minor units; retain original checksum/source hash, period and provenance. Do not auto-post foreign journals or use these amounts as live customer balances. Import only into a provisional read model after authorisation and source verification.
4. Checksums establish consistency, not authenticity. Require approved secure transport or source signing before live ingestion. Reject duplicate period/source imports. Dedicated entity databases remain authoritative.

No EUNIFI identity/entitlement mapping, migration, Prisma write path, shared tenant model, production route, multi-currency translation or jurisdiction pack is included. The adapter is tested locally against an actual synthetic Python-generated statement.
