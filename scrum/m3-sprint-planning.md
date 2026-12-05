# Milestone 3 Sprint Planning

Blue Baboons · COSC 310

## Sprint information

| Item | Details |
| --- | --- |
| Sprint / milestone | Milestone 3 |
| Sprint dates | November 30, 2026 to December 2026 (end day TBD) |
| Planning meeting | November 30, 2026 |
| Facilitator | Turbileg Uurtsaikh |
| Project board | [BlueBaboons Scheduling](https://github.com/users/Hamb01/projects/1) |

### Team members present

- [x] Turbileg Uurtsaikh
- [x] Johan Gonzaga
- [x] Isaac Meyer
- [x] Ian Robles Regalado

## 1. Sprint goal

Create user stories and epics and distribute work among team members.

**Proposed delivery outcome.** Demonstrate the customer-to-delivery workflow and prepare a tested, reproducible Docker release for submission.

## 2. Sprint backlog

Priorities are proposed for team review. The primary owner coordinates the work, and teammates can contribute.

| Issue | Description | Priority | Primary owner | Blocked by |
| --- | --- | --- | --- | --- |
| [#165] | Make checkout retry-safe and preserve snapshots | High | Turbileg | None |
| [#166] | Track and cancel orders in the customer UI | High | Turbileg | [#163], [#165] |
| [#167] | Manage accounts and delivery addresses | Medium | Johan | None |
| [#108] | Change an order address before dispatch | Low | Ian | [#162] |
| [#109] | Choose delivery or pickup at checkout | Low | Turbileg | None |
| [#162] | Progress and cancel orders | High | Ian | None |
| [#163] | Create, assign, and complete deliveries | High | Johan | [#162] |
| [#150] | Isolate persistence fixtures | Medium | Johan | None |
| [#169] | Test the end-to-end M3 workflow | High | Ian | [#150], [#163], [#164], [#165] |
| [#161] | Fix Swagger Authorize | Medium | Isaac | None |
| [#164] | Report revenue, popular items, and order counts | Medium | Ian | [#162] |
| [#168] | Manage menus, fulfillment, and reports in the operator UI | High | Isaac | [#163], [#164] |
| [#170] | Build and export both Docker images | High | Turbileg | [#161], [#166], [#167], [#168], [#169] |
| [#172] | Finalize release documentation and presentation | High | Isaac | [#170] |
| [#171] | Verify clean Docker deployment and demo accounts | High | Johan | [#172] |
| [#173] | Prepare and submit the Canvas release PDF | High | Isaac | [#171] |

## 3. Task decomposition

### [#162] — Progress and cancel orders

- [ ] Define allowed states, cancellation rules, and authorized actors.
- [ ] Implement service transitions and ownership checks.
- [ ] Refund the demo balance exactly once after eligible cancellation.
- [ ] Test rejected transitions, retries, legacy orders, and persistence.
- [ ] Document state transitions and API conflicts.

### [#163] — Create, assign, and complete deliveries

- [ ] Create delivery records and prevent duplicate active deliveries.
- [ ] Add driver assignment, dispatch, and completion.
- [ ] Keep order and delivery writes consistent.
- [ ] Test permissions, failure recovery, and completion.
- [ ] Document which service owns each state transition.

### [#165] — Make checkout retry-safe and preserve snapshots

- [ ] Validate checkout and use API-calculated prices.
- [ ] Persist order, pricing, and delivery snapshots.
- [ ] Prevent duplicate orders and charges on retry.
- [ ] Test partial writes and later changes to menus or addresses.
- [ ] Document recovery and persistence limitations.

### [#167] — Manage accounts and delivery addresses

- [ ] Connect sign-up and display field validation feedback.
- [ ] Wire profile changes, address edits, and deactivation.
- [ ] End the session after successful deactivation.
- [ ] Test registration, sign-in, and saved order addresses.
- [ ] Document the supported account workflows.

### [#168] — Manage menus, fulfillment, and reports in the operator UI

- [ ] Review existing menu UI work and finish menu write flows.
- [ ] Wire authorized order and delivery controls.
- [ ] Connect the read-only reporting views.
- [ ] Test ownership, state conflicts, and access errors.
- [ ] Add owner and administrator demo steps.

### [#169] — Test the end-to-end M3 workflow

- [ ] Set up isolated fixtures for end-to-end coverage.
- [ ] Exercise checkout through delivery and reporting.
- [ ] Cover cancellation, repricing, and account updates.
- [ ] Run the full suite and verify committed data files stay unchanged.
- [ ] Record test results for teammate review.

### [#170] — Build and export both Docker images

- [ ] Prepare separate Dockerfiles and a release Compose configuration.
- [ ] Verify browser access to the API and JSON persistence.
- [ ] Build and export both archives from the assessed commit.
- [ ] Test image loading and Compose startup without rebuilding or pulling.
- [ ] Document image tags, platform, and download links.

### [#173] — Prepare and submit the Canvas release PDF

- [ ] Confirm the release tag and assessed commit.
- [ ] Link the repository, project board, and exact tested archives.
- [ ] Collect team-approved contribution percentages.
- [ ] Verify reviewer access to both archives and check the PDF links.
- [ ] Submit to Canvas and confirm the submission.

## 4. Dependencies and integration

Arrows point from the blocking issue to the work that depends on it.

| Dependency | Related issues | Responsible | Planned resolution |
| --- | --- | --- | --- |
| Order lifecycle contract | [#162] → [#163], [#164], [#108] | Ian and Johan | Agree on legal transitions, permissions, and when a delivery address becomes locked. |
| Fulfillment and customer UI | [#163], [#165] → [#166] | Johan and Turbileg | Connect the UI to the order and delivery APIs. Check status, ownership, and cancellation feedback together. |
| Reporting and operator UI | [#163], [#164] → [#168] | Johan, Ian, and Isaac | Agree on response fields and roles, then verify the operator flow using integrated data. |
| Workflow test inputs | [#150], [#163], [#164], [#165] → [#169] | Johan, Ian, and Turbileg | Use isolated data and run checkout through reporting. Attach results to the pull request. |
| Final image export | [#161], [#166], [#167], [#168], [#169] → [#170] | Turbileg and the team | Start Docker setup early. Export the final images after the feature and integration work is ready. |
| Release handoffs | [#170] → [#172] → [#171] → [#173] | Turbileg, Isaac, and Johan | Export the images, finalize release instructions, verify both archives in clean Docker, then submit the PDF. |

### Integration plan

Agree on API contracts before wiring dependent interfaces. Merge focused pull requests after teammate review and passing CI. Run the end-to-end suite on the combined changes, record the assessed commit, then verify the exact image archives in a clean Docker environment.

## 5. Risks and potential blockers

| Risk or blocker | Impact | Planned action | Owner |
| --- | --- | --- | --- |
| Order or delivery transitions diverge | Invalid fulfillment states | Review and test the shared transition contract before wiring UI flows. | Ian and Johan |
| Partial checkout writes | Duplicate orders or charges | Test interrupted writes and repeat attempts using isolated stores. | Turbileg |
| Fixtures depend on demo data | Intermittent test results | Use explicit seeded and empty fixtures, then verify repeat runs. | Johan |
| Docker startup or archive access fails | The release cannot be evaluated | Test the exact archives on clean Docker and verify reviewer download access. | Johan and Turbileg |
| Release details or availability are unconfirmed | Submission timing slips | Confirm the sprint end date, required release tag, and contribution figures. | Isaac and Turbileg |

## 6. Definition of done

- [ ] Requirements and acceptance criteria are satisfied.
- [ ] Business logic is implemented in the appropriate service layer.
- [ ] Persistence is handled through the repository layer.
- [ ] Appropriate unit tests are included.
- [ ] Appropriate integration and API tests are included.
- [ ] Tests pass.
- [ ] At least one teammate has reviewed the code.
- [ ] Review feedback has been addressed.
- [ ] Documentation has been updated where necessary.
- [ ] The change is integrated into the team’s working version.
- [ ] No known critical defects remain.

## 7. Sprint commitment

Check each box after the team member confirms their responsibilities.

- [ ] **Turbileg Uurtsaikh** — Checkout, customer order tracking, pickup, and Docker image export. ([#165], [#166], [#109], [#170])
- [ ] **Johan Gonzaga** — Accounts, deliveries, test fixtures, and clean Docker verification. ([#167], [#163], [#150], [#171])
- [ ] **Ian Robles Regalado** — Order lifecycle, order address changes, reporting, and end-to-end workflow testing. ([#162], [#108], [#164], [#169])
- [ ] **Isaac Meyer** — Swagger, operator UI, release documentation, presentation, and Canvas submission. ([#161], [#168], [#172], [#173])

## Meeting notes

The GitHub board records four epics, 16 assigned sub-issues, and 19 direct dependencies. Duplicate cards were archived after their requirements were consolidated.

**For the team to confirm.** The December sprint end day, proposed priorities, and each member’s commitment.

### Release handoff for #172

The draft release contains two tested Linux amd64 archives built at
`5b8396423b1c47b465cb07c11b917cf9615038b0`. The
[grader walkthrough](../docs/milestone3/README.md#grader-walkthrough),
[verification and approved PRs](../docs/milestone3/verification.md), and
[eight-minute presentation plan](../docs/milestone3/presentation.md) are
available for team review. Confirm the presenter lineup and teaching team's
tag. The independent archive check and Canvas submission remain with #171
and #173.

<!-- Add further meeting notes here. -->

[#108]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/108
[#109]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/109
[#150]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/150
[#161]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/161
[#162]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/162
[#163]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/163
[#164]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/164
[#165]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/165
[#166]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/166
[#167]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/167
[#168]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/168
[#169]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/169
[#170]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/170
[#171]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/171
[#172]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/172
[#173]: https://github.com/Hamb01/BlueBaboons_COSC310/issues/173
