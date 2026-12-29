# LSDT Admin Area

The admin area is split into backend domains:

- `backend/users`: users, profiles, roles, and employer records
- `backend/jobs`: jobs and applications
- `backend/payments`: payment and transaction administration
- `backend/content`: announcements, events, and media
- `backend/security`: audit records and security administration
- `backend/system`: backups, settings, and API integrations
- `backend/analytics`: dashboard metrics and reporting
- `backend/support`: support tickets and complaints

The central dashboard is rendered by `backend/views.py` and `templates/admin/dashboard/dashboard.html`. CRUD pages live in `templates/admin/modules/`, and the shared shell is `templates/admin/base.html`. The view module is the stable routing facade; admin configuration lives in `backend/registry.py` so domain folders can grow independently.
All domain models are exposed through the custom administration center with search-ready records, status controls, and custom CRUD pages. Sensitive integration credentials are represented by masked values and are never exposed by the dashboard.

The admin pages use `templates/admin/base.html`. They do not extend the public `base.html`, include the public header/navigation/footer, or share user-dashboard wrappers. Public pages use `templates/base.html`; signed-in user dashboards use the role templates under `templates/user/roles/`.

## Single Super Admin

The custom administration center is restricted to the single `super_admin` profile. The database enforces one such profile, and ordinary registrations can only create client or student accounts.

Bootstrap or rotate the master account with:

```text
python manage.py create_super_admin --username <username> --email <email> --password <password>
```

The dedicated login is available at `/super-admin/login/`.
