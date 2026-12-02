# Barangay Connect

Barangay Connect is a Django web platform for a pilot barangay that moves essential barangay services online.

- **Project Development 1 (Standard Features):** Resident registration, case-insensitive email or username sign-in, sign-out, role-specific dashboards (Resident and Admin/Staff), and user profile viewing, editing, and profile photo upload.
- **Project Development 2 (Core Feature – Vertical Slice):** **Online Document & Service Requests** with real-time status tracking, activity history logs, resident CRUD, and Admin/Staff review queue management backed by PostgreSQL/Supabase.
- **Project Development 3 (Hardening of Core Features):** Server-side validation and business-rule hardening, custom `403`/`404`/`500` error pages, CSRF/XSS/security-header hardening, database `CheckConstraint`s & `select_related` optimization, fast local test database defaults (`ISS-03`), and an expanded Django automated test suite.
- **Full SDD Core Feature Suite:** **Community Concern Reporting** (`concerns`), **System Announcements & In-App Notifications** (`announcements`), **Records & History Logbook** (`records`), and **Reporting & Analytics Dashboard** (`analytics`), each implemented, hardened, and tested on dedicated feature branches.

See the [Project Development 3 Hardening Report](docs/BarangayConnect-Oliveros-Rov-G7-PD3.pdf) and [Project Development 2 Completion Report](docs/BarangayConnect-Oliveros-Rov-G7-PD2.pdf) for full architecture notes, hardening evidence, test results, branch/PR history, and evaluator test accounts.

## Core Feature: Online Document & Service Requests

Residents can request standard barangay documents online without waiting in line at the barangay hall, while barangay officials/staff process incoming applications through a dedicated review queue.

### Supported Document Types
- Barangay Clearance
- Certificate of Indigency
- Certificate of Residency
- Barangay Business Clearance
- First-Time Jobseeker Certificate

### Role-Based Capabilities & Routes

| Role | Route | Capabilities |
|---|---|---|
| Resident | `/dashboard/resident/` | View request summary counts, recent submissions, and quick actions alongside profile details |
| Resident | `/requests/` | View own requests only (BR-05), filter by status, and search by document type, purpose, or reference code (`REQ-YYYY-NNNN`) |
| Resident | `/requests/new/` | Submit a new document request (defaults to `Pending`, BR-01 & BR-03) with validation for required fields, purpose length, 1–5 copies, and no duplicate active `Pending` request of the same type |
| Resident / Staff | `/requests/<id>/` | View full request details, real-time processing stepper (`Pending` → `Approved` → `Completed`, or `Rejected`), staff remarks, and chronological `DocumentRequestLog` timeline |
| Resident | `/requests/<id>/edit/` | Edit own request details while status is still `Pending` |
| Resident | `/requests/<id>/delete/` | Cancel and permanently delete own `Pending` request via confirmation page |
| Admin / Staff | `/dashboard/admin/` | View live pending queue counts, oldest pending requests, and resident account enrollment chart |
| Admin / Staff | `/requests/manage/` | View all residents' requests (BR-04), filter by status or document type, and search by resident name, email, username, purpose, or reference code |
| Admin / Staff | `/requests/<id>/review/` | Update request status following BR-03 transitions (`Pending` → `Approved` / `Rejected` / `Completed`; `Approved` → `Completed` / `Rejected`) with staff remarks (required when rejecting) and automatic audit logging |
| Admin / Staff | `/requests/<id>/remove/` | Permanently remove `Rejected` records via confirmation page while preserving `Approved` and `Completed` records for audit integrity |
| Resident | `/concerns/` & `/concerns/new/` | Report community issues with mandatory description, sanitized photo attachment, and location tag (BR-01, BR-02), track real-time resolution (`Pending` → `In Progress` → `Resolved` / `Dismissed`, BR-07), and edit/cancel own `Pending` reports (BR-05) |
| Admin / Staff | `/concerns/manage/` & `/concerns/<id>/review/` | Inspect photo evidence and location tags, update concern resolution status (BR-04, BR-07) with automatic `resolved_at` timestamp capture, and remove `Dismissed` records |
| Resident / Staff | `/announcements/` & `/announcements/notifications/` | Browse official barangay announcements (Admin/Staff-only publishing/editing/removal per BR-04) and manage personal in-app notifications triggered by announcements and request/concern status changes |
| Admin / Staff | `/records/` & `/records/export/` | Search, filter, paginate, and export (formula-safe CSV) the digital audit logbook capturing transactions across accounts, documents, concerns, and announcements |
| Admin / Staff | `/analytics/` & `/analytics/export/` | View strictly staff-only (BR-06) Chart.js visualizations and KPI summaries for document demand by type, average concern resolution turnaround time, concern hotspots, and 6-month user registration trends |

### Database Models
- **`documents.DocumentRequest`**: Stores `user` (`ForeignKey` → `accounts.User`), `document_type`, `purpose`, `copies` (DB `CheckConstraint` 1–5), `notes`, `status` (default `'Pending'`), `reviewed_by` (`ForeignKey` → `accounts.User`, nullable), `staff_remarks`, `created_at`, `updated_at`, and `processed_at`, plus a PostgreSQL partial `UniqueConstraint` preventing duplicate `Pending` requests per `(user, document_type)`.
- **`documents.DocumentRequestLog`**: Stores `request` (`ForeignKey` → `DocumentRequest`), `changed_by` (`ForeignKey` → `accounts.User`), `previous_status`, `new_status`, `note`, and `changed_at` for real-time tracking history.

## Local Setup

Use Python 3.12 or newer, Node.js, and a PostgreSQL database (local PostgreSQL or a Supabase PostgreSQL project).

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Paste the generated secret key into `DJANGO_SECRET_KEY` in `.env` and fill in your PostgreSQL/Supabase connection settings (`POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`). For Supabase, set `POSTGRES_SSLMODE=require`. Keep `DJANGO_DEBUG=True` for local HTTP development. Never commit `.env` (it is listed in `.gitignore`).

Build the frontend bundle (self-hosted fonts and interactive scripts):

```powershell
npm.cmd ci
npm.cmd run build
```

Apply database migrations, create an Admin superuser, and start the development server:

```powershell
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py createsuperuser
.\venv\Scripts\python.exe manage.py runserver
```

### Using the Application
- Open [Barangay Connect](http://127.0.0.1:8000/) for the public showcase home page.
- Register a Resident account at `/register/` or sign in with email or username (case-insensitive) at `/login/`.
- Residents are routed to `/dashboard/resident/` and can submit/track document requests at `/requests/`.
- Superusers and accounts with **Staff status** enabled in Django administration (`/admin/`) are routed to `/dashboard/admin/` and manage incoming requests at `/requests/manage/`.
- Profiles are available at `/profile/` and editable at `/profile/edit/` (including profile photos up to 5 MB).

## Interactive Frontend

The frontend uses server-rendered Django templates, plain CSS, and lightweight JavaScript (no React), styled with a bright daylight **CIT University Maroon & Gold** civic design system (see [DESIGN.md](DESIGN.md) and [docs/design-system.md](docs/design-system.md)). The `esbuild` pipeline bundles only `Alpine.js`, `Chart.js` (lazy-loaded on the Admin dashboard), and the self-hosted `Manrope Variable` font. Forms, navigation, status filters, and document workflows remain fully usable without JavaScript and respect `prefers-reduced-motion`.

## Verification & Tests

Run Django system checks and the full automated test suite (43 tests covering `accounts` standard features and `documents` core feature CRUD, server-side validation, business rules, role/ownership access control, CSRF/XSS protection, custom `403`/`404`/`500` error pages, database constraints, atomic rollbacks, and query optimization):

```powershell
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py test
```

Or with your virtual environment activated:

```bash
python manage.py test
```

By default, `manage.py test` runs against a fast local in-memory SQLite test database (completing in ~5 seconds instead of waiting on remote Supabase latency). To run the test suite directly against PostgreSQL, set `DJANGO_TEST_USE_POSTGRES=True` (or `DJANGO_TEST_DATABASE_URL`) in `.env` or your shell environment:

```powershell
$env:DJANGO_TEST_USE_POSTGRES = "True"
.\venv\Scripts\python.exe manage.py test
```

For end-to-end Playwright browser tests (build the frontend assets first):

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\venv\Scripts\python.exe -m playwright install chromium
.\venv\Scripts\python.exe manage.py test browser_tests.accounts_ui browser_tests.documents_ui
```

To use an installed Microsoft Edge instead of downloading Chromium, set `$env:PLAYWRIGHT_CHANNEL = 'msedge'`.

## Deploying to Render

This repository includes a two-stage [Dockerfile](Dockerfile) (Node.js frontend build + Python 3.14 / Gunicorn / WhiteNoise runtime) and a [render.yaml](render.yaml) Blueprint for Render.

1. Push your branch (or merge into `main`) on GitHub.
2. In Render, create a new **Web Service** with **Runtime: Docker** (or create a **Blueprint** using `render.yaml`).
3. Configure Environment Variables in Render:
   - `DJANGO_DEBUG`: `False`
   - `DJANGO_SECRET_KEY`: a fresh random secret key (do not reuse your local `.env` key)
   - `DATABASE_URL`: your staging PostgreSQL connection URL (for **Supabase**, use the IPv4 **Session Pooler** connection string on port `5432`, not the IPv6-only direct host), **or** set `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`
   - `POSTGRES_SSLMODE`: `require`
   - `DJANGO_ALLOWED_HOSTS` / `DJANGO_CSRF_TRUSTED_ORIGINS`: optional for Render's default `*.onrender.com` URL (auto-configured from `RENDER_EXTERNAL_HOSTNAME`); set them if you attach a custom domain.
   - `DJANGO_ADMIN_URL`: optional custom Django Admin path prefix (defaults to `admin/`; set a private path such as `console-9a2f/` to return `404` at `/admin`). Note that Django Admin is strictly restricted to authenticated superusers via the unified `/login/` flow (non-superusers receive `403`).
4. Deploy. On startup, the container runs `python manage.py migrate --noinput` and starts Gunicorn on `$PORT`.
5. Create an Admin superuser once against your staging database (Render's free plan does not include an interactive Shell tab, so run `manage.py createsuperuser` from your machine pointed temporarily at the staging `DATABASE_URL`).
