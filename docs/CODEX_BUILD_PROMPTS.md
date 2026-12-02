# Codex Prompt Pack — Python Reflex Inventory & Order System

**How to use:** Keep `AGENTS.md`, this file, and the other project Markdown documents in the project-root `docs/` folder. Optionally copy the instructor's original `Python-Reflex-Project-Rubric.pdf` into `docs/` unchanged. Open the same project folder in Codex. Run Prompt 0 first, and continue one numbered prompt at a time. Review the report/tests from each phase before the next phase. Do not paste all build prompts as one giant build request.

**Rubric priority:** Authentication/roles (20), Admin inventory CRUD/stock (25), cart/checkout (20), live Admin sync (15), Reflex architecture (10), UI/UX feedback (10). Target **Excellent** in every row.

## Prompt 0 — Read the project and prepare a plan (PLAN ONLY)

```text
Read `docs/AGENTS.md` and `docs/CODEX_BUILD_PROMPTS.md`. If docs/Python-Reflex-Project-Rubric.pdf exists, review it as the source of truth. Inspect the actual project files without changing any code.

We are building a Python Reflex (rx) Inventory & Order System to satisfy all six categories of the rubric at the Excellent level. Identify: installed Python/Reflex versions, existing working functionality, code structure, dependencies, test setup, and major risks. Check official Reflex documentation for current supported database, state, and cross-client synchronization patterns; do not use deprecated APIs blindly.

Produce a phase-by-phase plan mapped to the 100-point rubric, proposed schema (User, Product, Order, OrderItem, and only justified extras), page map, state map, security plan, transaction/stock plan, cross-session sync design, and exact acceptance tests. Separate rubric requirements from project assumptions. Report any missing decisions; do not write implementation files in this phase. Do not overwrite existing working code.
```

**Gate:** You can explain the app architecture, two user roles, how checkout is atomic, and how Admin updates after a separate User session's checkout.

## Prompt 1 — Initialize the Reflex project and data foundation (BUILD)

```text
Read docs/AGENTS.md, the approved Prompt 0 plan, and inspect the repository. Work on Phase 1 only.

If the repository is empty, create a clean Python Reflex project using a current, compatible, pinned community version. If it already exists, preserve it. Set up a readable modular package and SQLite database with a migration/initialization path using the database APIs supported by the installed Reflex version. Do not use deprecated rx.Model or rx.session APIs when the installed version requires the newer SQLAlchemy async pattern.

Create type-annotated models/services as needed for User, Product, Order, and OrderItem. Money must be stored precisely in PHP centavos (or exact Decimal), orders must retain price/name snapshots, and stock must be a nonnegative integer. Add .gitignore, .env.example, setup commands, and a README for Windows 11 PowerShell. Add a safe seed script with explicitly labeled sample inventory; do not insert a public hardcoded admin password. Add tests for basic schema/data operations.

Finish by running relevant setup/tests, listing all file changes, and showing exact Windows PowerShell commands to initialize and launch the app. Do not build the entire UI yet and do not claim tests passed without running them.
```

**Gate:** A fresh project can run locally, initialize a database, and create/query products using the persistent database.

## Prompt 2 — Secure Admin and User authentication (BUILD)

```text
Read docs/AGENTS.md and current code. Implement ONLY full authentication and role-based access control, targeting the rubric's 20 points.

Support two persisted roles, admin and user, with a login page, logout, protected routes, and server-side checks on every sensitive Reflex event handler. Use salted password hashing, safe session handling, role-aware redirects, and a CLI/bootstrap process for creating the first admin account without shipping fixed credentials. For demo users, use a nonpublic seed/setup procedure. Never trust a client-supplied role or rely on hidden UI elements as authorization. Ensure restricted content does not briefly appear while auth state loads.

Add automated tests that unauthenticated users cannot access protected data, regular users cannot invoke admin product/order events even when called directly, and admin/users cannot see each other's private views. Test logout, invalid passwords, and page reload behavior. Keep the solution on community Reflex and local infrastructure, not a paid authentication add-on.

Run the tests, summarize evidence, and stop after this phase.
```

**Gate:** Two accounts behave differently, and a User cannot mutate products by bypassing the UI.

## Prompt 3 — Complete Admin inventory CRUD and stock badges (BUILD)

```text
Read docs/AGENTS.md and the live code. Implement the Admin inventory phase only, targeting the rubric's 25 points.

Create an intuitive inventory page with product list/search/filter, add product, edit product, change stock, delete/archive with confirmation, stock status tags, and validation feedback. Persist all changes in SQLite through the service layer and trigger immediate Reflex UI updates. Fields: unique SKU, name, description, category optional, price in PHP, stock integer, low-stock threshold, over-stock threshold, active flag. Use a documented, configurable default threshold if the user has not chosen one. Display out-of-stock, low-stock, normal, and over-stock appropriately.

Do not let regular users call any admin CRUD or stock event. Preserve historical order references when deleting previously ordered products (archive them and explain why). Add tests for create/list/update/delete or archive, duplicate SKU, invalid price/stock, tag boundaries, and responsive state updates. Use simple Reflex components, toasts, loading states and clear messages.

Run checks and stop after the phase, reporting exact files, results, and open issues.
```

**Gate:** All CRUD actions work, stock never becomes negative, tags change correctly, and changes persist after restart.

## Prompt 4 — User catalog and reactive shopping cart (BUILD)

```text
Read docs/AGENTS.md and inspect current app. Implement the User catalog and cart only; do not implement checkout yet.

Create a clean product catalog showing only active, available products, current prices, stock availability, and add-to-cart controls. Build a User cart with add, remove, increase/decrease quantity, clear, editable quantity, and live subtotal/total calculations in Philippine peso. Use real Reflex state event handlers, not hardcoded placeholder arrays. Keep each user's cart isolated and check availability against the database. Show clear empty-cart, validation, success and error states.

Keep the persistent product database authoritative; no price, stock, or user identity accepted blindly from the browser. Add tests for cart isolation, quantity boundaries, accurate totals (no float rounding), unavailable/archive products, and reactive UI updates. Run tests and stop; no checkout mutation yet.
```

**Gate:** Cart quantity and totals update immediately, and two signed-in users cannot read or alter one another's carts.

## Prompt 5 — Atomic checkout and order persistence (BUILD)

```text
Read docs/AGENTS.md and the current repo. Build only the checkout/order creation workflow, targeting the rubric's 20-point cart-and-checkout behavior and foundational stock accuracy.

Implement a checkout confirmation that uses one atomic database transaction: re-fetch products, validate prices and stock, create Order and OrderItem snapshots, and decrement stock exactly once. Handle insufficient stock, discontinued items, altered prices, empty cart, database exceptions, duplicate button submissions, and concurrent purchases safely. Do not perform real payment processing. On success show an order number, clear the cart, and make the order accessible in the User's own order history. On failure, do not create partial orders or accidentally clear valid cart contents.

Use a concurrency-safe conditional stock decrement or suitable transaction/locking strategy for the selected database. Add tests for multi-item success, rollback, last-unit race, double-submit idempotency, order ownership, and persistent inventory/order history. Run all relevant tests and stop before adding Admin cross-session sync.
```

**Gate:** Stock is exact, no overselling or half-created orders, cart clears only on success.

## Prompt 6 — Admin orders and cross-session real-time synchronization (BUILD)

```text
Read docs/AGENTS.md and inspect the code. Implement the rubric's 15-point 'Real-Time Sync & Stock Update' requirement.

Build Admin order list/detail with customer, items, totals, timestamps and status controls. After a User checkout commits, the Admin's independently open browser session must show the new order and revised stock automatically without a manual page refresh. First evaluate the actual version's supported Reflex cross-session mechanisms (e.g., authorized and minimal shared-state invalidation). Use secure, backend-originated requery of persisted data; do not expose full private orders in globally public state. A documented short-poll fallback is acceptable only if the preferred push approach cannot be implemented reliably, and label its limitations.

Test using two different authenticated browser sessions (Admin + User), not two components of one session. Measure update latency; locally target <=2 seconds (a project target, not part of the rubric). Add tests or reproducible manual evidence for visibility, precise stock updates, and authorization. Admin order actions also require server-side role checks. Run checks and stop.
```

**Gate:** User buys an item; Admin order and inventory reflect the committed update automatically, and only Admin can manage orders.

## Prompt 7 — UI/UX refinement and feedback (BUILD)

```text
Read docs/AGENTS.md, the working app and rubric checklist. Refine UI/UX only after core functionality exists, targeting the rubric's 10 points without breaking existing behavior.

Use standard Reflex components and a consistent design for the login, Admin dashboard/inventory/orders, and User catalog/cart/order history. Add clear success/error toasts, stock badges, disabled buttons during processing, confirmation dialogs, loading states, forms with labels, intuitive navigation, empty states, accessible focus styles and responsive layout. Avoid animation-heavy design; functionality and readability matter more. Ensure no unauthorized content flashes while loading.

Keep business services and event logic intact unless fixing a verified bug. Run regression tests and present a page-by-page UI checklist. Stop after the phase.
```

**Gate:** Every major action has usable, accurate feedback, and the system works on ordinary desktop and mobile-sized screens.

## Prompt 8 — Rubric test matrix, security and regression review (VERIFY)

```text
Read docs/AGENTS.md, the teacher's original rubric if available, all tests, and the current source. Perform a read-only audit first. Create/update docs/RUBRIC_CHECKLIST.md with all six criteria, weighting, Excellent-level requirements, actual evidence, and pass/partial/not-tested status.

Then run the app's exact setup, build/compile, lint/format/type checks if configured, and full test suite. Test each user flow end-to-end: admin login and CRUD; user login, cart, totals and checkout; live admin update from a separate user browser; no unauthorized state/event access; rollback on missing stock; simultaneous last-unit purchase; product archive/order preservation; reload and restart persistence; logout; all feedback states.

If something fails, identify the smallest safe fix, implement it, re-run affected tests and explain the change. Do not mark any rubric criterion pass without evidence. Report actual commands, output summaries, remaining risks and an estimated rubric score with explicit uncertainty (only the instructor assigns the final grade).
```

**Gate:** All Excellent-column behaviors have verified evidence, or unfinished items are clearly marked.

## Prompt 9 — Final classroom demo and submission preparation (BUILD/VERIFY)

```text
Read docs/AGENTS.md, docs/RUBRIC_CHECKLIST.md and docs/README.md. Prepare this working Python Reflex Inventory & Order System for a classroom role-based functional assessment.

Write a concise Windows 11 PowerShell setup/run guide, test login/seed instructions that do not expose permanent secrets, and a 5-7 minute demo walkthrough showing: Admin security, product CRUD, changing stock badges, User cart and live totals, checkout, and automatic Admin order/stock updates from another browser. Include troubleshooting for common Reflex installation/startup issues and the exact installed dependency versions. Keep the demo faithful to actual working functionality.

Run a final regression/smoke check. Produce a submission checklist and a precise report of what is verified, optional, or incomplete. Do not introduce new features or redesign the application at this point.
```

**Gate:** A teacher can reproduce the full Admin and User demo on the prepared local machine.

---

## Extra prompts for common follow-ups

### A. Continue an interrupted Codex session
```text
Read docs/AGENTS.md, docs/CODEX_BUILD_PROMPTS.md, docs/README.md, docs/RUBRIC_CHECKLIST.md if present, and inspect the current code and git diff. Identify the last completed rubric phase and any uncommitted changes. Do not restart or overwrite the project. Continue only the smallest unfinished requirement from that phase, add tests, run them, and report progress before proceeding.
```

### B. Fix a failing feature without regressions
```text
Read docs/AGENTS.md. Diagnose this specific bug: [PASTE BUG/LOG]. Reproduce it first if possible, identify the root cause, and make the smallest safe fix. Do not change unrelated UI or working features. Add a regression test, execute it, and report exact edited files plus commands/results.
```

### C. Final security assessment
```text
Read docs/AGENTS.md. Audit server-side Admin/User role enforcement, session persistence, privilege escalation through direct Reflex events, database stock consistency, checkout race conditions, password storage, secret exposure, and cross-session data leakage. Rank concrete findings by severity and file/line. Fix confirmed high-risk issues with tests, preserving the existing implementation wherever possible.
```

## Decisions to confirm with project owner
1. Is this a blank project or an existing Reflex repository that must be preserved?
2. Which shop/inventory domain: school supplies, grocery, electronics, pharmacy, or generic?
3. Who creates User accounts: public self-registration, Admin-only creation, or pre-seeded accounts?
4. Will checkout be order submission only (recommended for rubric), or must it simulate payment?
5. What should trigger low-stock/over-stock tags, and can Admin customize thresholds?
6. Do you want SQLite/local-only (recommended) or PostgreSQL/Supabase/online access?
7. Should users cancel orders, and if so when should stock be returned?

**Default if unanswered:** a new generic inventory shop, local SQLite, PHP prices, Admin-created/seeded accounts, no real payment, configurable thresholds, and no self-service cancellation until the rule is approved.
