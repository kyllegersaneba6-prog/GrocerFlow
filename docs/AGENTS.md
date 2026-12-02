# AGENTS.md — Existing Python Reflex Grocery Inventory & Order System

## Purpose and authority
Continue and improve an **existing** locally runnable, role-based **Grocery Inventory & Order System** using **Python Reflex (`rx`)**. Optimize for the six criteria in the uploaded *Python Reflex Project Evaluation Rubric* (2 pages, 100 points). The rubric is the grading source of truth; the implementation defaults in this file are proposals, not additional rubric requirements.

Read `docs/AGENTS.md` before making changes. If `docs/CODEX_BUILD_PROMPTS.md` is present, use it as a reference, but **do not rerun the original 10-step build sequence** merely because the file lists it. The user reports that the original 10 Codex prompts were already completed; that is a progress report, **not proof that every rubric requirement passed testing**. **This is an existing project, not a greenfield app.** First inspect the repository, git status, configuration, database, migrations, existing UI, state and tests. Preserve working code and data; implement only missing rubric functionality. Do not silently switch from Reflex to a React/Vue/Django/Flask frontend or invent a separate frontend stack.

**Repository access:** The starter pack contains instructions and the rubric, NOT the user's source repository. Codex must run in the actual existing project folder. If no source files (e.g. `rxconfig.py`, application package) are found, stop and request the correct repository/folder rather than scaffolding an unrelated app.

## Confirmed project decisions (2026-11-21)
- **Starting point:** Continue the user's existing Reflex project. No `reflex init`, database reset, repository replacement, automatic dependency upgrade, or major architecture rewrite unless inspection proves it necessary and approval is obtained.
- **Domain:** Grocery store inventory and orders. Use grocery examples (rice packs, canned goods, beverages, pantry items), not generic electronics or school supplies.
- **Account policy:** Users can **self-register** through a public registration form. Every public registration receives the server-assigned `user` role only. Admin signup is never public; retain/protect the existing admin bootstrap/admin account mechanism.
- **Existing implementation prevails:** Keep the current database engine, model naming, route structure, authentication/session method, tested Reflex version, inventory data, and successful functionality where safe. Record conflicts and propose minimal migrations rather than replacing them.
- **Still open:** payment simulation, stock threshold policy, database/hosting preference if no database exists, order cancellation/restocking. Defaults below are reversible and do not supersede working code.
- **Development stage (reported by user, not independently verified):** Original 10 recommended Codex prompts are complete. Continue with audit, remediation, and verification (Phase 2), not project initialization.


## Current continuation strategy — Phase 2 (after the original 10 prompts)
The user's next work is an **evidence-based review of the existing implementation**, not another scaffold. This `docs/AGENTS.md` applies to Codex in the actual source repository and supersedes any older prompt that assumes features have not yet been built.

### Required first action: Prompt 11 — Read-only audit (Plan Mode)
1. Inspect repository structure, `git status`, active branches, Python/Reflex versions, database configuration/migrations, existing login/signup, Admin/User flows, cart, checkout, Admin order list, synchronization mechanisms, and tests.
2. Check each of the six rubric criteria using actual code and reproducible evidence. Create or update `docs/RUBRIC_CHECKLIST.md`, marking each item **pass**, **partial**, **fail**, or **not tested**. Do not infer a pass just because a page or event handler exists.
3. Identify blockers first: role bypass, cross-user data leakage, incorrect stock arithmetic, non-atomic checkout, broken routes, and synchronization requiring manual refresh.
4. Return a prioritized backlog with explicit files/functions, reproduction steps, test commands, risks, and a single recommended next build task. **Do not edit source code during this audit.**

### Continue only as necessary — prompts 12–16
- **Prompt 12 — Targeted remediation (Build):** Fix the highest-severity audit finding with minimal changes; add focused tests and run checks. Repeat only for remaining audit findings.
- **Prompt 13 — Grocery and auth validation (Build):** Verify Admin CRUD/stock badges, User self-registration, shopping cart, PHP totals, and order history. Implement only missing or broken behavior.
- **Prompt 14 — Cross-session sync (Build):** Validate a committed User checkout appears in a separately authenticated Admin browser session with revised stock and order details, without manual refresh. First inspect supported mechanisms for the pinned Reflex version. Measure visible latency; project target <=2 seconds, not a rubric threshold. Secure server-side authorization and persisted-data requery are mandatory. If a reliable push mechanism is not available, document a short-poll fallback and its limitations.
- **Prompt 15 — Full regression and hardening (Build):** Test invalid input, privilege escalation attempts, concurrent buyers, transaction rollback, session isolation, error states, and all six rubric criteria. Do not invent successful results.
- **Prompt 16 — Demonstration readiness (Plan):** Write concise setup, test, and two-browser demonstration steps based on verified behavior; record remaining limitations. Do not claim a grade is guaranteed.

**Phase-selection rule:** If the repository already passes a phase with convincing evidence, skip it. Address the next unresolved rubric criterion. If user decisions are still needed (e.g., fractional weight-based grocery inventory, order cancellation/restocking), retain the existing behavior and document the question instead of unilaterally changing the schema.

## Scorecard and definition of done
| Rubric criterion | Weight | Excellent-level acceptance criteria |
|---|---:|---|
| Authentication & Role Control | 20 | Real Admin and User accounts. Strict, session-based protection of routes, views **and server-side events**; no unauthorized data/flash of restricted content. |
| Admin Inventory (CRUD & Stock) | 25 | Admin can create, list, edit, and remove/archive products; change stock; state/UI stays in sync. Display dynamically computed low-stock and over-stock status badges. |
| User Cart & Checkout | 20 | User can browse products, add items, change/remove quantities, see immediately recalculated totals, and complete checkout with clean cart state and reliable feedback. |
| Real-Time Sync & Stock Update | 15 | Successful checkout accurately decrements stock and appears in a concurrently open Admin order view **without manual page refresh**. |
| Reflex Code Architecture | 10 | Components, states, database models, and business services are separate, modular, type-annotated, and readable. Use Reflex state and event handlers correctly. |
| UI/UX & Feedback | 10 | Responsive, intuitive pages using normal Reflex components; clear validation, loading indicators, empty states, badges, success/error toasts on all important actions. |

**Grade target:** 90–100 points (Exemplary). Do not mark a requirement complete until demonstrated with a test or reproducible manual verification. The rubric requires functionality, not screenshots alone.

## Baseline: preserve existing choices, fill only missing gaps
- **Application name (working):** Grocery Inventory & Order System; do not rename an existing package or application merely for branding.
- **Framework:** Keep the installed/pinned community Python Reflex version unless a specific compatibility or security issue requires a tested change. Inspect installed dependencies and version-appropriate official documentation before implementing state/database logic. Do not paste deprecated `rx.Model`/`rx.session()` patterns into a newer project; prefer supported database mechanisms for the actual version. Do not gratuitously migrate a working app.
- **Database:** Detect and preserve the database already configured (SQLite, PostgreSQL, or another supported local backend). If the project truly has no database, use SQLite for local/classroom development only after reporting the discovery. Preserve existing migrations, tables, and records. Do not require paid APIs/cloud services for rubric completion.
- **Authentication:** Keep working session/auth infrastructure when secure. Add **public User self-registration**, login and logout. Hash passwords using a reputable adaptive password hasher; validate/normalize emails, enforce unique accounts, and create all self-registered accounts as `user` on the backend. **Never accept role, is_admin, or permission values from a signup request.** Keep admin accounts restricted to an existing protected bootstrap or admin-only workflow. No hardcoded publicly known Admin credentials.
- **Currency:** Philippine peso (PHP), store prices as integer centavos (or exact Decimal), never floating-point currency arithmetic.
- **Inventory domain:** Grocery products with SKU (optional barcode if already supported), name, category (e.g. pantry, canned goods, snacks, beverages), description, PHP price, stock quantity, active flag, and optional unit label (piece/pack/bottle). Favor packaged goods and **integer stock quantities** for initial rubric scope; do not silently introduce fractional kg/liter stock or expiry/lot tracking. Preserve any existing grocery/unit features already in the project.
- **Stock thresholds (default only if absent):** low at 1–5 units, out of stock at 0, overstock at 100+ units, ideally configurable by product. Do not alter existing thresholds without reason; the rubric does not prescribe numbers.
- **Order status:** Pending/Processing/Completed and optional Cancelled with controlled restocking, if approved.
- **Environment:** Keep current local development workflow. Unless existing implementation says otherwise, use **order-only checkout** with no real payment gateway (payment is not required by the rubric).

## Architecture boundaries
Illustrative directory structure **only if already compatible with the repository** (adapt to actual package/paths; do not move existing files to match this drawing):

```text
docs/
  AGENTS.md
  CLASSROOM_ASSESSMENT_GUIDE.md
  CODEX_BUILD_PROMPTS.md
  README.md
  RUBRIC_CHECKLIST.md
  Structure.md
pyproject.toml / requirements.txt
rxconfig.py
<existing_reflex_package>/
  __init__.py
  <existing_app_entrypoint>.py          # App registration / routing
  db.py                       # Engine, async sessions, migrations setup
  models/                     # User, Product, Order, OrderItem, etc.
  services/                   # Authentication, inventory, checkout, orders
  state/                      # AuthState, InventoryState, CartState, OrderState
  pages/                      # Login, catalog, cart, admin inventory/orders
  components/                 # Shared shell, tables, product cards, badges
  utils/                      # Money formatting, validation
scripts/                      # Admin bootstrap, safe demo seeding
migrations/                   # If appropriate for selected ORM
static/ or assets/
tests/
```

- The **database is authoritative** for users, inventory, prices, orders, and order items. Do not use in-memory Python lists as permanent storage.
- The **session state** is for authentication identity and reactive UI; inventory and orders must persist across app restarts.
- Separate UI components from business logic and database access. Avoid a giant `State` class or giant `inventory_order.py`.
- Define typed service interfaces; validate user input at the event/backend layer even if the UI also validates it.
- Use the Python and Reflex version's documented APIs only; check migration guides when upgrading.
- Keep secrets and environment configuration out of source control; commit `.env.example`, not actual credentials.

## Business rules and security
1. Public signup creates a new active `user` account only after server-side validation. Normalize email addresses, handle duplicate email/username safely, confirm passwords on the form, enforce password length/strength, and store only password hashes. No role escalation, `admin` registration, mass assignment, or disclosure of existing users. Check the real project auth/session design before choosing libraries or adding new auth tables.
2. Every Admin route **and every Admin state/event mutation** checks authenticated role server-side, including direct or forged event calls. Guard sensitive data before rendering. A hidden button alone is not authorization.
3. User routes/events verify identity; a user can view only their own cart/order records. Never trust client-provided role, price, account ID, or stock balance.
4. Normalize and validate SKU uniqueness, product fields, quantity integers (>0), thresholds, nonnegative inventory, and price greater than or equal to zero.
5. Cart total = sum(server-authoritative current product price × requested quantity); update reactively on every cart action. At checkout, revalidate price/availability, notify on changes, and require explicit confirmation if the price changed since adding to cart.
6. Checkout must be **one atomic database transaction**: validate stock, create order + order items with price snapshots, and decrement inventory. Roll back all changes on error. Prevent negative stock and double submission, including two simultaneous shoppers purchasing the last unit.
7. If an item has historical orders, prefer an **archive/inactive** behavior over destructive deletion, while still offering the expected Admin delete/remove action and explaining the effect. Preserve order history.
8. Show out-of-stock, low-stock, normal, and over-stock statuses as appropriate, calculated from current stock and configured thresholds.
9. Validate bad and duplicate logins, expired/invalid sessions, empty cart, missing products, stale cart stock, and database errors. Return clear but non-sensitive error messages.
10. Admin can review incoming orders and manage their statuses; do not allow arbitrary stock edits via unvalidated user calls.
11. Security essentials: hash passwords, avoid insecure hardcoded credentials, rate-limit or throttle authentication attempts if feasible, protect against raw SQL injection by parameterization, and do not log credentials or secrets.


## Cross-session synchronization: required for 15 points
- A Reflex `rx.State` change is ordinarily client/session-scoped. **Do not mistake local reactivity for two-browser synchronization.**
- Use a supported, tested current Reflex mechanism for cross-client events (for example, carefully scoped `rx.SharedState` invalidation/notifications where available, with authorization), or another safe server-push implementation. A short polling interval may be used only as an explicitly documented fallback, and its latency must be measured.
- Persist the committed database order/stock changes **before** notifying other clients. Never use an untrusted browser event as a source of truth for stock updates.
- In two independent browser sessions (Admin and User), checkout and demonstrate that Admin order list and inventory reflect it without pressing Refresh. Target visible updates within 2 seconds locally; this timing is a project target, **not stated in the rubric**.
- Do not expose private customer, order, or authentication information through globally shared/public state; share minimal invalidation signals, then requery with authorization.

## UI / workflows
- Public login **and User registration** pages; after signup, a new User can sign in (or follow an explicitly tested safe auto-login flow); role-based redirect after login. Keep an existing home/landing page if one exists.
- **Admin:** existing dashboard with stock summary; searchable/filterable **grocery inventory** table; create/edit dialogs; delete/archive confirmation; stock badges; orders list/detail and order-status action; logout.
- **User:** public registration, login, grocery product catalog; product cards; add-to-cart; editable cart quantities; subtotal/total; checkout confirmation; order confirmation/history; logout.
- Buttons disabled during saving; feedback on success/failure. Confirm destructive operations. Include useful empty, loading, and validation states. Favor simple, readable, clean Reflex UI over unnecessary effects.
- Accessibility: labels, keyboard navigation, clear focus states, good contrast, readable text.

## Tests and evidence (required before calling a phase complete)
- Unit tests: money totals, stock status thresholds, SKU/quantity validation, checkout calculations.
- Integration tests: public User self-registration, successful login using a new account, duplicate email rejection, invalid input/password, unprivileged role assignment, public Admin signup rejection, unauthorized Admin event/route access, product CRUD, product archive behavior, checkout transaction, insufficient stock rollback, inventory decrement, user-only order access.
- Race-condition test: two users attempt to purchase the last unit; never oversell or create an inconsistent partial order.
- Two-session test/manual evidence: User checkout updates Admin inventory and orders without manual reload. Record observed latency and mechanism.
- Smoke-test the **existing** app starts and routes compile, existing data survives any safe migration, errors display clearly, and a fresh test database (not production/development user data) can initialize safely.
- Run available `pytest`, formatting/lint/type checks, and Reflex compile/run commands appropriate to the pinned version. Report **exact commands and actual results**; never claim tests were run if not executed.
- Add `docs/RUBRIC_CHECKLIST.md` during the project with each rubric criterion, evidence, and status (`pass` / `partial` / `not tested`).

## Codex working agreement
1. Before each build phase, read `docs/AGENTS.md`, the relevant continuation prompt (11–16) in `docs/CODEX_BUILD_PROMPTS.md` if present, the live code, and `docs/RUBRIC_CHECKLIST.md` if it exists. If `docs/CODEX_BUILD_PROMPTS.md` contains only original prompts 0–9, do not re-execute them.
2. Start with a **read-only inventory of the real repository**: git status/changes, currently working routes/states, signup/login, products, checkout, cross-session sync, database/migrations, environment and tests. Identify the smallest missing rubric feature. Do not assume earlier Codex prompts were never implemented.
3. Implement **one verified gap at a time**, skipping or adapting phases already complete. Make small, coherent changes; do not rewrite unrelated or working code, delete data, run destructive database resets, downgrade/upgrade dependencies unnecessarily, or break existing routes.
4. Keep changes runnable. Add focused tests for each implemented behavior, execute them, and fix failures before starting another phase.
5. Never introduce mocked or hardcoded behavior as though it is functioning production CRUD/auth/checkout. Demo seed data must be explicitly labeled as seed data.
6. Avoid paid/enterprise dependencies, external services, and new major technologies without approval.
7. After each phase, report changed files, functionality completed, commands/results, remaining risks, and next recommended phase. Give exact filenames and commands. If unable to execute a check, label it **not run**.
8. Respect all three confirmed decisions (existing repo, grocery domain, User self-registration). For other unspecified behavior (e.g., stock threshold or cancellation), adopt only reversible, documented defaults after confirming they do not conflict with existing code.
9. Review changes for security, session leakage, concurrency, and regression before marking done.

## Authoritative reference links
- Project rubric: user-supplied `Python-Reflex-Project-Rubric.pdf` (2 pages); the six criteria above are derived from it. If the PDF is copied into the repo, keep it unchanged.
- Reflex docs: https://reflex.dev/docs/
- Current database guidance: https://reflex.dev/docs/database/overview/
- Reflex shared state: https://reflex.dev/docs/state-structure/shared-state/
- Codex project guidance: https://developers.openai.com/cookbook/examples/codex/iterating-development-workflows-with-codex
