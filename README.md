# Pharmacy Inventory & Expiry Prevention System

A React, Flask, MySQL and Docker application based on the semester project proposal and the current provisional requirements in `docs/Requirements.md`.

## Implemented workflows

- Staff login/logout with Argon2id password hashing, session invalidation, CSRF protection and login rate limiting.
- Administrator-managed accounts, roles, account deactivation and password reset.
- Medicine creation, editing, searching and minimum-stock levels.
- Stock lookup by disease and administrator lookup of out-of-stock brands by verified generic and formulation details.
- Batch-wise stock receiving with matching batch identity and dates.
- Sales with FEFO recommendations, expiry checks, atomic stock deductions and buyer-based pricing.
- Near-expiry/expired alerts, usable-stock warnings and reorder suggestions.
- Authorized deduction-only stock adjustments with reasons and staff-attributed movement history. Use Receive stock to add quantities to a batch.
- Stock, expiry and date-filtered sales reports with CSV export.
- Configurable expiry and reorder windows.
- Responsive workspace with a dedicated staff sign-in homepage.

## Brands, barcodes and prescription sales

Use **Brand** and **Product family** on the Medicines screen to group variants of the same product. For example, use Sunsilk as the brand and Shampoo as the family. Each family counts once in the overview. Open a family and select **Add variant** to reuse its details. Existing brand-only groups continue to work. Each variant has its own barcode, stock, and batches. A keyboard-mode barcode scanner or manual entry can select the variant when receiving or selling stock. Barcodes remain text, including leading zeros.

An administrator can enable **Require a prescription register entry for each sale** for the relevant product. An administrator or pharmacist records the patient, collector, prescriber, manufacturer and signed prescription reference when dispensing. The sale and its numbered register entry are saved together with the batch, expiry, quantities and staff account. The separate **Prescription register** is available to those same two roles. Use the entry number to cross-reference the retained prescription. Configure classification and retention according to the pharmacy license requirements.

## Medicine stock lookup

On the Medicines screen, an administrator can use the medicine form to record pharmacist-verified generic names, strengths, dosage forms, administration routes, release types, and linked disease names. Add each disease on its own line. The lookup includes records from the local catalog, including brands entered without receiving stock.

Medicine-name lookup accepts the exact catalog name, with a strength appended to narrow the search. For out-of-stock entries, it shows the recorded generic name and in-stock matches with the same recorded product details. Disease-name lookup shows usable stock linked to the exact disease name. Searches ignore letter case and repeated spaces. Confirm any potential substitution or suitability with a pharmacist before dispensing.

## Structure

```text
backend/
  app/
    __init__.py       Flask create_app application factory and error handling
    config.py         Environment-based configuration
    extensions.py     Unbound extension instances
    models.py         Relational database models
    security.py       Session loading and role authorization
    auth.py           Login, logout and CSRF session bootstrap
    admin.py          Account and application settings endpoints
    inventory.py      Medicines, receipts, batches and adjustments
    sales.py          Transactional sales
    services.py       Expiry classification, stock and reorder calculations
    reports.py        Dashboard, history and exports
    validation.py     Request validation
    cli.py            Administrator creation and SQLite backup
  migrations/        Version-controlled Alembic schema migrations
  tests/             API, role, stock-integrity and concurrency regression tests
frontend/
  src/
    components/UI.jsx Reusable form, table and dialog elements
    api.js            Session-aware API client
    Auth.jsx          Landing and sign-in interface
    Dashboard.jsx     Stock overview
    Forms.jsx         Validated data-entry forms
    App.jsx           Workspace navigation and module screens
    styles.css        Responsive interface styling
compose.yaml          MySQL, Redis, migration and application services
Dockerfile            React build plus non-root Flask runtime
```

## Run with Docker

Requires Docker with Compose.

1. Copy `.env.example` to `.env`.
2. Set a unique `SECRET_KEY`, `MYSQL_PASSWORD`, and `MYSQL_ROOT_PASSWORD`. Generate a secret with `python -c "import secrets; print(secrets.token_hex(32))"`. Use URL-safe database passwords, or URL-encode reserved characters in `DATABASE_URL` when configuring the application separately.
3. Run `docker compose up --build -d`. The migration service initializes the schema before the app starts.
4. Create the first administrator interactively using `docker compose exec app flask --app wsgi create-admin`.
5. Open http://localhost:8000 and sign in. Create staff accounts under **Team access**.

No default password or preloaded business records are shipped. The app service listens on the host's loopback address. For remote deployment, configure an HTTPS reverse proxy and set `COOKIE_SECURE=true`. Keep the secret stable across restarts. Redis shares login rate limits between application workers.

## Local development

Python 3.12+ and Node.js 22 are recommended. SQLite is available for quick local work and API tests. MySQL is the Docker database specified by the proposal.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
cd backend
flask --app wsgi db upgrade
flask --app wsgi create-admin
```

From the project root, run `cd frontend`, `npm ci`, and `npm run dev`. This starts Flask and Vite together, with `/api` forwarded to Flask on port 5000. The development launcher uses the root `.venv` when present and creates a temporary session secret when `SECRET_KEY` is absent. For the integrated production UI, run `npm run build` in `frontend`, then start Flask or Gunicorn. Flask serves the compiled frontend.

## Roles

| Role            | Capabilities                                                       |
| --------------- | ------------------------------------------------------------------ |
| Administrator   | All modules, account management and settings                       |
| Inventory staff | View inventory/history, manage medicines, receive and adjust stock |
| Pharmacist      | View inventory/history, use FEFO guidance and record sales         |
| Manager         | View inventory/history and export reports                          |

Authorization is enforced by the API. Account access changes invalidate existing sessions. Logout invalidates the user's existing sessions. Account records are retained for transaction attribution.

## Business rules and current assumptions

- Stock receiving requires an explicit purchase-invoice tax category: Standard-rated, Reduced-rated, Zero-rated, or Exempt. The category is recorded in Stock History and does not determine checkout income tax. Historical Default entries are retained unchanged.
- A batch is identified by its medicine and batch number. Receiving additional stock requires matching purchase and expiry dates. A different physical batch needs its own batch number.
- Dates use ISO `YYYY-MM-DD`. An expiry date equal to today's date is eligible through that day. The application process calendar determines today. Confirm the pharmacy's desired timezone and expiry-day convention before production use.
- The default near-expiry window is seven days, including today. Administrators can change it. Upgrading replaces the previous 90-day setting with seven days and preserves other values.
- The first active administrator is the main administrator. On upgrade, any additional administrator accounts become managers and must sign in again.
- Usable stock includes positive quantities in unexpired batches. Expired units are excluded from low-stock and reorder calculations.
- FEFO chooses eligible stock by earliest expiry, then batch ID. Staff may select another eligible batch.
- Reorder target = max(2 × minimum stock, ceil(last 30 days' sales ÷ 30 × planning days)). Suggested quantity = max(0, target − usable stock). Default planning window is 30 days. This initial estimate uses a fixed 30-day denominator, including for newly created records.
- On **Record sale**, scan barcodes or search the inventory to add products to one checkout. Review quantities, batches, required prescriptions and the receipt totals. **Save & view receipt** saves the bill and stock movements in one transaction and immediately displays the saved receipt. **Print receipt** opens print preview separately. Single-batch and prescription forms also save a receipt. **Saved receipts** supports reprinting. The administrator sets **Sale Price 1** and **Sale Price 2** per variant. Customer sales use Price 1 and shopkeeper sales use Price 2. Set a wholesale price on existing products before selling them to shopkeepers. Historical receipts keep their saved prices and discounts.
- For applicable receipts, verify the buyer status using **Check ATL** and select **Filer (ATL)** or **Non-filer**. The administrator enters custom rates under **Settings → Receipt income tax rates**. For applicable shopkeeper sales with a checked status, an operator can explicitly select the FBR Tax Year 2027 section 236G (non-fertilizer) or 236H rate for the entire bill. The presets do not apply automatically from the product name or buyer status. Rates start blank. Checkout uses the selected configured rate and saves the status, rate and amount on the receipt. **Not checked** records that the tax was not assessed. Single-batch and direct prescription sales use the same pricing and tax controls. On Windows, **Check ATL** opens Chrome when installed, with the default browser as a fallback.
- A stock mutation has a unique request key. The UI retains it across retries so a lost response can be retried safely. Reusing a key with changed data returns a conflict. Reopening a form starts a new operation.
- Sales and their movement records commit together. A conditional database update prevents stock going negative under concurrent sales. Receipts and adjustments are also transactional.
- Requirements are provisional. The modules and migrations provide the change points for subsequent iterations.

## Checks

```bash
cd backend
../.venv/bin/python -m pytest -q
cd ../frontend
npm ci
npm test
npm run build
```

The regression suite checks authentication/CSRF, Argon2 storage, role boundaries, deactivation, expiry-day behavior, FEFO, receipts, replay protection, insufficient stock, adjustments, low-stock calculations, reporting, and concurrent sale attempts. Run the Docker workflow against MySQL before deployment to verify the target database environment as well.

## Database migrations

Use `flask --app wsgi db migrate -m "Describe change"` after a model change. Review the generated migration, then run `flask --app wsgi db upgrade`. Docker runs committed migrations through the dedicated migration service. Back up the database before upgrading an installation containing operational data.

## Backup and restore

For MySQL, schedule regular encrypted backups to storage outside the database volume. Adapt retention to the pharmacy's needs. The following uses credentials already inside the database container.

```bash
docker compose exec -T db sh -c 'exec mysqldump --single-transaction --no-tablespaces -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DATABASE"' > pharmacy-backup.sql
# Restore into a stopped application, then restart it.
docker compose stop app
docker compose exec -T db sh -c 'exec mysql -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DATABASE"' < pharmacy-backup.sql
docker compose start app
```

Check backup command exit status, retain the application secret securely, and regularly test restoration into a separate database. SQLite development databases can be backed up consistently with `flask --app wsgi backup-sqlite /absolute/path/backup.db`. Restore SQLite while the app is stopped by replacing its instance database with the backup.

## Continuous verification

GitHub Actions runs the API regression suite, renders key React components through Vite, builds the frontend, builds the Docker image, starts MySQL and Redis, checks schema consistency, and exercises a receipt-to-sale workflow over HTTP. The stack check creates temporary test records inside a disposable Compose installation. It verifies login, CSRF, receiving, FEFO, sales, replay protection, insufficient stock, low-stock reporting, CSV export and logout.

Run `backend/tests/smoke_compose.py` only against a disposable local Compose installation. The workflow tears down its database volume after the checks.

## Railway deployment

Deploy the root Dockerfile. Set the public service port to 8000, its health check to `/api/health`, and its pre-deploy command to `flask --app wsgi db upgrade && flask --app wsgi bootstrap-admin`.

Set `DATABASE_URL` to a private MySQL connection using the `mysql+pymysql` driver, `RATELIMIT_STORAGE_URI` to the private Redis connection, a random `SECRET_KEY`, `COOKIE_SECURE=true`, and `TRUST_PROXY=true` for Railway's single trusted forwarding proxy. Proxy trust is disabled in the local configuration.

For the initial deployment, set `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_NAME`, and a strong random `INITIAL_ADMIN_PASSWORD` through Railway variables. The bootstrap command creates an administrator only while the installation has no accounts. Subsequent runs preserve existing credentials and roles. Retrieve the initial password from the Railway web service's Variables tab and change it under Team access after signing in. Remove the initial password variable after the account is established.

## Offline Windows desktop edition

Download PharmacyInventorySetup.exe from the repository's Releases and run it on a 64-bit Windows computer. Setup creates a desktop shortcut and installs the bundled runtimes. A Windows administrator approves the installation once. Open the shortcut and create the first pharmacy administrator. Daily use and installation can run without an internet connection.

The desktop app runs Flask and MySQL on the same computer and opens the React interface in a WebView2 window. It uses the Windows account's own database under %LOCALAPPDATA%/PharmacyInventory/Data. Use the same Windows account for daily use across pharmacy staff shifts and sign in with each staff member's separate app account. Upgrades preserve the data folder. The desktop edition uses a single Flask process and in-memory login limits. Docker remains available for development.

Windows expiry reminders check at 9 a.m. and when the Windows user signs in. They use the active Windows account and local database, including when the pharmacy window is closed.

Use **Settings → Download database backup** as administrator. Keep the SQL backup somewhere private. To restore and inspect a backup, open **Pharmacy Inventory Recovery** in the Start menu and select the downloaded SQL backup on its first launch. Sign in using an account from that backup. Recovery runs in its own database and leaves the working inventory intact. Subsequent launches open the saved recovery profile.

### Pakistan medicine catalog

Open **Medicines** to browse one list of local inventory and offline listings. Use the optional **Medicine name**, **Generic name**, **Disease name**, or stock-status filters on the same screen. The 25,188 bundled DRAP entries are available offline. Disease search uses indications recorded in the pharmacy’s inventory and the small set of catalog entries with independently verified indications. See [data provenance](backend/app/data/README.md).

Select **Add stock** on a reference listing and verify the product’s strength, barcode and local prices against the physical pack. Receive stock accepts batches expiring today or later. The dashboard shows **Total medicines**, which counts medicines added to the pharmacy, including those with no usable stock. Select **Usable stock** to see the quantities in active, unexpired batches. Expand a medicine’s batches to see the remaining quantities and expiry dates, or open all usable batches.

To build from source on Windows x64 with Python 3.12, Node.js 22, Inno Setup 6, and internet access, run ./desktop/build.ps1 in PowerShell. The installer is written to desktop/release/PharmacyInventorySetup.exe. Internet access is used to assemble the installer on the build machine. The installer carries the files needed on the pharmacy PC.

For a demonstration, open **Pharmacy Inventory Demo** from the installer’s final screen, the desktop, or the Windows Start menu. On the first launch, create a demo administrator. The app adds 25,000 medicine product records from the bundled catalog and gives each one an unexpired opening batch. Quantities, dates and prices are simulated. The demo uses a fresh profile. The earlier profiles are available with `PharmacyInventory.exe --demo-10000` or `PharmacyInventory.exe --legacy-demo`. The **Pharmacy Inventory** shortcut opens the live pharmacy database, which has a separate login.

### Audit integrity rules

- The pharmacy business calendar is Pakistan time (UTC+05:00), independent of the machine clock timezone. Sales report date filters and expiry eligibility use this calendar.
- Product labels and variant IDs are captured on new sales and stock movements. Historical rows without a saved transaction-time identity are explicitly marked as legacy/current label; they are not reconstructed from guesses. Existing stocked products require an explicit label-correction confirmation for identity edits. A different physical product or pack must be created as a new variant.
- Reference imports retain a stable catalog listing key; the same listing cannot be imported twice. Add a distinct variant intentionally for another pack.
- Sale quantities accept digits only, between 1 and 100,000,000, with leading zeros allowed. Receipt checkout is limited to 100 lines and 65,536 UTF-8 bytes, whichever is reached first.
- New receipt and direct-sale request keys are tied to their original payload; changed material details conflict rather than silently replay. Legacy keys without a stored digest can only be checked against available persisted data.
