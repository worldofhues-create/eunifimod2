# Hue Cycle Financial OS / R07 — Workforce policy and automation

Start with `R06_README.md` and `R03_README.md` for installation, data migration and deployment guidance. This is a cumulative local implementation candidate, not a production-qualified release. Use `./verify.sh` for isolated synthetic integration tests. Optional browser checks: `CAPTURE_R07=1 PYTHONPATH=. python -m pytest -q tests/test_workforce.py`. No private company database is included.

## Configure workforce
Sign in as authorised administrator > Attendance register > Policy & automation, or navigate to `/workforce`. Set the organisation default and employee exceptions with reviewed employment-policy terms, effective dates, working days, daily net minutes, breaks, grace, pause count and reminder options. Configure holidays and review leave. Employee portal `/people` includes Policy, pause/resume and personal reports. Existing migration datasets are unchanged; policies and holidays are set up through the workforce workspace, not imported automatically.

Preview a live report and use Evaluate rules now. Historical sessions lacking a policy or pause evidence stay unresolved. Only after infrastructure, privacy, policy and mail checks, explicitly configure `WORKFORCE_AUTOMATION_ENABLED=1`, `SCHEDULER_ENABLED=1`; external email also requires `AUTOMATION_ENABLED=1` and the authorised provider. Employee-facing email notices are optional. Do not activate automated billing or payment flags as a side effect. Never infer pay or disciplinary actions from recorded presence alone.

See `RELEASE_EVIDENCE.md` for exact capabilities, tests and known limitations.
