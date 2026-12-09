# Verification Report

## Automated checks run

Command:

```powershell
.venv\Scripts\python.exe -m pytest -q
```

Final result: **6 passed in 21.55 seconds**. The end-to-end test loaded the configured pretrained CLIP and Sentence Transformer models and computed image/text scores; the test asserts the returned model names, each bounded signal, and the configured weighted-score calculation.

Python syntax compilation also passed:

```powershell
.venv\Scripts\python.exe -m compileall -q app tests
```

The local app was also opened in a browser. Home, login, registration, dashboard, both report forms, match dashboard, verification, and notifications were checked at 375, 430, 768, 1366, and 1920 CSS pixels. Each reported no document-width overflow. Browser console error/warning collection was empty for those pages. Admin endpoints and access checks were exercised in the automated suite; the current signed-in browser account was not elevated to admin for the visual pass.

## Workflow coverage

- Registration, duplicate account rejection, login, salted password storage, cookie attributes, session expiry, logout, and authentication requirements.
- Valid report creation; exact duplicate rejection; submission-key retry idempotency; image content validation, size/pixel limits, resize/re-encode, and cleanup after model failure.
- Real two-user lost-to-found model comparison and all four measured score dimensions; model identifiers and weighted combined score; stored date/location explanation details.
- User-scoped reports and matches; private image access; notification ownership and mark-read authorization.
- Category/search results, user-specific analytics, throttled sign-in attempts, secure response headers, and duplicate notification suppression.
- Private ownership answer failure/success and holder review.
- Public meeting location and timezone/future-date validation; participant acceptance; rejection of early completion; authorized staff approval; two separate final confirmations.
- Seven agents represented in actual execution history across comparison, notifications, and verification; staff-only execution and audit APIs; database-backed user analytics and recovery counts.
- Admin authorization and privacy-safe report moderation view.
- Frontend route names, core assets, premium styles, lazy-loaded match photos, explanation content, and submission duplicate guard.

## Test cases failed

- None in the automated suite run above.
- `node --check frontend/app.js` was unavailable because Node.js is not installed. The app JavaScript was instead exercised in the browser across the tested routes; no console errors or warnings were recorded.

## Scope and limitations

- The suite has six test functions, with multi-step assertions in the workflow test. It is not exhaustive fuzz, penetration, load, or deployment testing.
- It validates local API and service behavior. External email/SMS delivery, multi-worker SQLite contention at production scale, and GPU execution are not covered.
- The model comparison has a local end-to-end assertion against synthetic test photos, not a benchmark across a labeled real-world lost/found dataset. Similarity remains a lead, not an identity determination.
- The admin view was API- and authorization-tested but not manually opened in the browser during the visual pass; the existing signed-in account was deliberately left unchanged.
