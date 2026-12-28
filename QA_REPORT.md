# LSDT Application QA and Pre-Deployment Report

**Audit date:** 2026-12-20  
**Latest follow-up:** 2026-12-28  
**Project:** Django portal  
**Decision:** **NO-GO — not approved for production deployment**

## Executive summary

The local application passes its Django test suite and framework checks after the fixes listed below. The audit verified core user, payment-approval, document-access, dashboard, and job-marketplace flows. It did not establish production readiness: email delivery, shared cache, live payment processing, production database/backup operations, load capacity, and cross-browser behavior remain unverified or unconfigured.

Production settings now fail startup when `DJANGO_ALLOWED_HOSTS` is missing, when development-only email/cache backends remain selected, or when `DEBUG=True` is combined with non-local allowed hosts. These guards do not configure the required providers or resolve the deployment blockers below.

No hosting or publishing was performed. All tests ran locally.

## Project inventory

| Area | Inventory |
|---|---:|
| Python files in `portal/` and `config/` (includes migrations) | 103 |
| Django model classes | 33 |
| URL pattern declarations | 55 |
| Templates | 46 |
| Static assets | 41 files found by current static collection |
| SQLite tables | 45 |

This is an inventory, not a claim that every file, button, or workflow received exhaustive manual testing.

## Executed tests and results

| Check | Result |
|---|---|
| Django automated suite | **183 passed**, 0 failed in the full run (2026-12-28) |
| Application line coverage | **81%** — last measured during the initial audit (1,508 statements, 281 missed); not recomputed after follow-up hardening |
| `manage.py check` | Passed; no issues |
| `manage.py check --deploy` | Passed with temporary test-only settings; placeholder host, SMTP backend, file-based cache, and random dummy secret. No real domain, TLS endpoint, or provider connection was tested |
| `manage.py migrate --check` | Passed; migrations are applied |
| `makemigrations --check --dry-run` | Passed; no model drift |
| `collectstatic --dry-run --noinput` | Passed; 41 static files identified; no production files were collected |
| `pip check` | Passed; no broken requirements |
| `pip-audit` | Last passed on 2026-12-23; not rerun because the scanner is unavailable in the current environment |
| Bandit | Last scanned 4,953 lines on 2026-12-23; **0 medium/high findings** and 31 low-severity findings. Not rerun because Bandit is not installed in the current project environment |
| JavaScript syntax | `node --check` passed for all 11 static JavaScript files (2026-12-28) |
| Pylance workspace diagnostics/import scan | Previous scan found no errors or unresolved imports; unused-import/unused-parameter warnings remain (2026-12-23) |
| SQLite integrity | `integrity_check: ok`; 0 foreign-key violations (2026-12-28) |
| Browser spot check | Previous Chromium spot check at 390×844 and 1365×900; no horizontal overflow, no observed JS console errors; category selection displayed its service list; local video reached ready state with no media error (2026-12-23) |

The automated tests reference 30 distinct named routes; this is not full route or UI-control coverage. Coverage is statement coverage, not a claim that every function or branch was tested.

Earlier follow-up validation on 2026-12-23: 84 Django tests passed after the navigation/contact updates; `manage.py check`, `manage.py check --deploy` with temporary valid production-like settings, migration checks, and `pip check` passed. The documented `.venv` was missing the required `phonenumbers` dependency, and the alternate `venv` had older Django and Pillow versions; both environments were restored from `requirements.txt`. Two previous test failures were stale assertions that did not match the existing registration button text and admin shell classes; the assertions were corrected without changing application behavior.

Latest follow-up on 2026-12-28: the full suite ran **183 tests and all passed**. An earlier run exposed three stale test expectations/fixtures; these were corrected to use an available contact method and to match the current footer markup and shared-dashboard redirect. The app code was not changed to force the old behavior. `manage.py check`, `manage.py check --deploy` with temporary test-only settings, migration checks, `pip check`, static collection dry-run, JavaScript syntax checks, and local SQLite integrity checks passed. The local home page returned HTTP 200. This does not verify live provider integrations or production hosting.

Follow-up implementation on 2026-12-26 added an optional, disabled-by-default Daraja STK Push path, campaign tracking/proof review, and request progress messaging. No real Daraja credentials or provider transactions were available. An earlier 146-test run had 10 stale dashboard assertions; that historical result is superseded by the passing 183-test run above.

The 2026-12-28 read-only security review found one medium configuration issue: `DJANGO_DEBUG` defaulted to `True` even when non-local public hosts were configured. Startup now fails closed in that configuration, and a regression test covers the case. Local development with localhost-only hosts remains supported. The review did not verify live email, Twilio, Daraja, production proxy/TLS, durable private storage, backups, or every route/UI control.

## Findings

### HIGH — resolve before production

1. **Production email is not configured.** The default email backend writes to the console. Email-code sign-in, password reset, and account email workflows will not deliver messages until a real backend is configured and tested. Environment-based SMTP settings are now documented in [README.md](./README.md).
2. **The default cache is process-local.** Login and verification throttles use Django cache, but the default LocMem backend does not share state across application workers. Configure a shared Redis/Memcached-compatible backend before running multiple workers.
3. **Live payment processing is not activated or verified.** An optional Daraja STK Push and callback-reconciliation path is now present, but it is disabled until valid environment credentials and a public HTTPS callback are configured. No real sandbox/live transaction or live provider credential has been tested. Card processing, refunds, and automated transaction polling/reconciliation are not configured. If online payment is a launch requirement, provider setup and live transaction testing remain blockers.

### MEDIUM — address before or as part of launch

1. **Production database and recovery are unverified.** Settings use SQLite. Integrity checks passed locally, but production concurrency, backup, restore, and rollback were not tested. `BackupRecord` is a record model, not a demonstrated backup/restore system.
2. **View-only is not DRM.** A permitted preview streams the document inline. The application can restrict its download endpoint and allow comments, but cannot prevent saving browser-delivered bytes, screenshots, or external capture. Do not promise complete print/share/copy prevention.
3. **Existing weak passwords remain usable.** New regular accounts require at least 8 characters and administrator accounts require 12, but Django validators do not retroactively invalidate existing password hashes. Require existing accounts to reset if this is a launch policy.
4. **Uploads need malware scanning.** Image uploads now verify actual image format/content and reject images larger than 40 megapixels, in addition to the extension and size checks. Other allowed file types still rely on extension/size validation, and no malware scanning is configured; add scanning appropriate to the file types and operational risk.
5. **No load or performance test was run.** There are no measured concurrent-user, response-time, query-scaling, CPU, or memory results. A production-like database and deployment environment are needed for meaningful load testing.
6. **External API and backup features are not implemented end-to-end.** `APIIntegration` and `BackupRecord` models/admin areas exist, but no general REST API, automatic backup/restore workflow, or tested restore procedure is configured. The optional Daraja callback is provider-specific and requires live credentials and deployment verification.

### LOW / INFORMATIONAL

1. **Some seeded/display data needs editorial cleanup.** The browser showed concatenated service labels and a video titled “powe”. The video file exists and loaded locally; these appear to be content-quality issues rather than a broken media response.
2. **Bandit low-severity results are primarily test fixtures.** Its low findings include hardcoded test passwords and the development-only secret sentinel. No medium/high Bandit findings were reported.
3. **Browser coverage is limited.** Only the integrated Chromium browser and two viewport sizes were checked. Edge, Firefox, real mobile browsers, and device-level behavior were not tested.
4. **No full page/button/form matrix was completed.** The automated suite covers selected flows, not every CRUD action, upload format, filter, report/export, invalid-input path, or 404/403/500 scenario.

## Fixes applied during this audit

- Made startup reject `DJANGO_DEBUG=True` when `DJANGO_ALLOWED_HOSTS` contains non-local hosts; documented `.env.example` as local-development-only and added a regression test.
- Aligned stale tests with current valid contact-channel requirements, footer markup, and the shared user-dashboard redirect.
- Updated requirements to patched Django 5.2.20 and Pillow 13.0; upgraded the audit environment's pip. `pip-audit` subsequently reported no known vulnerabilities.
- Enforced password-login throttling after five failures and added a one-minute per-account email verification request cooldown.
- Made the super-admin creation command prompt for passwords without exposing them as command-line arguments; it now validates passwords and saves the user/profile atomically.
- Replaced developer-path storage serialization with a portable private-storage class and added migration `0026`.
- Added configurable production email/cache settings, `STATIC_ROOT`, and deployment documentation.
- Avoided an admin-module error when a status filter is submitted for a model without a status field.
- Verified uploaded image content and file-format signatures, and rejected images larger than 40 megapixels; added regression checks for spoofed images, security headers, and Super Admin-only admin routes.
- Updated the admin dashboard to a low-glare dark palette with readable contrast and fixed side panels.
- Added a direct pending view-access review queue and an admin approval/rejection flow for protected document viewing. Approval creates view-only access according to the document expiry setting; request decisions and successful protected previews are recorded, and users can see request status and administrator notes.
- Displayed non-field errors on the verification-code page and replaced an unrelated Google logo with the LSDT mark.
- Added regression tests for these cases.

Related files: [settings.py](./config/settings.py), [models.py](./portal/models.py), [views.py](./portal/views.py), [admin views](./portal/admin_area/backend/views.py), [super-admin command](./portal/management/commands/create_super_admin.py), [tests.py](./portal/tests.py), [header template](./templates/includes/header.html), [verification template](./templates/registration/verification_code.html), and [requirements.txt](./requirements.txt).

## Deployment checklist

- [ ] Set a strong `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, and production `DJANGO_ALLOWED_HOSTS`.
- [ ] Configure and smoke-test real email delivery.
- [ ] Configure shared cache for all workers and verify throttle behavior across workers.
- [ ] Decide whether manual payment confirmation is sufficient; otherwise integrate and test a payment provider.
- [ ] Select and test the production database, migration, backup/restore, and rollback procedures.
- [ ] Configure production static/media serving and durable private-file storage. `STATIC_ROOT` is configured, but production hosting was not tested.
- [ ] Confirm reverse-proxy HTTPS behavior, secure cookies, and HSTS against the real deployment endpoint.
- [ ] Add monitoring/log retention, upload scanning, and operational incident/recovery procedures.
- [ ] Run realistic load tests and a supported-browser/device matrix.

**Final approval:** Not approved yet. The local code/test results are encouraging, but the HIGH findings and unverified deployment controls above must be resolved and retested before launch.
