# Copilot instructions for LSDT Portal

## Project context

- This is a Django portal. Read `README.md` for the setup steps and application architecture, and `QA_REPORT.md` for known risks and deployment blockers.
- Keep changes within the existing Django patterns and app structure. Shared models are in `portal/models.py`; URL routing is in `portal/urls.py`; `portal/views.py` is a compatibility facade; feature views live in their respective portal subpackages.
- Templates are under `templates/`, static assets under `static/`, and configuration under `config/`.
- User roles and authorization are application-defined. Preserve existing permission checks and role-specific access.

## Development workflow

- Use the project virtual environment: `.\venv\Scripts\python.exe`.
- After Python or Django behavior changes, run the focused tests and, when practical, `.\venv\Scripts\python.exe manage.py test`.
- Run `.\venv\Scripts\python.exe manage.py check` after changes to Django configuration, models, URLs, or views.
- If models change, create and review migrations; verify with `makemigrations --check --dry-run` and test migrations where practical.
- Add focused regression tests for new behavior and bug fixes. Do not claim a change is verified unless its relevant checks were run.

## Safety and product constraints

- Make small, scoped changes. Do not attempt a broad redesign or invent requirements; ask when product behavior or provider choices are unclear.
- Never add credentials, API keys, or production secrets to source code, tests, or documentation. Use environment-based configuration.
- External email, SMS, payment, social-network, cache, storage, and hosting integrations require provider selection and configuration; do not simulate successful delivery or payment.
- Keep uploaded private documents protected by the existing authorization and storage rules.
- The QA report marks the project as not approved for production. Do not describe it as production-ready until its listed blockers are implemented, configured, and validated.
- A development-only account or password must not be added as a production default.
