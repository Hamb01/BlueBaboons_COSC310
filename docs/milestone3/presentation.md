# Milestone 3 presentation

[Open the six-slide presentation](presentation.pdf).

Eight minutes total. This draft assumes three presenters. Confirm the lineup
before rehearsing and give each presenter the same speaking time.

| Time | Speaker | Slide and demonstration |
| --- | --- | --- |
| 0:00?0:30 | Turbileg Uurtsaikh | Slide 1. Introduce the customer-to-delivery goal and the two fulfillment choices. |
| 0:30?2:40 | Turbileg Uurtsaikh | Slide 2. Place a delivery order and point out the pickup option. Open **My orders** and show the saved address. Explain the checkout journal and why a retry reuses the saved attempt. |
| 2:40?3:55 | Ian Robles Regalado | Slide 3. Explain the placed/preparing/ready transitions and when a cancellation restores demo credit. Show the original address alongside a changed destination. |
| 3:55?5:20 | Ian Robles Regalado | Slide 4. Compare reports for admin and owner. Explain why revenue uses delivered order snapshots and status counts include cancelled orders. |
| 5:20?6:45 | Isaac Meyer | Slide 5. In the operator UI, show readiness, driver assignment, and dispatch. Explain why driver assignment and transitions are enforced on the server. |
| 6:45?8:00 | Isaac Meyer | Slide 6. Show the two Docker archives and the tested Compose startup. Close with the verification results and how a grader can reproduce the demo. |

## Rehearsal setup

- Load both archives and start the [release Compose stack](README.md#load-and-run).
- Keep a customer session and an admin session open in separate browser profiles.
- Stage one placed delivery for the operator walkthrough and one delivered
  order for reporting. Leave a pickup example and a cancelled order in history.
- Each presenter should explain their contribution and the reason for their
  design decision in their own words. Use the slide captions as cues.
- If a live step takes longer than planned, switch to the staged example and
  continue at the next timed handoff.
