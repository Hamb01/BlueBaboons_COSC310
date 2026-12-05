# Milestone 3 release evidence

The two Docker archives in the [draft release](https://github.com/Hamb01/BlueBaboons_COSC310/releases/tag/untagged-aa0e79fbe521622f9274)
were built from `5b8396423b1c47b465cb07c11b917cf9615038b0`. The tag
`m3-5b83964` is proposed pending teaching-team confirmation.

| Archive | Linux amd64 image | SHA-256 |
| --- | --- | --- |
| `frontend-m3.tar` | `bluebaboons/frontend:m3` | `9167c9f5e081483d907e8cd5ab7f072c201c2ae9fbf6081ad6ca041aa67f921a` |
| `backend-m3.tar` | `bluebaboons/backend:m3` | `4899c366e9c0b83746701aab6b1e3019c0769fac8b305eb56745bc1e8f37d8df` |

## Checks performed

- The host suite passed 266 tests. It covered checkout recovery, repricing,
  cancellation refunds, address history, delivery, and reporting.
- Both exported archives were loaded into the local Docker Desktop engine.
  Compose started from the loaded tags with `--no-build --pull never` and a
  fresh named volume. Chrome exercised pickup, delivery, assignment, dispatch,
  completion, and customer tracking. The admin report API showed delivered
  revenue. Order history survived Compose shutdown and startup.
- The running archive build served Swagger UI and ReDoc. Its OpenAPI document
  contained 36 paths and 45 operations. The OAuth2 password flow uses
  `/auth/login`. The release routes for checkout, order changes, delivery,
  reports, and specialty approvals were checked against the live schema.
- All six seeded demo accounts signed in. Admin and owner accounts could reach
  reports. Customer, developer, and driver accounts received HTTP 403.

The independent clean Docker run is still tracked in [#171](https://github.com/Hamb01/BlueBaboons_COSC310/issues/171).
Record the verifier and rerun the archive checks if the assessed commit changes.

## Recorded GitHub approvals

| PR | Work | Reviewer recorded as approved |
| --- | --- | --- |
| [#183](https://github.com/Hamb01/BlueBaboons_COSC310/pull/183) | Delivery and pickup selection | `Hamb01` |
| [#184](https://github.com/Hamb01/BlueBaboons_COSC310/pull/184) | Checkout recovery and account/address history | `iroblesr` |
| [#185](https://github.com/Hamb01/BlueBaboons_COSC310/pull/185) | Customer tracking and cancellation | `iroblesr` |
| [#186](https://github.com/Hamb01/BlueBaboons_COSC310/pull/186) | M3 regression coverage | `Hamb01` |
| [#188](https://github.com/Hamb01/BlueBaboons_COSC310/pull/188) | Operator workflows | `iroblesr` |
| [#189](https://github.com/Hamb01/BlueBaboons_COSC310/pull/189) | Reports UI and owner scope | `turbo-leg` |
