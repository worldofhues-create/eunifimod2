# EUNIFI MOD 2 / Hue Cycle Agency OS

**Private engineering handoff. Not a production release.**

- [Master Agency OS handbook](docs/agency-os/MASTER_HANDBOOK.pdf) — governing multi-account product specification.
- [Implementation status and recovery boundaries](docs/agency-os/IMPLEMENTATION_STATUS.md).
- [Financial OS handbook](docs/agency-os/FINANCIAL_OS_HANDBOOK.pdf) and [Hue Intelligence handbook](docs/agency-os/HUE_INTELLIGENCE_HANDBOOK.pdf) — supporting references.

The existing Financial OS implementation and history are preserved below. The original Hue Intelligence source must still be recovered and integrated; documentation is not an implementation.

---

# Hue Cycle Financial OS / R21

## Local functional candidate, not a production approval

Cumulative R20 baseline: `e20e6c2`. No Better Auth dependency, remote repository changes, live data imports, payments or statutory filings.

### New functions
- **People & planning**: `/hrms` for owner/administrator and `/people/hrms` for authorised employee self-service. Existing `/workforce` and project console navigation lead to the new module. First-party authentication and approved Spectrum/workforce styling are preserved.
- **Leave entitlements**: explicit reviewed calendar-year category grants in integer half-day units. Pending leave reserves units; rejection/cancellation releases reservations. Managed leave charges approved scheduled workdays, excludes holidays and non-workdays, supports one-day first/second-half leave and requires independent review. Prospective policy/holiday changes that would alter already charged managed leave are blocked. Existing unmanaged leave remains compatible; no assumed legal entitlements, carryover, accrual, encashment or wage effects.
- **Dated rosters**: separately reviewed same-day overrides (working day or day off). Active employee, prospective date and base policy required; no overlapping leave or holidays; no overnight/split shifts. Applied to workforce reports and reminder scheduling. No general shift bid/exchange or rotation engine.
- **Attendance regularisation**: employee or admin proposes reviewed same-day presence, start/end and aggregate breaks; independent approval rechecks the raw-session/pause fingerprint. No raw event overwrite or fictional timestamps; live reports show correction ID and stale flag, saved reports remain immutable. Open/cross-day sessions require separate review; no automatic payroll consequences.
- **Resource planning**: `/api/projects/capacity?start=YYYY-MM-DD&end=YYYY-MM-DD` for a current/future 93-day view. Approved schedule, holiday, roster and leave determine capacity; integer estimated remaining leaf-task effort is allocated proportionally across the complete remaining task window up to one year. Parent estimates excluded to avoid double counting; missing estimates, overdue work, unavailable workers and unknown capacity are flagged. Read-only board, daily loads and overload report. Not a full critical-path or resource optimiser.
- **Companion privacy**: 30-day local-day activity sample retention (scheduled sweep, employee view and pulse), employee-authorised deletion of their own optional samples only. Original attendance, payroll and audit records remain intact. Raw backups follow their own retention policy; installed HTTPS companion remains unqualified.

### Run
```sh
python -m pip install -r requirements.txt pytest beautifulsoup4 playwright
# Development only; read previous README and .env.example for local provisioning and credentials.
python verify.py --browser
# PostgreSQL: use .github/workflows/postgres-qualification.yml with fresh synthetic hcf_test_* databases.
```

See `R20_README.md` and earlier release documents for existing operation and setup. No production activation approved. See `RELEASE_EVIDENCE.md`, `RELEASE_GATE.json`, and `evidence/R21_PostgreSQL_Blockers.md` for qualification status.
