# Barangay Connect

**Live Deployment:** https://barangayconnect-6heu.onrender.com/  
**Final SRS:** [BarangayConnect-Oliveros-Rov-G7-SRS.pdf](docs/BarangayConnect-Oliveros-Rov-G7-SRS.pdf)

Barangay Connect is a deployed, security-hardened Django web platform for a pilot barangay that moves essential barangay services online.

- **Project Development 1 (Standard Features):** Resident registration, case-insensitive email or username sign-in, sign-out, role-specific dashboards (Resident and Admin/Staff), and user profile viewing, editing, and profile photo upload.
- **Project Development 2 (Core Feature – Vertical Slice):** **Online Document & Service Requests** with real-time status tracking, activity history logs, resident CRUD, and Admin/Staff review queue management backed by PostgreSQL/Supabase.
- **Project Development 3 (Hardening of Core Features):** Server-side validation and business-rule hardening, custom `403`/`404`/`500` error pages, CSRF/XSS/security-header hardening, database `CheckConstraint`s & `select_related` optimization, fast local test database defaults (`ISS-03`), and an expanded Django automated test suite.
- **Full SDD Core Feature Suite:** **Community Concern Reporting** (`concerns`), **System Announcements & In-App Notifications** (`announcements`), **Records & History Logbook** (`records`), and **Reporting & Analytics Dashboard** (`analytics`), each implemented, hardened, and tested on dedicated feature branches.
- **Project Development 4 (Production Deployment & Final SRS):** Public HTTPS deployment on **Render** (Docker + Gunicorn + WhiteNoise) connected over SSL to **Supabase PostgreSQL 17** (with Row Level Security locked down on all 18 `public` tables), unified `/login/` admin hardening, brute-force throttling + strict CSP, and the as-built Final SRS.

See the [Final Software Requirements Specification (SRS)](docs/BarangayConnect-Oliveros-Rov-G7-SRS.pdf), [Project Development 3 Hardening Report](docs/BarangayConnect-Oliveros-Rov-G7-PD3.pdf), and [Project Development 2 Completion Report](docs/BarangayConnect-Oliveros-Rov-G7-PD2.pdf) for full requirements, architecture, ERD, data dictionary, hardening evidence, and test results.

## Live Deployment & Test Accounts

- **Deployment Link:** https://barangayconnect-6heu.onrender.com/
- **Health Check:** https://barangayconnect-6heu.onrender.com/healthz/

> **Note for Evaluators:** Render's free tier spins down after inactivity. The very first visit to the deployment link may take ~30–45 seconds to wake up; subsequent pages load immediately. Both test accounts below are active in the hosted Supabase database with sample document requests already pre-loaded.

| Role | Username | Email | Test Password | Landing Portal |
|---|---|---|---|---|
| **Admin / Staff** | `staff_demo` | `staff.demo@barangayconnect.local` | `StaffTest#2026` | `/dashboard/admin/` |
| **Resident** | `resident_demo` | `resident.demo@barangayconnect.local` | `ResidentTest#2026` | `/dashboard/resident/` |

Sign in at https://barangayconnect-6heu.onrender.com/login/ using either the **Username** or **Email** above.

## Core Features & Capabilities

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
- **`accounts.User` & `accounts.ProfilePhoto`**: Custom user accounts with case-insensitive unique `email` and `username` constraints (BR-08), `full_name`, `contact_number`, role flags (`is_staff`, `is_superuser`), and sanitized `256x256` JPEG profile photo binaries.
- **`documents.DocumentRequest` & `documents.DocumentRequestLog`**: Online certificate requests (`REQ-YYYY-NNNN`), `CheckConstraint`s (1–5 copies, non-empty purpose, valid status), partial `UniqueConstraint` preventing duplicate active `Pending` requests per `(user, document_type)`, and chronological status history logs.
- **`concerns.ConcernReport` & `concerns.ConcernReportLog`**: Community issue reports (`RPT-YYYY-NNNN`) enforcing mandatory description, location tag, and EXIF-stripped JPEG photo evidence (`BR-02`), `resolved_at` timestamp constraints (`BR-07`), and chronological status logs.
- **`announcements.Announcement` & `announcements.Notification`**: Staff-authored official notices with pinning and transactional per-user in-app notifications (`link_url` sanitized to relative internal paths).
- **`records.ActivityLog`**: Staff-only cross-module audit trail with denormalized actor snapshots across Accounts, Documents, Concerns, and Announcements.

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

The frontend uses server-rendered Django templates, plain CSS, and lightweight JavaScript (no React), styled with a bright daylight **CIT University Maroon & Gold** civic design system (see [DESIGN.md](DESIGN.md) and [docs/design-system.md](docs/design-system.md)). The `esbuild` pipeline bundles only `Alpine.js`, `Chart.js` (lazy-loaded on the Admin and Reporting & Analytics dashboards), and the self-hosted `Manrope Variable` font. Forms, navigation, status filters, and document workflows remain fully usable without JavaScript and respect `prefers-reduced-motion`.

## Verification & Tests

Run Django system checks (including production deployment security checks) and the full automated test suite (**68 tests** across `accounts` (21), `documents` (24), `concerns` (10), `announcements` (6), `records` (4), and `analytics` (3) covering standard features, all core workflows, BR-01 through BR-08, role/ownership access control, auth throttling, strict CSP/CSRF/XSS protection, custom `403`/`404`/`500` error pages, database constraints, atomic rollbacks, and query optimization):

```powershell
.\venv\Scripts\python.exe manage.py check
$env:DJANGO_DEBUG = "False"; .\venv\Scripts\python.exe manage.py check --deploy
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

For end-to-end Playwright browser tests (**9 tests** across `accounts_ui`, `documents_ui`, and `core_features_ui`, verifying live UI workflows, Chart.js rendering, photo upload, reduced motion, zero console/CSP errors, and zero 390px mobile overflow; build frontend assets first):

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\venv\Scripts\python.exe -m playwright install chromium
.\venv\Scripts\python.exe manage.py test browser_tests.accounts_ui browser_tests.documents_ui browser_tests.core_features_ui
```

To use an installed Microsoft Edge instead of downloading Chromium, set `$env:PLAYWRIGHT_CHANNEL = 'msedge'`.

## Deployment Steps Followed (Render + Supabase)

This repository deploys cleanly from the `main` branch via a two-stage [Dockerfile](Dockerfile) (Node.js 24 esbuild frontend build + Python 3.14 / Gunicorn / WhiteNoise runtime running as non-root `appuser`) and a [render.yaml](render.yaml) Blueprint.

1. **Provisioned Hosted PostgreSQL on Supabase:** Created the `BarangayConnect` Supabase PostgreSQL 17 project (`ap-northeast-1`) and copied its IPv4 **Session Pooler** connection string (`port 5432`) for Render compatibility with SSL (`POSTGRES_SSLMODE=require`).
2. **Configured Production Django Settings:** Hardened `barangay_connect/settings.py` so `DJANGO_DEBUG=False` activates `SECURE_PROXY_SSL_HEADER`, HTTPS redirects (exempting `/healthz/`), 1-year HSTS, `HttpOnly`/`Secure` session & CSRF cookies, strict `Content-Security-Policy` + `Permissions-Policy` + `X-Frame-Options: DENY`, WhiteNoise compressed static asset serving (`collectstatic --noinput` baked into the Docker image), and automatic `RENDER_EXTERNAL_HOSTNAME` binding for `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`.
3. **Connected Render Web Service to `main`:** Created a Render Web Service linked to `BarangayConnect-Oliveros-Rov-G7` (`branch: main`, `Runtime: Docker`, health check path `/healthz/`) and set production environment variables in Render's dashboard (never committed to Git):
   - `DJANGO_DEBUG=False`
   - `DJANGO_SECRET_KEY` (generated unique production secret)
   - `DATABASE_URL` (Supabase IPv4 Session Pooler URI)
   - `POSTGRES_SSLMODE=require`
   - Optional: `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` (auto-populated from `RENDER_EXTERNAL_HOSTNAME`), and `DJANGO_ADMIN_URL` (optional custom prefix; `/admin/` is already restricted strictly to authenticated superusers via unified `/login/`).
4. **Deployed & Applied Migrations:** Triggered the Render Docker build from `main`. On container startup, `Dockerfile` automatically executes `python manage.py migrate --noinput` against Supabase PostgreSQL and launches `gunicorn barangay_connect.wsgi:application --bind 0.0.0.0:$PORT`.
5. **Hardened Supabase Database Security:** Enabled default-deny Row Level Security (RLS) on all **18 / 18** tables in the `public` schema, revoked all PostgREST `anon` and `authenticated` table/sequence grants (plus `ALTER DEFAULT PRIVILEGES`), and confirmed **0 Critical / 0 Warning** issues in Supabase Security Advisor.
6. **Provisioned Evaluator Accounts & Verified Live HTTPS:** Created the Admin Superuser and dedicated `staff_demo` / `resident_demo` evaluator accounts against the hosted Supabase database, then verified live over HTTPS at https://barangayconnect-6heu.onrender.com/ (custom branded `404` page, `/healthz/` returning `ok`, 15/15 static assets `200 OK`, role-based portals, security headers, and zero console/CSP errors).
