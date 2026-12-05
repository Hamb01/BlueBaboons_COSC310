# Milestone 3 Docker release

The release uses two Linux amd64 images. The frontend serves the UI and proxies
API requests to the backend on the Compose network. The backend runs FastAPI
and seeds the named volume from the repository's demo JSON on first startup.

| Archive | Loaded image tag |
| --- | --- |
| `frontend-m3.tar` | `bluebaboons/frontend:m3` |
| `backend-m3.tar` | `bluebaboons/backend:m3` |

## Load and run

Run from the assessed repository checkout. Put both downloaded archives in the
working directory or pass their paths to Docker.

```powershell
docker load --input frontend-m3.tar
docker load --input backend-m3.tar
docker compose -p bluebaboons-m3 -f docs/milestone3/compose.yaml up --wait --no-build --pull never
```

Open [the app](http://localhost:8000/ui/) or [the API docs](http://localhost:8000/docs).
The [project README](../../README.md) lists the demo roles, credentials, and
walkthrough. If port 8000 is already in use, set `$env:BLUEBABOONS_PORT = '8093'`
before startup and use that port in the browser.

Use `docker compose -p bluebaboons-m3 -f docs/milestone3/compose.yaml down`
to stop the release. The named volume preserves app data across restarts and
ordinary `down` / `up` cycles. Run one backend process per data volume.

## Grader walkthrough

Start the two-image Compose stack and open [the app](http://localhost:8000/ui/).
Use a fresh Compose project for a predictable demo. The **Sign in** dialog has
demo-account buttons for Customer, Owner, Admin, Developer, and Delivery driver.
The [credentials table and account rules](../../README.md#demo-accounts) include
the second owner account and the full role details.

| Step | Action | Expected result |
| --- | --- | --- |
| Pickup and cancellation | Sign in as Customer, open restaurant `r01`, add a Beef Taco, and select **Pickup** at checkout. Open **My orders** and cancel the new order while it is **Placed**. | The pickup address is the restaurant address. The cancelled order stays in history and its demo credit is restored. |
| Delivery and address history | Order the same item for **Delivery**. While it is **Placed**, open **Change address** from **My orders** and save a new destination. | The order shows both the new destination and the address recorded at checkout. A profile address edit affects future orders. |
| Fulfillment | Sign in as Admin and open `r01`. In **Orders & deliveries**, select **Start preparing**, **Mark ready**, and **Schedule delivery** for the delivery order. Choose the demo driver, then select **Assign driver**, **Dispatch delivery**, and **Mark delivered**. | The customer can refresh **My orders** to see the delivery status and assigned driver. |
| Reports | As Admin, open **Reports** after delivery. Sign in as Owner to compare the report scope. | The delivered order contributes to revenue and item totals. A cancelled order contributes to its status count. The owner sees only their restaurants. |
| Availability and price | With the product in a customer's cart, use a separate admin browser session to change that menu item's availability or price. | Checkout rejects an unavailable item with HTTP 409. A price change is applied from the live menu at checkout. Previously placed orders retain their original prices. |

[Swagger UI](http://localhost:8000/docs) links to the
[OpenAPI contract](http://localhost:8000/openapi.json). Use **Authorize** with a
demo username and password. Progressing an order, assigning a driver, and
reading reports require an appropriate role.

### Report rules

- Admins see all restaurants. Owners see restaurants they own. Customers,
  delivery drivers, and developers receive HTTP 403 from the reports endpoint.
- Revenue uses the saved totals of delivered orders. Popular items use delivered
  quantities grouped by restaurant and menu item. Status counts include all
  orders in scope.
- Reports read saved order snapshots, so later changes to menu prices do not
  change historical totals.

### Persistence and tests

Demo JSON is copied into a fresh named volume. A restart or ordinary
`docker compose down` preserves that volume. Run one backend process per volume.
The JSON files are written separately and checkout recovers interrupted attempts
when the customer retries. Order history and demo credit are stored locally.
The test suite uses isolated fixtures.

From an installed source checkout, run `python -m pytest -q`. See the
[release evidence](verification.md) for the archived build and the checks already
performed. The independent clean-environment verification is tracked in
[#171](https://github.com/Hamb01/BlueBaboons_COSC310/issues/171).

## Build and export

Run from a clean checkout of the assessed commit. Both images record its full
SHA in the `org.opencontainers.image.revision` label.

```powershell
$revision = git rev-parse HEAD
docker build --platform linux/amd64 --build-arg VCS_REF=$revision -f docs/milestone3/frontend.Dockerfile -t bluebaboons/frontend:m3 .
docker build --platform linux/amd64 --build-arg VCS_REF=$revision -f docs/milestone3/backend.Dockerfile -t bluebaboons/backend:m3 .
docker save --output frontend-m3.tar bluebaboons/frontend:m3
docker save --output backend-m3.tar bluebaboons/backend:m3
```
