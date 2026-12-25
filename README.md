# Systivora OS

Private internal platform for Systivora Systems. Django modular monolith; backend first.

## Run with Docker (Windows PowerShell)
Start Docker Desktop, then:

    cd backend
    copy .env.example .env
    # edit .env: set DJANGO_SECRET_KEY (long random text) and POSTGRES_PASSWORD
    docker compose up --build -d
    docker compose ps
    docker compose exec api python manage.py createsuperuser

- Health: http://localhost:8000/api/v1/health/ and /api/v1/health/ready/
- Admin: http://localhost:8000/admin/
- API schema (staff only): http://localhost:8000/api/v1/schema/

## Checks
    docker compose exec api pytest -p no:cacheprovider
    docker compose exec api ruff check --no-cache .
    docker compose exec api ruff format --check --no-cache .
    docker compose logs worker beat   # heartbeat runs every 60 seconds

## Stop
    docker compose down

## B1: identity and authorisation
- Session login: GET `/api/v1/auth/csrf/`, then POST `/api/v1/auth/login/` with the `X-CSRFToken` header.
- Also `/auth/logout/`, `/auth/me/`, `/auth/password-reset/` and `/auth/password-reset/confirm/`.
- Administration: `/api/v1/admin/users/`, `/roles/`, `/audit-logs/`.
- Seven roles are seeded with no permissions. A superuser assigns them in `/admin/`.
- In development, password reset emails appear in `docker compose logs api`.
- Production settings read `EMAIL_URL`, `DEFAULT_FROM_EMAIL` and `FRONTEND_URL`.

## B2: service catalog and company setup
- `/api/v1/company/`, `/services/`, `/capabilities/`, `/technologies/`, `/delivery-templates/`,
  `/packages/`, `/price-rules/`.
- All ten services are seeded as "discovery required" with no prices.
- To add a price: set the service's pricing model (fixed, range or hourly), then add a price rule.

## B3: leads and business intelligence
- `/api/v1/leads/` (plus `assign/`, `status/`, `evidence/`), `/lead-sources/`,
  `/prospecting/search-runs/`.
- CSV columns: name (required), website_url, phone, public_email, industry, city, country,
  address, source_reference. Limit: 1,000 rows and 1 MB.
- Duplicates (same domain, email or phone) are skipped; similar names are flagged for review.
- Without `leads.view_all`, users see only the leads they own.

## B4: website audit and service matching
- `POST /api/v1/website-audits/` with `{"lead": "<id>"}`, then GET it until the status is `completed`.
  List one lead's audits with `?lead=<id>`.
- Needs the `website_audit.run` permission to start and `leads.view` to read.
- Checks: loads, HTTPS, title, meta description, mobile viewport, contact options, broken links
  (up to 10 internal links). Failed checks are also saved as lead evidence.
- HTML only: JavaScript is not run and loading speed is not measured.
- Private and internal addresses and non-standard ports are refused.
- Limits: 20 audits per user per hour, one per lead every 10 minutes.
- Match scores are rule-based priorities, not probabilities.

## B5: CRM and pipeline
- `/api/v1/crm/contacts/`, `/crm/deals/`, `/crm/activities/`, `/crm/stages/`, `/crm/summary/`
  and `/api/v1/clients/`.
- A deal can only be created from a qualified lead, with one open deal per lead.
- Move a deal with `POST /api/v1/crm/deals/{id}/stage/` and `{"stage": "<id>"}`.
  Lost needs `lost_reason`.
- Won needs a value above zero and at least one service. It creates one client per business.
  A won deal cannot be moved or edited.
- Permissions `crm.*` and `clients.*` are not given to any role until you assign them.
- Summary totals are grouped by currency and are never added across currencies.

## B6: outreach
- Under `/api/v1/outreach/`: `templates/`, `campaigns/`, `messages/`, `suppressions/`.
- Steps: create a template and campaign, then `POST campaigns/{id}/drafts/`
  (`{"recipients": [{"lead": "<id>"}]}`), then `campaigns/{id}/approve/`
  (`{"messages": ["<id>"]}`), then `messages/{id}/send/`.
- Placeholders: `business_name`, `contact_name`, `city`, `industry`, `finding`, `sender_name`.
  `finding` uses the newest verified lead evidence; drafts are skipped if a fact is missing.
- Test mode is the default: emails appear in `docker compose logs worker` and are not delivered.
  Live sending needs `OUTREACH_LIVE=true`, `EMAIL_URL`, `DEFAULT_FROM_EMAIL` and an https
  `PUBLIC_API_URL`.
- Plain SMTP does not report replies or bounces. Record them with
  `POST messages/{id}/outcome/` (`replied`, `bounced`, `complaint`, `opt_out`)
  before approving a follow-up.
- Follow-ups are drafts that need approval unless the campaign turns that off.
- A failed message is not retried automatically.
- `webhooks/email/` accepts `{"id", "type", "message_id"}` signed with HMAC-SHA256 in
  `X-Signature`, using `OUTREACH_WEBHOOK_SECRET`. A provider adapter is still needed.
- Permissions `outreach.*` are not given to any role until you assign them.

## B7: proposals and quotations
- `/api/v1/proposals/`, `/proposals/{id}/versions/`, `/proposal-versions/{id}/`
  (`approve/`, `outcome/`, `pdf/`) and `/proposal-templates/`.
- Create with `{"deal", "title", "version": {"scope", "valid_until", "lines": [...]}}`.
- Currency defaults to the deal's (PKR). There is no currency conversion.
- Catalog price rules are guidance. Each line keeps a copy of the rule used.
  A discount, or a price or tax below the rule, needs `proposals.discount` to approve.
- Only drafts can be edited. A new version supersedes the earlier open ones.
- The app does not email proposals. Download the PDF, send it, then record `sent`,
  and later `accepted` or `rejected`.
- Accepting updates the deal's value and services. It does not mark the deal Won.
- The PDF uses a Latin font, so Urdu text does not render.
- Permissions `proposals.*` are not given to any role until you assign them.

## B8: clients and delivery
- `/api/v1/clients/`, `/client-onboarding/`, `/client-documents/`, `/projects/`
  (`tasks/`, `complete/`, `health/`), `/tasks/` (`work-logs/`, `?mine=true`),
  `/milestones/` (`approve/`), `/deliverables/` (`review/`), `/change-requests/` (`decide/`).
- Start a project with `POST /api/v1/projects/ {"deal": "<won deal id>"}`. Repeating it
  returns the same project.
  You need `projects.manage`, and either own the deal or have `projects.view_all`.
- Milestones and tasks come from each service's delivery template. A service with no
  template adds none.
- Completing a project needs all tasks done, milestones and deliverables approved and no
  open change request. It opens a 30-day bug-fix window.
- Deliverables and documents are links; file upload needs a storage choice.
- Never write passwords in onboarding notes.
- Permissions `projects.*`, `tasks.work` and `clients.manage` are not given to any role
  until you assign them.

## B9: finance and support
- `/api/v1/finance/invoices/` (`issue/`, `void/`, `payments/`, `pdf/`, `?overdue=true`),
  `/finance/payments/{id}/reverse/`, `/finance/expenses/` (`void/`) and `/finance/summary/`.
- Numbers (`INV-2026-0001`) are assigned at issue. Issued invoices cannot be edited.
- A payment needs a unique `idempotency_key`; repeating it records nothing new.
- Margin is invoiced amount without tax, minus expenses. Staff time is not included.
  Currencies are reported separately, with no conversion.
- This is not an accounting or tax filing system. Confirm tax rates and invoice wording
  with an accountant.
- `/api/v1/support/tickets/` (`comments/`) and `/support/maintenance-plans/`
  (`logs/`, `?renewing_within=30`).
- Coverage is suggested from the 30-day window and maintenance plans; changing it by hand
  needs a reason. A comment with `"is_internal": false` marks the first response. It does
  not send anything to the client.
- Permissions `finance.*` and `support.*` are not given to any role until you assign them.

## B10: AI and knowledge base
- `/api/v1/knowledge/articles/` (`approve/` with `{"version": n}`, `archive/`, `?search=`).
  Only approved articles are used by the AI. Any edit returns an article to draft.
- `POST /api/v1/ai/ask/` with `{"question": "..."}` answers from approved articles and lists them.
  Check the answer against its sources; the model can still be wrong.
- `POST /api/v1/ai/lead-brief/` with `{"lead": "<id>"}` writes an internal draft brief.
  Nothing is sent or changed automatically.
- `/api/v1/ai/requests/` is the history, with token counts.
- `AI_PROVIDER=mock` (default) calls no model. For real answers set `AI_PROVIDER`, `AI_MODEL`
  and `AI_API_KEY` in `.env`, then run `docker compose up -d --force-recreate`.
- With a real provider, article text, questions and business facts are sent to that company.
  Contact details are left out of lead briefs. Do not put passwords or secrets in articles.
- `AI_DAILY_LIMIT` is per user per UTC day. It is not a spending cap: set one at the provider.
- Permissions `knowledge.*` and `ai.*` are not given to any role until you assign them.

## B11: analytics and notifications
- `GET /api/v1/analytics/` lists the reports you may open. `GET /api/v1/analytics/<name>/`
  runs one. Optional `?start=2026-01-01&end=2026-12-31` (default: the last 365 days).
- With `analytics.view`: `pipeline`, `forecast`, `win-rate`, `sales-cycle`, `stalled-deals`
  (`?days=14`), `lead-funnel`, `outreach`, `proposals`, `delivery`, `workload`, `support`.
- With `analytics.view_finance`: `receivables`, `revenue`, `profitability`.
- Reports are company-wide: they ignore the "own records only" limits of other modules.
  `pipeline`, `forecast`, `delivery`, `receivables` and `profitability` show the position now
  and ignore the date range.
- Forecast "weighted" is deal value multiplied by confidence. Profitability does not cost
  staff time. Currencies are never added together.
- `/api/v1/notifications/` (`{id}/read/`, `read-all/`, `unread-count/`, `?unread=true`).
- `/api/v1/notification-preferences/`: GET, or PATCH `{"kind": "task_overdue", "email": true}`.
  In-app is on and email is off until the user changes it.
- Reminders run daily at 04:00 UTC and the briefing on Mondays at 04:15 UTC (`beat` service).
  In development, emails appear in `docker compose logs worker`.
- Permissions `analytics.*` are not given to any role until you assign them.
