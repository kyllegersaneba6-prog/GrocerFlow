# GrocerFlow

A local Python Reflex application foundation for a role-based inventory and order
system. Phases 1–6 provide SQLAlchemy models, SQLite migrations, labeled sample
inventory, password authentication, persisted sessions, role-protected routes,
Admin inventory CRUD, a User catalog and session-isolated cart, atomic order
checkout with stock updates and private order history, and Admin order status
management with cross-session order/inventory invalidation.

See [Structure.md](Structure.md) for the current package and project directory
map. For a classroom setup, test-account procedure, six-minute walkthrough, and
submission checklist, see the [Classroom Assessment Guide](CLASSROOM_ASSESSMENT_GUIDE.md).

## Requirements

- Windows 11 PowerShell
- Python 3.11 through 3.14 (the current development environment uses Python 3.14.7)
- Node.js 22.22 or newer for the Reflex frontend toolchain

The project pins Reflex to the installed community release, `0.10.0`. Its
database extra supplies Alembic; `aiosqlite` is declared explicitly for the
async SQLite engine. Passwords use Python's standard-library scrypt implementation
with an independent random salt per account; no external authentication service
or fixed credentials are included.

## Set up in PowerShell

From the project root:

```powershell
$python = Join-Path $env:LOCALAPPDATA 'Python\bin\python.exe'
if (-not (Test-Path $python)) { $python = (Get-Command python).Source }
& $python --version
& $python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

If PowerShell blocks virtual-environment activation, allow it for the current
terminal only, then activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

The default database is `inventory.db` in the project root. The `.env` file can
override `DATABASE_URL` and `ASYNC_DATABASE_URL`; both URLs must address the same
SQLite file. Do not commit `.env`.

## Initialize the database

The repository already includes the Alembic migration directory and migration
files. Apply them to the SQLite database configured in .env:

~~~powershell
$env:PYTHONIOENCODING = 'utf-8'
reflex db migrate
reflex db status
~~~

Do not run reflex db init during normal setup; that command initializes a
migration environment and this project already has one. On later model changes,
create a migration with reflex db makemigrations --message "describe the schema change"
and review it before running reflex db migrate. Never reset or delete a database
that may contain assessment or project work.

The models use SQLAlchemy async sessions and do not use the deprecated Reflex
rx.Model or rx.session() APIs.

## Create local accounts

Create the first admin interactively after applying migrations. The bootstrap
prompts for the username, optional email, and password twice; the password is
not accepted as a command-line argument and is never written to the repository.
The command refuses to create another admin after the first one exists:

```powershell
python -m inventory_order.scripts.bootstrap_admin
```

Public self-registration is available at `/register`; every account created there
gets the `user` role on the server. Admin signup is never public. For a local
demo that should create the User before opening the browser, the interactive CLI
remains available:

```powershell
python -m inventory_order.scripts.create_demo_user
```

Passwords must be 12–256 characters. Sessions are persisted in SQLite using only
a SHA-256 digest of the Reflex server-provided per-tab client token. The session
expires after 8 hours absolute or 30 minutes idle; logout revokes it in the
database. Every protected page-load and Admin/User event reloads the account and
role from the database. Browser-facing role/status variables are presentation
only and are never used as authorization evidence.

## Add explicitly labeled sample inventory

After migrating the database, this command inserts three sample products if
their SKUs are not already present. It does not create users or credentials.

```powershell
python -m inventory_order.scripts.seed_sample_inventory
```

## Run tests and launch

```powershell
python -m pytest -q
reflex run
```

The app is available at <http://localhost:3000/login>. `/admin`, `/admin/inventory`,
`/admin/stock-history`, `/admin/suppliers`, `/admin/orders`, `/user`, `/user/orders`,
and `/user/account` are guarded by server-side page-load
checks. The Admin inventory page supports product search and stock/activity filters,
create/edit, stock changes, and confirmed remove/archive actions. The User shop page
shows active products with available stock, current PHP prices, search, and add-to-cart
controls. Cart quantities are stored in the signed-in Reflex client state; every cart
action rechecks the product against SQLite and recalculates exact centavo totals.
Checkout rechecks price and stock in a transaction, creates immutable order-line
snapshots, and decrements stock atomically. A changed price requires the User to
review the updated total and confirm again. Duplicate submissions use a unique
server-generated checkout key. `/user/orders` only loads orders for the authenticated
User. Checkout creates an order only; no payment is processed.
On `/user/orders`, a User can print an individual order receipt; only that
User-owned order is included in the print view. Admins can export all order lines
and their saved PHP price snapshots as a CSV report from `/admin/orders`.
Users can cancel only their own Pending orders, and Admins can cancel any Pending
order from `/admin/orders`. Cancellation confirmation clearly states that the
saved quantities return to inventory. The order cancellation flag, product stock
restoration, and stock movement records commit together; processing and completed
orders cannot be cancelled. Cancelled orders remain in history, exports, and stock
audit records, while the sales dashboard excludes them from order-value totals.

Users can submit one return/refund request for an owned, completed, non-cancelled
order. Admins can review requests in the Return/Refund queue, approve them, or
reject them with a required reason; the decision and reviewer are recorded. This
is an order-history workflow only: checkout does not collect payment, and approving
a request does not move money or return stock automatically.

Each new checkout also records its initial Pending status, and every later Admin
status change or User/Admin cancellation adds an immutable status-history entry
with its UTC time, username snapshot, and role in the same database transaction.
Existing orders receive a migration-time snapshot of their current status. Earlier
status changes and their actors cannot be reconstructed when the previous database
did not record them.

The Admin **Suppliers & receiving** page stores supplier contacts and records a
delivery with one or more product quantities, an optional supplier reference, and
notes. Saving a delivery atomically creates its receipt, increases product stock,
stores before/after quantity snapshots, and adds an entry to stock movement history.
Supplier and receipt records are retained; inactive suppliers cannot be selected for
new deliveries. The stock history table is additive and starts recording changes
after its migration; earlier stock values are not backfilled as invented receipts.

Admin order and inventory views subscribe to a Reflex `rx.SharedState` feed that
contains only an integer revision. After checkout or User cancellation commits, the
authenticated User's server-side handler verifies ownership of the saved order and
increments that revision. Admin order-status and cancellation handlers also
recheck Admin role before publishing. Each Admin client rechecks its role and
requeries orders/products from SQLite through async computed variables. Customer
names, order lines, prices, and inventory balances are never put in shared state.
There is no polling fallback.
Cross-session browser verification should use separate Admin and User browser
profiles; the local visibility latency target is two seconds and must be measured
during acceptance.

The User-facing web pages use responsive layouts, touch-sized controls, scrollable
mobile navigation, and iOS safe-area spacing for phone browsers such as Android
Chrome and iOS Safari. This is a browser-based Reflex app, not an installable native
mobile application.

Admin order cards show the customer, snapshot line items, totals, created/updated
timestamps and status. Admin status choices are Pending, Processing and Completed;
changing a status never restocks products. Successful cancellation publishes the
same minimal shared invalidation after its transaction commits, so Admin orders,
inventory, and stock history requery the updated database state.

### Two-browser sync acceptance check

1. Initialize/migrate the local database, bootstrap an Admin, create a User, add a
   product with known stock, and run `reflex run`.
2. In one normal browser profile, sign in as Admin and open `/admin/orders` and
   `/admin/inventory`. Record the product's starting stock.
3. In a separate browser profile (for example, a private/incognito window), sign
   in as User, add a known quantity of that product, and confirm checkout.
4. Start a stopwatch at the User's checkout success message. Stop it when the new
   order appears in the already-open Admin order list; record elapsed milliseconds.
   Verify its customer, item snapshot, total, timestamp and Pending status. Verify
   the already-open Admin inventory view shows stock reduced by exactly the
   purchased quantity and recalculates the stock badge. Target: ≤2 seconds.
5. Change the order status as Admin, verify the order updates, then try the User
   account against the Admin route and confirm it is denied.

This is a manual acceptance procedure. Automated tests cover persisted data, stock
accuracy, notification authorization and Admin event authorization, but do not
replace the two-profile browser latency measurement.

New products use configurable stock thresholds from `.env`:

```dotenv
DEFAULT_LOW_STOCK_THRESHOLD=5
DEFAULT_OVER_STOCK_THRESHOLD=100
```

The defaults mark stock 0 as **Out of stock**, 1 through the low threshold as
**Low stock**, values above low and below overstock as **Normal**, and stock at
or above the overstock threshold as **Overstock**. Each product stores its own
thresholds, so later configuration changes affect new products only. Products
referenced by order items are archived when removed; unreferenced products are
permanently deleted.

## Data model

- `User`: normalized username/email, password-hash storage, role and active flag.
- `Product`: normalized unique SKU, PHP price in integer centavos, nonnegative
  stock in whole units, per-product low/overstock thresholds, active/archive
  flag, description, and an optional free-text category. Fractional weight or
  volume quantities and a separate category registry are not part of this schema.
- `Order`: user reference, order number, controlled status, integer total and a
  unique server-generated checkout key for idempotent checkout retries.
- `OrderItem`: product/order references and immutable SKU, name and price
  snapshots.

Prices are stored as centavos, not floating-point values. Product inputs are
bounded to SQLite's signed 64-bit integer range; an order whose line or aggregate
total exceeds that range is rejected and its stock changes roll back. Orders
retain line-item SKU/name/price snapshots, so later catalog changes do not rewrite
order details.
