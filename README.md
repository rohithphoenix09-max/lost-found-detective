# The Lost & Found Detective

An AI-assisted lost-and-found prototype built with FastAPI, SQLite, and a responsive HTML/CSS/JavaScript frontend. Real pretrained image and text models compare reports and rank potential leads. The models never verify ownership: people review the private clue, agree on a public handoff, and an authorized staff member approves the recovery plan.

## What works

- Account registration and login using salted scrypt password hashes and hashed, HttpOnly sessions.
- Private lost and found reports with image validation, metadata removal, category tags, and exact duplicate protection.
- Real CLIP image embeddings, Sentence Transformer text embeddings, date relevance, and coarse location overlap.
- Explainable combined scoring with the four measured signals and the model names used.
- Seven Python agents with database-backed execution status, task, result, duration, and error records.
- Account-scoped search, actual database analytics, private notifications, and audit events.
- Claim question and holder review, participant-approved public meeting, staff approval, and two-party completion.
- Admin center for agent execution history, safe audit metadata, report moderation, and staff recovery decisions.
- Opt-in demo seed and automated end-to-end testing using the real pretrained models.

## Requirements

- Python 3.11 or newer (the deployment CPU-only PyTorch wheel requires it).
- Internet for installing packages and the first download of model weights. Later inference runs locally.
- About 1–2 GB free disk for the Python dependencies and model weights.
- CPU is supported. This prototype configures both models to use CPU.

For Vercel/Netlify deployment settings and the important backend storage limits, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Run locally (Windows PowerShell)

```powershell
cd D:\lost-found-detective
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
$appSecret = (.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))")
(Get-Content .env) -replace '^APP_SECRET_KEY=.*', "APP_SECRET_KEY=$appSecret" | Set-Content .env
python -m uvicorn app.main:app --reload --env-file .env
```

If PowerShell blocks environment activation, call `.venv\Scripts\python.exe` directly. Open `http://127.0.0.1:8000` and create an account. A first potential match loads `openai/clip-vit-base-patch32` and `sentence-transformers/all-MiniLM-L6-v2`. The app returns a clear error if the real models are unavailable; it does not substitute fabricated scores.

To grant an existing account the prototype's staff/admin role:

```powershell
.venv\Scripts\python.exe -m app.make_admin your@email.example
```

Sign out and back in for the new role to appear in the current session.

## Demo mode

With the same `.env` and environment as the web app, run:

```powershell
.venv\Scripts\python.exe -m app.seed_demo
```

This opt-in command adds two sample users, private sample photos, lost/found reports, and runs the same real model pipeline used by report submission. It calculates the score against `MATCH_THRESHOLD`; it does not insert a predetermined match. The command prints local-only demonstration credentials. Do not use those credentials in a shared deployment. The seed refuses to overwrite existing demo accounts.

## Seven agents

| Agent | Responsibility |
| --- | --- |
| Image Analysis Agent | Pretrained CLIP image embeddings and cosine similarity. |
| Description Analysis Agent | Pretrained Sentence Transformer embeddings and cosine similarity. |
| Time Analysis Agent | Date proximity using a linear 30-day relevance window. |
| Location Analysis Agent | Jaccard overlap of normalized, user-entered coarse-area terms; no GPS. |
| Matching Agent | Combines the four recorded scores with 40/35/15/10 percent weights. |
| Verification Agent | Checks a private answer against a keyed digest; a successful answer still needs holder review. |
| Notification Agent | Creates private in-app match and recovery updates, suppressing repeated identical messages. |

Similarity signals are clipped to the 0–1 display range. The default lead threshold is `MATCH_THRESHOLD=0.38`. A threshold lead is not a probability or proof; judge it with the signal breakdown and explanation. The admin intelligence center reads persisted backend execution events, not fabricated live activity.

## Privacy and safe recovery

- Reports require sign-in and report lists are account-scoped. Candidate model work is private to the backend. Photos are served to the reporter and the participants of an actual potential match only.
- Public match data omits descriptions, email addresses, private answers, and answer digests. Admin report views omit descriptions and verification answers. Agent/audit telemetry stores safe summaries, not user descriptions or answers.
- Uploads are limited to 5 MB and 20 megapixels, validated from image contents, resized to 2048 pixels, and re-encoded as JPEG to remove metadata.
- Passwords use salted scrypt. Session tokens are random and stored hashed in SQLite; the browser cookie is HttpOnly and SameSite=Strict. Configure a unique `APP_SECRET_KEY` (at least 32 characters) and set `COOKIE_SECURE=1` behind HTTPS.
- Authentication throttles repeated attempts by a hash of the normalized email for a 15-minute window. Report submissions support retry idempotency and an exact canonical duplicate fingerprint.
- Responses include a restrictive same-origin Content Security Policy, clickjacking and MIME-sniffing protection, a referrer policy, and disabled camera/microphone/location permissions. Readiness checks do not import the heavy model libraries; model initialization is deferred until inference.
- Ownership is never decided by AI. The lost reporter answers the private question, the item holder reviews the claim, both participants accept a public recovery plan, staff approves it, and both participants confirm the completed handoff.

## API overview

- `POST /api/register`, `POST /api/login`, `POST /api/logout`, `GET /api/me`
- `POST /api/reports`, `GET /api/reports/mine?q=...&category=...`, `GET /api/analytics`
- `GET /api/matches`, `POST /api/matches/{id}/verify`, `POST /api/matches/{id}/review`
- `POST /api/matches/{id}/recovery`, `/recovery/decision`, `/recovery/complete`
- `GET /api/notifications`, `POST /api/notifications/{id}/read`, `GET /api/health`
- Admin only: `GET /api/admin/overview`, `/agent-runs`, `/audit-logs`, `POST /api/admin/recoveries/{id}/decision`, `POST /api/admin/reports/{id}/status`

## Tests

Run:

```powershell
.venv\Scripts\python.exe -m pytest -q
```

The end-to-end test loads actual CLIP and Sentence Transformer models and drives registration, lost/found reporting, model scoring, notifications, ownership verification, holder review, public recovery agreement, staff approval, and both handoff confirmations. Security/regression tests cover session/password handling, upload validation, duplicate/idempotent submissions, permission boundaries, admin privacy, and safe AI failure. See [the test report](docs/test-report.md).

## Data and known limitations

SQLite is stored at `data/lost_found_mvp.db`; private uploads are under `storage/uploads/`. These runtime directories are excluded from Git. Startup adds missing columns/tables without dropping existing records. This is a local single-node hackathon prototype: notifications are in-app only, location uses text overlap rather than maps/geocoding, and staff/admin uses a single role. Model weights must be downloaded once and CPU inference can take noticeable time. Production deployment would need HTTPS, independent staff permissions, retention controls, abuse/image moderation, backup and monitoring, and a multi-process job queue before handling real public traffic.

## Presentation material

- [Architecture, AI workflow, and database diagrams](docs/architecture.md)
- [Judge demonstration script](docs/demo-script.md)
- [Automated test report and limitations](docs/test-report.md)
