# Judge Demo Script

## Before the demo

1. Install the requirements, create `.env`, and set a unique `APP_SECRET_KEY` as described in the README.
2. Run `python -m app.seed_demo` once. It creates two local demonstration accounts and asks the real CLIP and Sentence Transformer models to compare the sample photos and reports.
3. Start the server with `python -m uvicorn app.main:app --reload --env-file .env`.
4. Register a third account for the staff reviewer and promote it with `python -m app.make_admin staff@example.test`.
5. Open three browser profiles (or sign in/out during the demo) for the lost reporter, item holder, and staff reviewer. Use the local-only credentials printed by the seeder.

## Live presentation (about 4 minutes)

1. **Frame the problem.** On the landing page, explain that people lose items and public posts often reveal too many private details.
2. **Show privacy.** Sign in as the lost reporter. Open the private match card and point out that the report description and answer are not shown to the other account.
3. **Explain the real AI lead.** Show the side-by-side report photos, combined score, four individual scores, model names, date gap, and shared coarse-area terms. Explain that the score is evidence for review, not a claim that ownership has been proven.
4. **Verify with a private clue.** As the lost reporter, answer `gold thread`. Switch to the item-holder account and accept the claim only after reviewing it.
5. **Plan a safe handoff.** As one participant, propose a public venue such as the campus security desk and a future local date/time. The other participant accepts.
6. **Show staff oversight.** Sign in as staff. Open Admin operations, inspect the real persisted agent runs (agent, measured duration, result/error) and audit events, then approve the recovery plan.
7. **Complete with both people.** Each participant separately confirms the handoff. The match becomes recovered; show the changed dashboard analytics and notifications.
8. **Close on trust.** State the limitations plainly: similarity is not identity proof, the location signal is text overlap rather than a map, and notifications are in-app for this prototype.

## Optional report-from-scratch walkthrough

Register two fresh user accounts. The first submits a lost report with a clear photo, a general area, a private description, and a secret ownership question. The second submits a found report with a similar photo and details. The report response includes the number of complementary candidates analyzed; a match appears only when the real model score meets the configured threshold. Complete the same verification, holder-review, participant, and staff stages above.

The exact score is model- and input-dependent. Do not promise a match before a run. First-time inference may take longer while local model weights load.
