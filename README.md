r# LSDT Digital Studio Portal

A Django + Bootstrap service and protected-delivery portal for LSDT computer science, cyber cafe, hardware, training and consultancy work.

## Run locally

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_portal
python manage.py runserver
```

Activate the project virtual environment first when it exists; this avoids using an unrelated system Python installation. If `python` is not available, use the full executable path shown by `Get-Command python`.

For this workspace's Windows environment, the equivalent commands are:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py seed_portal
.\venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Open `http://127.0.0.1:8000/` for the public home page. The custom administration center is at `/admin-dashboard/`.

In VS Code, run the **Watch Django tests** task to automatically run `manage.py test` after Python, HTML, CSS, or JavaScript files change in `portal/`, `config/`, `templates/`, or `static/`.

## Main structure

- `config/`: project settings, URL routing and WSGI entry point.
- `portal/models.py`: shared database entities for the catalog, projects, users' payments and announcements.
- `portal/frontend/home/`: public home, service and project preview views.
- `portal/user/dashboard/`: signed-in user dashboard and delivery history.
- `portal/user/cyber/`: Cyber Online member-role configuration and defensive cybersecurity workspace content.
- `portal/work/`: category-filtered job board, private worker portfolios, applications, and client job posting.
- `portal/payment/backend/`: payment confirmation and download authorization.
- `portal/admin_area/backend/`: staff-only operations dashboard and admin registry.
- `portal/admin_area/backend/registry.py`: admin modules, CRUD ownership and search fields.
- `portal/views.py`: small compatibility facade that keeps URL imports stable.
- `templates/base.html`: shared header, navigation, messages and footer.
- `templates/user/users/dashboard.html`: the single shared member dashboard; role routes are compatibility entry points to this workspace.
- `templates/user/users/sections/`: role-specific work, hiring, opportunity, and campaign sections embedded in the shared member dashboard.
- `templates/admin/`: shared admin shell, dashboard, and CRUD templates grouped by purpose.
- `templates/home.html`: public catalogue, responsive center workspace, right signals rail and guided design helper that creates a copyable brief locally in the browser.
- `static/css/site.css`: Bootstrap-compatible visual system and mobile layout.
- `static/css/portal-redesign.css`: shared responsive styling for public pages, account dashboards, authentication screens, and the admin center.
- `portal/management/commands/seed_portal.py`: representative catalog imported from the provided service list.

## Feature boundaries and security ownership

The normal request path is `config/urls.py` → `portal/urls.py` → the owning feature view → shared models and permission helpers → the feature template and its static assets. Keep route compatibility in `portal/urls.py` and `portal/views.py`; put new behavior in the existing feature package rather than adding unrelated logic to those facades.

Feature ownership is split across `portal/frontend/home/`, `portal/user/`, `portal/work/`, `portal/payment/backend/`, and `portal/admin_area/backend/`. Shared entities and role policy stay in `portal/models.py` and `portal/permissions.py`. Keep private-document authorization in the existing document/access code and never replace it with a template-only visibility check.

Templates should load page-specific assets through `extra_head` and `extra_scripts`: authentication uses `auth.css`/`auth.js`, work pages use `work-marketplace.css`, and the design helper uses its own CSS/JS. `site.css`, `portal-redesign.css`, `navbar.css`, and `portal.js` are shared assets, so changes there can affect multiple sections and should be validated against the full suite. The existing watcher runs Django tests; it does not drive a browser.

## Accounts and role dashboards

The portal supports separate accounts and role-specific dashboards for administrators, workers, clients, students, and other portal users. Role responsibilities and access grants are defined in `portal/models.py`.

All non-administrator roles use one shared member dashboard at `templates/user/users/dashboard.html`; role-specific URLs remain as compatibility entry points and apply role checks before rendering that shared workspace. All sections are visible when the dashboard opens; selecting a sidebar section shows that section (and its related panels), while **Dashboard · All sections** restores the full view. This selection is browser-local and does not change another user's dashboard or the separate administrator dashboard. Role-aware sections and links keep work-seeker, hiring, and staff tools distinct. Employment users receive the additional protected files, project downloads, payment history, and service-request sections in the same dashboard. The administrator overview remains separate and retains its existing operations modules and authorization.

Public registration offers Student, Cyber Online, Client, Job / Employment, Advertisement, Freelancer, Content Creator, and Other / Custom account types. After registration or login, all non-administrator accounts use the shared member dashboard; administrators continue to the separate administration center. Cyber Online accounts get the defensive career workspace, private portfolio, work profile, approved opportunity search, and applications. Security learning and portfolio work must stay within systems and labs the user is authorized to access. Administrators create staff accounts and choose their role from the User profile section in `/admin-dashboard/users/`.

Registration requires every displayed field, including first and last name, country, phone, email, account type, and password confirmation. The selected country's dialing prefix is applied automatically, and the number is stored in international format. Sign-in accepts an email address, username, or full international phone number. Regular accounts require passwords of at least 8 characters; administrator accounts require at least 12. Common passwords are rejected.

The administration sidebar includes a Logo & banner workspace for changing the public logo, homepage banner image, title, and description, plus media and social-link management. Social links update the website's outbound links; automatic posting to social networks requires separate provider APIs and credentials. Administrators can assign the application's built-in roles and filter users by role. Role access rules remain defined by the application and are not arbitrary permission grants.

Administrators can manage scheduled, role-scoped dashboard advertisements in **Dashboard advertisements**. Employment users see matching published messages until they dismiss them; this feature currently appears only in the Employment dashboard.

## Referral commissions

Signed-in users open **Commissions & Referrals** as a section inside the shared member dashboard and share their unique referral link there. Registrations are attributed through the referral session; unique visits are counted once per browser session, and self-referrals are ignored. Commissions are calculated per payment only after an administrator marks that payment as paid, use the `referral_commission_rate` system setting (default `5.00`, valid range 0–100), and are reversed if the payment is no longer confirmed. The same dashboard section shows referral activity, campaign commissions, withdrawal history, and the available balance. Administrators review requests in the Withdrawals workspace; recording a payout requires the real manual transaction reference. No payout provider or automatic referral payout is configured.

The **Advertisement campaigns** section inside the shared member dashboard lets signed-in non-admin users submit campaigns for administrator approval, select target platforms, and track unique campaign-link visits and registrations. A commission is created for an attributed paid customer only when the campaign is active or completed, meets its minimum purchase, and has at least one administrator-verified public post on a selected public-post platform. Campaign commissions start pending review; administrators approve or reverse them in **Campaign Commissions**. Approved campaign earnings share the existing withdrawal workflow, but remain separate from client referral commissions. Social proof is reviewed manually; no platform API, scraping, automatic posting, or automated payout is configured. WhatsApp campaigns track shared-link visits only; private messages are not verifiable public posts.

Administrators can manage public navigation labels, destinations, ordering, visibility, and plain-text center-panel content from Navigation links. Use a same-page destination such as `/#about` to display an item in the homepage center panel. Format its content as an introduction, a blank line, then one bullet point per line; each section uses the same center-panel styling and navigation behavior. Contact actions such as phone, email, and map links remain separate.

The administration dashboard and sidebar share five grouped workspaces: Operations & delivery, People & approvals, Catalog & payments, Website & publishing, and System & oversight. Dashboard cards show whether a workspace manages records, supports role assignment, or is read-only. The dashboard includes live operations counts, a direct view-request review queue, and recent explicitly recorded account/work actions. Platform Insights also counts homepage/catalog page loads and unique daily browser sessions by mobile, tablet, desktop, or other user-agent category. It stores only daily aggregates; IP addresses and raw browser details are not retained. These counts begin when tracking is enabled and do not cover other routes. Backup records and integration metadata do not represent automated restore procedures or live external provider controls.

## Work board and private user workspaces

- Non-admin accounts use one role-aware dashboard at `/dashboard/users/`. It provides project requests, protected file/view access links, payment history, project downloads, commissions and withdrawals, complaints/support tickets, notifications, settings, and in-dashboard campaign, work-profile, job-search, and hiring sections.
- Dashboard shortcuts adapt to the account role: employment users can book a service, job seekers can browse opportunities and update profiles, employers can post jobs and review applicants, and Cyber Online members can open their defensive workspace. Notifications have a persistent dashboard link and show account-specific in-portal updates.
- Super Admins can open **Send portal message** from a user record to compose a private notification, or manage a portal-wide announcement in Notifications. These messages appear in the portal notification center only; email, SMS, and push delivery are not configured.
- Legacy `/dashboard/campaigns/`, `/dashboard/work/`, `/dashboard/client-jobs/`, and `/work/` entry points redirect to the corresponding section in the shared dashboard. Existing secure document and payment routes remain separate because they authorize previews, downloads, or transactions.

- Job seekers choose computing work areas in the dashboard's **Work profile** section; **Browse opportunities** recommends approved openings from those areas and lets them apply without switching dashboards.
- Each worker's profile, applications, and portfolio records are scoped to that account. Portfolio uploads are kept under a private per-user folder and are downloadable only by their owner.
- Employment users get an in-dashboard service catalog and request form, admin-published announcements, owner-scoped work files, project payment/download actions, and payment history. File viewing and downloads continue to use the portal's authorization-checked routes; project payments remain subject to administrator confirmation.
- Client and advertiser accounts maintain organization details, post jobs, and review applicants in the dashboard's **Hiring** section. New jobs require administrator review before they appear in **Browse opportunities**.
- Project/service requests create one booking record per submission, even when several catalog services are selected. Each receives a unique `LSDT-JOB-<year>-<id>` ticket, stores service relationships and up to five validated reference files in private storage, and creates a dashboard timeline, administrator notification, and audit event in one database transaction. Visitors must sign in or register before sending; SMS/WhatsApp and Gmail preferences are limited to phone/email details saved on the account. These preferences are for administrator follow-up; the portal does not send external messages automatically.
- The universal user workspace shows status-only progress updates (not administrator notes) and a customer/staff request message thread. Customer messages are owner-scoped, size-limited, audited, and visible in the administrator's Project Request Messages workspace.
- The Project Proposals workspace exposes only valid next statuses. Requests must be reviewed before acceptance, staff assignment is required before work starts, and completion requires a linked completed private work document. Admin status changes are recorded and notify the requester.
- A quoted booking can enter payment review only after a private deliverable exists. Its owner can submit a manual payment request for administrator confirmation or use the optional Daraja STK Push integration when configured. Confirmed booking payments issue a configured-expiry, download-limited document code. Administrators explicitly send generated codes to the user's in-portal notifications; external SMS, WhatsApp, or email delivery is not configured. Code redemption is rate-limited, downloads are authorization-checked and audited, and users can see download history.
- Work-area categories come from the same catalogue used by the public left sidebar and administrator job forms. Administrators can add, edit, reorder, and delete job areas and services; new categories appear in the public sidebar and job-category choices automatically. Categories assigned to jobs must be reassigned before deletion.

## Device, repair, product and support catalogues

The public **Laptops & Devices**, **Repairs**, and **Products & Support** sections are separate database-backed catalogues with independent administrator workspaces under **Catalog & payments**. The **Add catalog item** workflow offers those three listing types before opening the matching form. Administrators can add, edit, delete, publish or unpublish records, manage availability and pricing, and provide either a validated image upload or an image URL with an in-form preview. Uploaded files receive their media URL automatically. Each listing can use a standard image or a CSS-based 3D card effect; this is a visual presentation, not a rotatable 3D model. Device records include machine type, brand, processor, RAM, storage and condition; repair records include repair type and turnaround; product and support records include category and listing type.

Each public catalogue displays up to 18 published records per page, arranged in three columns on desktop and responsive columns on smaller screens. Their page parameters (`devices_page`, `repairs_page`, and `products_page`) are independent, so paging one section does not change the others. Availability and stock are separate from publication: unpublished items are hidden, while unavailable or out-of-stock items remain visible with a clear status. Device inventory includes a Super Admin “Mark as sold” action; sold devices remain listed with a compact, centered “Already sold” badge and are not offered for purchase.

Role responsibilities and access grants are defined in `portal/models.py`. Only the Super Admin role has full administration-center and protected portal access. The legacy Owner profile is promoted to Super Admin by the role migration; new Owner assignments are no longer available. If both Owner and Super Admin profiles already exist, resolve the intended single Super Admin before migrating.

## Delivery behavior

Previews of completed projects are public. A signed-in user can submit a manual project payment request; it remains `pending` until an administrator verifies it and marks it `paid`. When Daraja is configured, the customer may instead request an STK Push. The callback is matched to its stored checkout, reconciled server-to-server with Daraja, and checked against the requested amount and phone before payment status changes. A successful provider confirmation generates a user-specific access code; an administrator sends it to the user's in-portal notifications from the Payments workspace. Project downloads remain hidden until an administrator checks the project's **Download ready** field. Booking requests additionally follow the lifecycle documented above, including the verified-payment gate before the associated private deliverable can be downloaded. User dashboards keep payment history and payment links in a dedicated payment section, separate from work-file view/download actions. Admin-assigned work documents appear in the assigned user's dashboard; users can download free, completed files directly only when they are not tied to an unpaid quoted booking. View and download are separate: users can request read-only access for online preview/comments, while downloads require their own completion and payment/approval checks. Approving a view request generates a view-only code; an administrator sends it to the user's in-portal notifications from View Access Requests. The user's Files & views dashboard links to the assigned document and its related booking. Protected file previews and comments are recorded for account security. Protected files are stored outside the public static directory. Browser-delivered content cannot be made immune to screenshots or external capture.

### Optional M-Pesa Daraja setup

The Daraja STK Push integration is disabled unless all required settings are provided. Copy the values in [.env.example](./.env.example) into the process environment or deployment secret manager; Django does not automatically load that example file. Set `MPESA_ENVIRONMENT` to `sandbox` for testing or `production` for live transactions, then provide `MPESA_CONSUMER_KEY`, `MPESA_CONSUMER_SECRET`, `MPESA_SHORTCODE`, and `MPESA_PASSKEY` from the Safaricom Daraja portal. Set `MPESA_CALLBACK_BASE_URL` to the public HTTPS site origin and `MPESA_CALLBACK_TOKEN` to a cryptographically random URL-safe value of at least 32 characters. Do not commit real credentials or callback tokens.

The callback URL is generated as `/payments/mpesa/callback/<token>/`. On callback, the application checks the checkout and merchant request IDs, queries Daraja for the checkout result, and compares the confirmed result with the callback's amount and phone number. Duplicate receipts are rejected by a database constraint and repeated callbacks are idempotent. An uncertain checkout remains pending and is not safe to retry until support or an administrator reconciles it; the current project does not run a scheduled reconciliation worker. A successful provider payment is recorded even if its deliverable needs administrator review. Provider-specific credentials, a public callback route, and a real sandbox/live transaction are required to validate activation; this workspace has no such credentials configured, so no live payment was performed.

### Optional Twilio registration phone verification

Public registration sends a four-digit Twilio SMS after creating the account and before administrator approval. Phone verification is required before an administrator can approve or the user can sign in. Codes expire after 10 minutes, allow at most five attempts, and resend requests have a 60-second cooldown and an IP-based hourly limit. Configure `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and exactly one of `TWILIO_MESSAGING_SERVICE_SID` or `TWILIO_FROM_NUMBER` from your Twilio account in the process environment or deployment secret manager. The `.env.example` file is a reference only and is not loaded automatically; never commit live credentials. Twilio must have SMS enabled for the sender and destination regions. Registration will not complete if Twilio is unconfigured, and an SMS is only reported as sent after Twilio accepts the request. Tests mock provider calls; live SMS delivery requires configured credentials and a real Twilio sender.

For deployment, set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, and `DJANGO_ALLOWED_HOSTS` in the environment. HTTPS redirection is enabled by default when debug is disabled; if TLS terminates at a reverse proxy, configure Django to trust the proxy's HTTPS header or ensure the proxy redirects HTTP. Configure a production email backend with `DJANGO_EMAIL_BACKEND`, `DJANGO_EMAIL_HOST`, `DJANGO_EMAIL_PORT`, `DJANGO_EMAIL_HOST_USER`, `DJANGO_EMAIL_HOST_PASSWORD`, `DJANGO_EMAIL_USE_TLS` or `DJANGO_EMAIL_USE_SSL`, and `DJANGO_DEFAULT_FROM_EMAIL`. Set `DJANGO_CACHE_BACKEND` and `DJANGO_CACHE_LOCATION` to a shared cache service before enabling multi-worker login throttling or email-code sign-in. The local development defaults are intentionally limited to localhost.

With `DJANGO_DEBUG=True`, startup rejects non-local `DJANGO_ALLOWED_HOSTS` so a public hostname cannot accidentally run with debug pages and insecure cookie/HTTPS settings. Keep `DJANGO_DEBUG=True` only for local development. When `DJANGO_DEBUG=False`, startup rejects missing `DJANGO_ALLOWED_HOSTS`, development-only console/locmem/dummy email backends, and process-local/dummy cache backends. These checks prevent a production process from silently using development defaults; they do not configure email, cache, payment processing, malware scanning, or backups.

Collect static assets during deployment with `python manage.py collectstatic --noinput`; `STATIC_ROOT` defaults to the project `staticfiles` directory and can be overridden with `DJANGO_STATIC_ROOT`. Serve that directory through the production web server or a static-file service. Keep private deliverables outside the public media URL and configure backups for the database and uploaded files.

## Render deployment

The repository includes a Render Blueprint in `render.yaml`. It provisions a Python web service and PostgreSQL database, uses the shared database cache, and runs migrations and static collection through `build.sh`.

In the Render Dashboard, create or update the Blueprint using this repository. Before deployment, set the secret email and SMS values requested by the Blueprint. The SMTP host and credentials, Twilio account/SMS sender, and Django secret are deployment secrets and must not be committed. The public registration flow requires exactly one of `TWILIO_MESSAGING_SERVICE_SID` or `TWILIO_FROM_NUMBER`.

M-Pesa and OpenAI values are optional. M-Pesa remains disabled until all required Daraja credentials and its public HTTPS callback origin are configured. OpenAI only activates when an API key is provided.

Public uploads use `DJANGO_MEDIA_ROOT` and private deliverables use `DJANGO_PRIVATE_MEDIA_ROOT`. Both default to filesystem directories inside the application when environment variables are omitted. On Render Free, files written to these directories are ephemeral and can be lost during redeployments or restarts. Mount Render persistent disks and set both variables to directories inside the mounts, or configure a durable object-storage provider, before relying on uploaded files or private deliverables. Set `DJANGO_SERVE_MEDIA=True` only for public `MEDIA_ROOT` files; private deliverables continue to use authorization-controlled download views.
