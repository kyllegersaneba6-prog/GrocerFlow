# Classroom Assessment Guide

A concise setup and six-minute demonstration plan for the existing Inventory & Order System. This guide uses the community Reflex app, SQLite, and the repository's existing migrations.

## Windows 11 PowerShell setup

Open PowerShell in the repository root. Use a separate assessment database if the existing inventory.db may contain work you need to preserve:

~~~powershell
Set-Location 'C:\Users\Khaleel\Downloads\SYSTEM\IT_ELECTIVE4'

# Optional: isolate the classroom demo in assessment.db.
# Keep these two URLs pointed at the same file and use this PowerShell window
# for migrations, account creation, seeding, and reflex run.
$env:DATABASE_URL = 'sqlite:///assessment.db'
$env:ASYNC_DATABASE_URL = 'sqlite+aiosqlite:///assessment.db'

$python = Join-Path $env:LOCALAPPDATA 'Python\bin\python.exe'
if (-not (Test-Path $python)) { $python = (Get-Command python).Source }
& $python --version
if (-not (Test-Path '.\.venv\Scripts\python.exe')) {
    & $python -m venv .venv
}
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"

if (-not (Test-Path '.env')) { Copy-Item .env.example .env }

# The migration repository is already included. Apply it; do not reinitialize it.
$env:PYTHONIOENCODING = 'utf-8'
reflex db migrate
reflex db status
~~~

If PowerShell blocks activation, enable it for this terminal only, then activate again:

~~~powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
~~~

The optional assessment database is ignored by Git. If you omit the two URL overrides, the app uses inventory.db. Do not delete or reset an existing database. If you set URL overrides, keep them in the same shell for the account and seed commands below.

## Create test accounts and sample products

No demo username/password is shipped. Bootstrap the first Admin once; the command prompts for the username and password twice. The password is hidden while typing and must be 12–256 characters.

~~~powershell
python -m inventory_order.scripts.bootstrap_admin
~~~

Create a regular User through the public registration form at
`http://localhost:3000/register`. The form accepts a username, optional email,
and a password entered twice; the server always assigns the `user` role. No test
password is shipped. If you need a User before opening the browser, create one
with this interactive local-only CLI instead:

~~~powershell
python -m inventory_order.scripts.create_demo_user
~~~

Use temporary classroom-only credentials and keep them private. Never put passwords in commands, scripts, screenshots, source control, or this guide. Admin bootstrap refuses to create another Admin after one exists. Do not include a role field when testing signup; even if a caller forges one, the backend assigns only `user`.

Add the explicitly labeled sample inventory:

~~~powershell
python -m inventory_order.scripts.seed_sample_inventory
~~~

Seeding is repeatable: it adds missing sample SKUs and does not create accounts. On an empty database it adds Sample Rice Pack (₱325.00, stock 24), Sample Canned Beans (₱65.00, stock 7), and Sample Bottled Water (₱25.00, stock 0). The unavailable water is not shown as purchasable in the User catalog. Existing rows from an earlier seed run are preserved; the script does not rename or remove them.

## Regression check and launch

~~~powershell
python -m pip check
python -m pytest -q
reflex compile
reflex run
~~~

Open http://localhost:3000/login. Keep one normal browser profile signed in as Admin. Use a separate InPrivate/Incognito profile for the User session. The app creates orders and updates stock; it does not process payment.

## Installed versions observed for this project

These are the versions installed and resolved in the checked environment, not a claim that every Windows machine has them:

- Python 3.14.7; Reflex 0.10.0; SQLAlchemy 2.1.9; aiosqlite 0.22.1; Alembic 1.20.1; python-dotenv 1.2.4; pytest 9.2.0.
- Node.js 24.15.0; npm 11.12.1. This repository README requires Node.js 22.22 or newer.
- Frontend resolutions from reflex.lock: React/React DOM 19.3.0; React Router and @react-router/dev, fs-routes, node 8.4.0; Vite 8.3.2; @emotion/react 11.14.0; @radix-ui/react-form 0.1.16; @radix-ui/themes 3.3.0; autoprefixer 10.6.1; isbot 5.2.2; lucide-react 1.26.0; mergician 2.0.2; postcss 8.5.29; postcss-import 17.0.0; react-debounce-input 3.3.0; react-error-boundary 6.1.6; react-helmet 6.1.0; socket.io-client 4.8.4; sonner 2.0.8; universal-cookie 8.1.2.

Inspect the local environment with **python -m pip freeze** and **npm ls --prefix .web --depth=0**. The Python direct dependencies are pinned or bounded in pyproject.toml; reflex.lock records the resolved frontend packages.

## Six-minute demonstration walkthrough

Before class, create both local accounts, seed the sample products, and confirm the Admin and User passwords privately. Open /admin/orders and /admin/inventory in the Admin profile before checkout.

| Time | Demonstration |
|---|---|
| 0:00–0:45 | Sign in as Admin. Show the Admin dashboard and inventory/orders navigation. In the separate User profile later, try /admin/inventory directly and show that the User is denied or redirected. |
| 0:45–2:15 | In Admin inventory, add a product with a unique SKU such as CLASS-DEMO-001, price ₱150.25, stock 6, low threshold 5, and overstock threshold 100. Search for it, edit its details, and save. At stock 6 it is Normal. |
| 2:15–3:00 | Change its stock to 5 (Low stock), 100 (Overstock), and 0 (Out of stock); show each badge. Restore stock to 8 so the User can buy it. The default thresholds for new products are configurable in .env and saved per product. |
| 3:00–4:00 | In the separate private browser profile, sign in as User. Add two units to the cart and show the exact live total of ₱300.50. Adjust a quantity once to show the recalculation, then set it back to two. |
| 4:00–4:45 | Start checkout, review the current price/stock confirmation, and confirm. Show the order number and cleared cart. No payment is taken. |
| 4:45–5:30 | Return to the already-open Admin orders and inventory views. Without pressing Refresh, confirm the order, customer, snapshot price, total, Pending status, and stock reduction from 8 to 6. Measure from checkout success to both Admin views updating; the project target is at most 2 seconds. |
| 5:30–6:15 | As User, navigate directly to /admin/inventory and verify denial/redirect. Log out. If time remains, remove the purchased product as Admin; it should be archived, with its order snapshot still visible. |

Do not claim automatic sync passed unless the already-open Admin views update without a manual refresh in a separate authenticated browser profile. Record the observed latency or mark this acceptance step incomplete.

## Troubleshooting

- **PowerShell activation is blocked:** use the process-scoped execution-policy command above; it affects only the current PowerShell process.
- **pip cannot build/install the project:** confirm Python is within the repository's supported range (3.11–3.14) and package-index access is available. Do not change the Reflex pin to work around a network restriction.
- **Reflex/npm cannot fetch frontend packages:** the first Reflex compile/run may need access to the npm registry. Verify Node/npm are on PATH with **node --version** and **npm --version**; do not hand-edit reflex.lock.
- **npm reports EACCES fetching packages or EPERM writing its cache:** check network access to the npm registry and write access to the current user's npm cache. The sandboxed check in this environment failed that way; compile and launch succeeded when the registry/cache was available. Do not hand-edit reflex.lock.
- **Windows reports EBUSY or a locked Rolldown file:** stop the project Reflex process with Ctrl+C and wait for it to exit before running another Reflex command that uses .web. Retry **reflex compile**, then **reflex run**. Do not delete the database or blindly remove package-lock files. A previous local attempt encountered this lock error.
- **WebSocket/connection error or page stays on its loading shell:** use the default full-stack **reflex run** from the repository root in one terminal; do not separately launch frontend-only/backend-only processes for the classroom demo. Check that the terminal reports the app running and that ports 3000/8000 are not held by a stale project process. For more detail run **reflex run --loglevel debug**.
- **Migration status prints a Unicode error:** set **$env:PYTHONIOENCODING = 'utf-8'**, then run **reflex db status**. The repository already contains Alembic migrations, so normal setup is **reflex db migrate**; do not run **reflex db init** again.
- **Admin bootstrap says an Admin already exists:** use the existing authorized Admin account; bootstrap is intentionally one-time. Do not reset the database to get around it.
- **Sample products do not appear:** confirm the seed command ran against the same database URLs as the app; the seed command adds products only and never creates logins.

The app uses current async SQLAlchemy database sessions and a revision-only Reflex shared-state signal for cross-session invalidation. The Admin re-queries persisted data after the signal; customer/order contents are not placed in shared state. See the [Reflex CLI](https://reflex.dev/docs/api-reference/cli/), [installation](https://reflex.dev/docs/getting-started/installation/), and [self-hosting/WebSocket guidance](https://reflex.dev/docs/hosting/self-hosting/).

## Submission checklist and evidence

### Verified (latest code check: 2026-11-22)

- [x] Installed versions and resolved frontend dependencies recorded above.
- [x] `reflex db status`: both SQLite migrations are applied and the database is at head; no database reset was run.
- [x] `python -m pip check`: no broken requirements; `.venv\Scripts\python.exe -m compileall -q inventory_order tests`: completed without errors.
- [x] `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider`: 62 tests passed in 9.36 seconds, including public User signup, lost-checkout-acknowledgement recovery, numeric bounds/total-overflow rollback, category editing, and repeatable grocery seed behavior.
- [x] `.venv\Scripts\reflex.exe compile`: app compiled successfully in 32.787 seconds, including `/register` and bounded numeric inventory inputs.
- [x] Previous manual smoke (`reflex run`, 2026-11-21) returned HTTP 200 for `/login` and rendered the interactive “Welcome back” sign-in form. The current remediation did not repeat the browser smoke.
- [ ] This remediation did not launch a browser, visually exercise public signup, or measure two-profile sync latency; complete the live steps below.

### Optional for this assessment

- [ ] Add the labeled sample inventory; the application also works with Admin-created products.
- [ ] Show an Admin order status change or the archive-preserves-history behavior if time permits.
- [ ] Use an isolated assessment.db when you need to preserve existing local inventory.db data.

### Incomplete or must be demonstrated live

- [ ] Complete Admin CRUD and User cart/checkout in a stable browser session.
- [ ] Verify Admin and User are in two independent browser profiles.
- [ ] Verify order and exact stock update in the already-open Admin views without refresh; record latency.
- [ ] Complete the direct User-to-Admin route denial and logout steps in the browser.
- [ ] Walk through responsive layout, keyboard focus, and all success/error/loading/empty feedback states.
- [ ] Verify protected pages never reveal restricted content during auth loading; the final smoke stopped at the sign-in form and did not test authenticated page transitions.
- [ ] Retain network access to npm when Reflex needs to resolve frontend dependencies. The sandboxed attempt was blocked, while the allowed-network compile and run succeeded.
- [ ] Lint/format/type checking is not configured in this repository; only run and report these if such tooling is added.

For the six weighted rubric statuses and detailed test evidence, see [RUBRIC_CHECKLIST.md](RUBRIC_CHECKLIST.md). Automated state/service tests do not replace the two-profile sync demonstration.
