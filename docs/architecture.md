# System Architecture

## Runtime architecture

```mermaid
flowchart LR
  Person[Reporter / item holder] --> Browser[Responsive HTML, CSS, JavaScript SPA]
  Browser -->|Same-origin JSON, multipart, HttpOnly session cookie| API[FastAPI routes]
  API --> Auth[Authentication and authorization]
  API --> Upload[Image validation, resize, metadata removal]
  API --> Store[(SQLite)]
  API --> Agents[Python agent coordinator]
  Agents --> Clip[Image Analysis Agent · pretrained CLIP]
  Agents --> Text[Description Analysis Agent · Sentence Transformer]
  Agents --> Time[Time Analysis Agent · date window]
  Agents --> Area[Location Analysis Agent · coarse text overlap]
  Clip --> Combine[Matching Agent · weighted score and explanation]
  Text --> Combine
  Time --> Combine
  Area --> Combine
  Combine --> Store
  Combine --> Notice[Notification Agent]
  Browser --> Verify[Verification Agent · hashed private clue]
  Verify --> Store
  Staff[Authorized staff/admin] -->|Staff dashboard| API
  API --> Telemetry[Agent execution log and audit log]
  Telemetry --> Store
```

The frontend and API are served from the same FastAPI application. User report content and uploaded photos stay private; the API exposes only participant-authorized match metadata and images. SQLite is initialized additively on app startup so the existing database is retained.

## Seven-agent workflow

```mermaid
sequenceDiagram
  participant U as Reporter
  participant A as FastAPI
  participant I as Image Analysis Agent
  participant D as Description Analysis Agent
  participant T as Time Analysis Agent
  participant L as Location Analysis Agent
  participant M as Matching Agent
  participant N as Notification Agent
  participant V as Verification Agent
  participant H as Item holder
  participant S as Authorized staff
  U->>A: Submit report and private photo
  A->>A: Validate, normalize photo, check exact duplicate
  A->>I: Compare normalized images with CLIP embeddings
  I-->>M: Measured image cosine similarity
  A->>D: Compare descriptions with text embeddings
  D-->>M: Measured semantic cosine similarity
  A->>T: Compare reported dates
  T-->>M: 30-day time relevance and days apart
  A->>L: Compare coarse area labels
  L-->>M: Token overlap and shared terms
  M->>M: Weighted score and evidence explanation
  M->>N: Persist a lead above configured threshold
  N-->>U: Private in-app lead notification
  N-->>H: Private in-app lead notification
  U->>V: Submit answer to private ownership question
  V->>H: Successful clue response awaits holder review
  H->>A: Accept or dismiss claim
  U->>A: Propose public handoff time and venue
  H->>A: Accept recovery plan
  A->>S: Set recovery to pending staff review
  S->>A: Approve or decline recovery plan
  U->>A: Confirm handoff
  H->>A: Confirm handoff
  A->>N: Update both participants and audit status
```

The four comparison agents execute on candidate pairs. Verification and notification agents run when their corresponding workflow actions occur. Each actual execution writes its task, completion/error status, elapsed time, and privacy-safe result summary to `agent_runs`. Agent readiness is separate from the persisted execution history.

### Scoring and explanation

The Matching Agent calculates:

```text
combined = 0.40 × image + 0.35 × description + 0.15 × time + 0.10 × location
```

- Image: cosine similarity from normalized pretrained CLIP image vectors, clamped to 0–1 for display.
- Description: cosine similarity from normalized Sentence Transformer vectors, clamped to 0–1.
- Time: `max(0, 1 - days_apart / 30)`.
- Location: Jaccard overlap of normalized words in coarse area labels.
- Candidate: combined score meets `MATCH_THRESHOLD` (default 0.38). This is a ranking threshold, not a probability or ownership decision.

The stored `details_json` includes days apart and shared area terms; the UI combines those recorded details with actual per-signal scores to explain a lead.

## Database schema

```mermaid
erDiagram
  USERS ||--o{ SESSIONS : owns
  USERS ||--o{ REPORTS : submits
  USERS ||--o{ NOTIFICATIONS : receives
  USERS ||--o{ RECOVERIES : proposes
  USERS ||--o{ RECOVERIES : reviews_as_staff
  USERS ||--o{ AUDIT_LOGS : acts_in
  REPORTS ||--o{ MATCHES : lost_side
  REPORTS ||--o{ MATCHES : found_side
  MATCHES ||--o{ NOTIFICATIONS : triggers
  MATCHES ||--o| RECOVERIES : advances_to
  REPORTS ||--o{ AGENT_RUNS : analyzed_in
  MATCHES ||--o{ AGENT_RUNS : executed_for
  USERS {
    int id PK
    text name
    text email UK
    text password_hash
    text role
    text created_at
  }
  SESSIONS {
    text token_hash PK
    int user_id FK
    text expires_at
  }
  REPORTS {
    int id PK
    int user_id FK
    text report_type
    text title
    text category
    text description
    text item_date
    text location
    text image_path
    text secret_question
    text secret_answer_hash
    text content_hash
    text status
  }
  MATCHES {
    int id PK
    int lost_report_id FK
    int found_report_id FK
    float score
    text signals_json
    text models_json
    text details_json
    text status
  }
  RECOVERIES {
    int id PK
    int match_id FK
    int proposed_by FK
    text public_meeting_place
    text proposed_time
    text status
    text staff_decision
    int staff_reviewed_by FK
    text completed_at
  }
  NOTIFICATIONS {
    int id PK
    int user_id FK
    int match_id FK
    text message
    bool is_read
  }
  AGENT_RUNS {
    int id PK
    text trace_id
    int report_id FK
    int match_id FK
    text agent_name
    text task
    text status
    float duration_ms
    text result_summary
    text error_type
  }
  AUDIT_LOGS {
    int id PK
    int actor_id FK
    text event
    text subject_type
    int subject_id
    text details_json
  }
```

`login_attempts` stores short-lived SHA-256 hashes of normalized email identities with timestamps. The report `content_hash` fingerprints the normalized title/category/description/date/area and re-encoded photo for exact same-user, same-type open-report duplicate checks. The separate submission key handles network retries.

## Security boundaries

- Every private API route requires a valid session; user report and match queries are scoped to the authenticated user.
- A match image is served only if the requester owns either report participating in that match.
- Admin endpoints require the role created through the trusted `app.make_admin` command; account registration cannot self-assign a role.
- Secret answers are HMAC digests and are neither returned nor included in telemetry. A correct response still requires item-holder review.
- A participant-approved recovery remains `pending_staff` until an admin approves it; completion is then confirmed independently by both participants.
- Uploaded images are content-validated, bounded by byte and pixel limits, resized, and re-encoded before they are used by AI.
