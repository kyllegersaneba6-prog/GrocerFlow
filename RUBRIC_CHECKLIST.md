# Rubric checklist

This checklist follows the teacher's two-page rubric. Status reflects the
automated suite and final regression evidence recorded on 2026-11-22. A passing
status means the implementation was exercised by a test or reproducible manual
verification; it is not an instructor-assigned score.

| Criterion | Weight | Excellent-level requirement | Status | Evidence and limits |
|---|---:|---|---|---|
| Authentication & Role Control | 20 | Persisted Admin and User accounts; session-protected routes, views, and server-side events; no unauthorized data flash. | pass | tests/test_authentication.py, tests/test_inventory.py, and tests/test_admin_orders.py cover salted hashes, generic invalid-credential errors, registration as User-only (including forged role fields), reload/expiry/logout, route and direct-event guards, and role-separated views. Live: registered and logged in as User in an independent in-app browser; wrong password showed a generic error; User direct navigation to /admin/inventory showed only “Checking Admin access…” then redirected to /user; Admin and User logout returned to /login. User session/order history survived a browser reload and app restart. |
| Admin Inventory (CRUD & Stock) | 25 | Admin can create, list, edit, and remove/archive products; dynamic low-stock and over-stock statuses; protected mutations. | pass | tests/test_inventory.py covers CRUD, duplicate SKU, price/stock/threshold validation, stock tag boundaries, direct User-event denial, and archiving historical products. Live Admin session created and edited a product, changed stock through Low (4), Normal (12), and Over-stock (100); seed inventory displayed Out of stock at 0. Removing the ordered test product showed confirmation and archived it with “Its order history was preserved.” |
| User Cart & Checkout | 20 | Users can browse available products, adjust quantities, see exact totals, and place orders with reliable cart/receipt behavior. | pass | tests/test_cart.py, tests/test_checkout.py, and tests/test_checkout_state.py cover private carts, exact centavo math, quantity boundaries, stale price/stock, empty/unavailable carts, atomic rollback, stock decrement, idempotency, order ownership, snapshots, overflow, and last-unit contention. Live User cart: 2 × ₱13.45 = ₱26.90; decrease to 1 recalculated to ₱13.45 and disabled decrement; increase returned to ₱26.90. Checkout returned order number/receipt, cleared the cart, and persisted own history with price snapshots. A post-checkout refresh regression was verified live: Beans stock updated from 7 to 6 while the cart stayed empty. |
| Real-Time Sync & Stock Update | 15 | A concurrently open Admin view receives accurate order and stock changes after User checkout without manual refresh; Admin order controls remain protected. | pass | Reflex 0.10 rx.SharedState contains only an integer revision; checkout commits first, verifies order ownership before publication, and Admin views requery SQLite after authorization. Tests: tests/test_sync.py, tests/test_admin_orders.py, and last-unit/rollback coverage in tests/test_checkout.py. Live with two independently authenticated browser sessions (Brave Admin + in-app User): the Admin Orders page displayed the committed User order in 316 ms; on a second checkout, the already-open Admin Inventory page updated stock from 10 to 9 in 495 ms, with no refresh. Admin status changed Pending→Processing and the User history reflected it. Measured local UI latency is approximate event-to-visible elapsed time, not a production SLA. |
| Reflex Code Architecture | 10 | Modular, typed Reflex pages/components/state, persistence models, and business services. | pass | inventory_order/ separates components, pages, state, models, services, and DB setup; checkout and inventory rules are isolated in services. Final checks: 62 tests passed; compileall, pip check, and reflex compile passed. |
| UI/UX & Feedback | 10 | Responsive, readable Reflex pages with clear validation, loading/empty states, badges, and action feedback. | partial | Live desktop checks covered registration/login, invalid credentials, catalog/cart, confirmation/receipt, Admin CRUD/stock, archive confirmation, order list/status, and success/error/loading feedback. Catalog and cart stacked when the User page was narrowed by 133% browser zoom. At extreme 500% zoom, the shared header showed horizontal overflow; a real mobile viewport and keyboard-only walkthrough were not available in this run. |

## Regression commands and results

| Check | Exact command | Result |
|---|---|---|
| Full tests | .venv\Scripts\python.exe -m pytest -q -p no:cacheprovider | 62 passed in 10.67s after the in-scope fixes. |
| Checkout focus | .venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\test_checkout_state.py tests\test_checkout.py | 13 passed in 2.86s, including missing-stock rollback, idempotency, and two users racing for the last unit. |
| Python syntax | .venv\Scripts\python.exe -m compileall -q inventory_order tests | Passed. |
| Dependency consistency | .venv\Scripts\python.exe -m pip check | Passed: “No broken requirements found.” |
| Reflex build | .venv\Scripts\reflex.exe compile | Passed after allowing generated npm dependencies to resolve: “Success: App compiled successfully in 16.534 seconds.” A sandboxed attempt could not reach npm registry. |
| Production startup | .venv\Scripts\reflex.exe run --env prod --loglevel info | Started at http://0.0.0.0:3000/; independently logged-in Admin and User browser sessions completed the live checks above. |
| Lint, formatting, and type checks | No configured commands in pyproject.toml; Ruff, Black, mypy, and Pyright are not installed. | Not configured / not run. |

Environment used: Python 3.14.7, Reflex 0.10.0, SQLAlchemy 2.1.9, aiosqlite
0.22.1, Alembic 1.20.1, pytest 9.2.0, Node 24.15.0, npm 11.12.1.

## Fixes verified in this run

- After a committed checkout, the User state now re-queries catalog stock after
  clearing the cart. If that non-transactional display refresh fails, the saved
  order remains successful and the User receives a warning to refresh.
- User order history now carries the lowercase persisted status expected by its
  renderer. Previously title-casing converted pending to Pending while the
  component compared it to lowercase, causing a false “Completed” label.

Regression assertions for both behaviors were added to
tests/test_checkout_state.py. The app-source changes are in
inventory_order/state/shop.py and inventory_order/state/orders.py.

## Remaining limitations

- Pending-order cancellation and stock restoration were added on 2026-11-27.
  The new path has not been covered by tests or a live database/browser walkthrough
  in this follow-up, so its atomic rollback and duplicate-cancellation behavior
  remain unverified.
- UI criterion remains partial: extreme 500% zoom showed header overflow; no
  dedicated phone-sized browser viewport or keyboard-only accessibility run
  was performed. A responsive User mobile-browser layout was added afterward, but
  it has not been checked on a physical Android/iOS device or a phone-sized browser.
- The last-unit race and missing-stock rollback were exercised in automated
  integration tests, not as two competing live browser checkouts.
- No Git metadata is present, so this run could not compare recent changes or
  attribute pre-existing issues to a particular change.
- Reflex frontend dependency resolution requires npm registry access when the
  local package cache is incomplete. No linter, formatter, or type checker is
  configured.

The rubric weights total 100 points. This report does not assign a numeric grade;
only the instructor assigns the final score.

