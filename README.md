# hslinear-demo

A standalone FastAPI service that syncs **Linear** project/issue updates with **HubSpot** deal stages. A simplified rebuild of a Linear ↔ HubSpot integration originally built for an internal company bot.

## Important

The milestone names, stage groups, and deal stage mappings 
in this app are hardcoded to match a specific Linear/HubSpot 
setup. To adapt this for a different organization you would need 
to update:

- `DealStage` enum in `deal_update_logic.py` — change to your 
  HubSpot pipeline stage IDs
- `Milestone` and `IssueTemplate` enums — change to match your 
  Linear milestone names
- `MilestoneGroups.MILESTONE_STAGE_GROUPS` — change to reflect 
  which milestones should trigger which stage changes
- Any custom HubSpot properties referenced (e.g. `loi_sign_date`)
  must be created in your HubSpot account first

## What It Does

Listens for webhooks from Linear and automatically updates a matching HubSpot deal.

Linear project created → creates a matching deal in HubSpot
Linear project set to In Progress → advances the HubSpot deal stage
Linear milestones completed → triggers stage progression
"Attach signed LOI" issue Done → sets loi_sign_date property on the deal
"Asset allocation mix" updated → creates or updates a note on the deal

The connection between systems is the **deal name** — a Linear project named `"Acme Capital Fund"` is matched to a HubSpot deal with the exact same name.

---

## Deal Stage Mapping

Uses HubSpot's default Sales Pipeline stages:

| Linear Milestone         | HubSpot Stage               |
|--------------------------|-----------------------------|
| RIA Internal Signoff     | Appointment Scheduled       |
| Deployment               | Qualified To Buy            |
| Partner Firm Rollout     | Presentation Scheduled      |
| Fund Launch              | Decision Maker Bought-In    |
| Lost                     | Closed Lost                 |

Stages only move **forward** — the app will never downgrade a deal stage.

---

## How a Webhook Flows Through the Code

Linear (event happens)
↓
app/routes/linear_triggers.py ← receives the webhook
↓
app/auth.py ← validates the Linear signature
↓
app/funcs/linear_triggers_helper_funcs.py ← decides what to do
↓
app/funcs/deal_update_logic.py ← milestone/stage logic
↓
app/services/hubspot_service.py ← writes changes to HubSpot
app/services/linear.py ← reads data from Linear
↓
app/services/get_secret.py ← supplies API keys to everything

---

## Project Structure

app/
├── main.py # FastAPI app, registers routes
├── auth.py # Linear webhook signature validation
├── routes/
│ └── linear_triggers.py # POST /linear/webhook
├── funcs/
│ ├── deal_update_logic.py # DealStage, MilestoneGroups, DealUpdateLogic
│ └── linear_triggers_helper_funcs.py # handle_project_creation, handle_issue_or_project_update etc.
└── services/
├── get_secret.py # reads from env vars, AWS Secrets Manager fallback
├── aws.py # boto3 Secrets Manager client
├── hubspot_service.py # HubSpot API wrapper
└── linear.py # Linear GraphQL API wrapper

---

## Setup

### Requirements

- Python 3.12+
- [Poetry](https://python-poetry.org/)
- HubSpot account with a Private App (Deals read/write scopes)
- Linear account with a Personal API key and webhook configured

### Install dependencies

```bash
poetry install
```

### Environment variables

Create a `.env` file in the project root:

```bash
ENV=dev
HUBSPOT_API_KEY=pat-na2-your-token-here
LINEAR_API_KEY=lin_api_your-key-here
LINEAR_WEBHOOK_SIGNING_SECRET=lin_wh_your-secret-here
```

### Run locally

```bash
poetry run uvicorn app.main:api_app --reload --port 8080
```

- Healthcheck: `http://127.0.0.1:8080/healthcheck`
- API docs: `http://127.0.0.1:8080/docs`

### Expose locally for webhook testing

Use [ngrok](https://ngrok.com/) to give Linear a public URL pointing at your local server:

```bash
ngrok http 8080
```

Point your Linear test webhook at: https://<your-ngrok-url>.ngrok-free.app/linear/webhook

---

## Linear Setup

1. Create a Linear project — name must exactly match a HubSpot deal name
2. Add these milestones (names must match exactly):
   - `Pre-reqs`
   - `Draft Fund Formation Documents`
   - `Select Underlying Managers`
   - `Operations Kick Off`
   - `Finalized Software Instance`
   - `Finalize Fund Formation Docs`
   - `Custodian Recognition`
   - `Reporting Provider Recognition`
3. Inside `Pre-reqs` add an issue titled exactly `Attach signed LOI`
4. Create a webhook in Linear → Settings → API → Webhooks, scoped to Issues and Projects

---

## Deployment

Deployed on [Render](https://render.com) as a Python web service connected to this GitHub repo.

**Build command:**
```bash
pip install poetry && poetry install --no-root
```

**Start command:**
```bash
poetry run uvicorn app.main:api_app --host 0.0.0.0 --port $PORT
```

**Health check path:** `/healthcheck`

Environment variables are set in the Render dashboard (same keys as `.env` above).

Production webhook URL: https://hslinear-demo.onrender.com/linear/webhook

Every push to `main` triggers an automatic redeploy.

---

## Notes

- This is a learning/demo rebuild — business logic mirrors the original but uses HubSpot's default pipeline stages instead of the original company's custom pipeline IDs
- Secrets are read from environment variables first, with an optional AWS Secrets Manager fallback in `app/services/aws.py`
- No Slack bot or scheduler included — this covers only the Linear ↔ HubSpot sync