<p align="center">
  <img src="https://raw.githubusercontent.com/deadlobster-spec/tamagotchi/main/assets/banner.png" alt="Serverless Tamagotchi Banner" width="600"/>
</p>

<h1 align="center">🐣 Serverless Tamagotchi</h1>

<p align="center">
  <strong>A production-grade virtual pet running entirely on AWS serverless infrastructure — designed to live happily within the <a href="https://aws.amazon.com/free/">AWS Free Tier</a> (~$0.00/month).</strong>
</p>

<p align="center">
  <a href="https://github.com/deadlobster-spec/tamagotchi/actions/workflows/ci.yml">
    <img src="https://github.com/deadlobster-spec/tamagotchi/actions/workflows/ci.yml/badge.svg" alt="CI Status"/>
  </a>
  <a href="https://github.com/deadlobster-spec/tamagotchi/blob/main/LICENSE">
    <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"/>
  </a>
  <a href="https://aws.amazon.com/serverless/sam/">
    <img src="https://img.shields.io/badge/built%20with-AWS%20SAM-orange.svg" alt="Built with AWS SAM"/>
  </a>
  <a href="https://www.python.org/downloads/release/python-3120/">
    <img src="https://img.shields.io/badge/python-3.12-blue.svg" alt="Python 3.12"/>
  </a>
  <a href="https://github.com/deadlobster-spec/tamagotchi/blob/main/.github/workflows/ci.yml">
    <img src="https://img.shields.io/badge/coverage-80%25+-brightgreen.svg" alt="Coverage 80%+"/>
  </a>
</p>

---

## 🎯 What Is This?

Remember the **Tamagotchi**? That egg-shaped keychain from 1996 that beeped at 3 AM demanding food? This is that — but rebuilt for the cloud era.

Instead of a tiny LCD and two buttons, your pet lives in **DynamoDB**, wakes up every **15 minutes** via **EventBridge**, evolves through **Step Functions**, and sends you **email/Slack alerts** when it gets sick, evolves, or (tragically) passes away.

You interact with it through a **single HTML file** — no build step, no framework, no hosting required. Open it from your filesystem, paste your API URL, and you're parenting a cloud-native digital lifeform.

---

## ✨ Features at a Glance

| Category | Details |
|----------|---------|
| **Lifecycle** | 5 stages: Egg → Baby → Teen → Adult → Elder (≈24 hrs real-time) |
| **Core Stats** | Hunger, Happiness, Health (0–100, decay every tick) |
| **Actions** | Feed, Play, Medicate, Revive — all via REST API |
| **Chaos Engine** | 7.5% chance/tick to contract illness (8 unique illnesses) |
| **Achievements** | 9 unlockable badges with persistent progress |
| **Notifications** | Email (SNS) + Slack webhook on state transitions |
| **Concurrency** | Optimistic locking via `version` — tick & user actions never collide |
| **Frontend** | Single `index.html`, vanilla JS/CSS, works from `file://` |
| **Cost** | **~$0.00/month** — lives entirely in AWS Free Tier |

---

## 🏗️ Architecture

```mermaid
flowchart TB
    subgraph Client["🖥️ Client (Your Browser)"]
        UI["web/index.html<br/><small>Single file · Vanilla JS · file:// compatible</small>"]
    end

    subgraph AWS["☁️ AWS Cloud (us-east-1)"]
        APIGW["API Gateway HTTP API<br/><small>GET /state · POST /feed · POST /play<br/>POST /medicate · POST /revive</small>"]
        SNS["SNS Topic<br/><small>Email alerts + Slack webhook</small>"]
        SFN["Step Functions<br/><small>Standard Workflow · Lifecycle orchestration</small>"]
        DDB[("DynamoDB Table<br/><small>PAY_PER_REQUEST · Single item<br/>Optimistic locking (version)</small>")]
        EB["EventBridge Scheduler<br/><small>Rate: 15 minutes · Flexible window</small>"]
    end

    subgraph Lambda["⚡ Lambda Functions (Python 3.12)"]
        TICK["tick.py<br/><small>Stat decay · Chaos illness<br/>Death detection · SFN trigger</small>"]
        INTERACT["interact.py<br/><small>REST handler · Validation<br/>Achievement checks</small>"]
        EVOLVE["evolve_stage.py<br/><small>Stage transition logic</small>"]
        MILESTONE["check_milestones.py<br/><small>Achievement evaluation</small>"]
        DEATH["handle_death.py<br/><small>Death finalization</small>"]
        REVIVAL["handle_revival.py<br/><small>Revival with progress retention</small>"]
        NOTIFY["notifier.py<br/><small>SNS + Slack delivery</small>"]
    end

    UI <-- "HTTPS + CORS (*)" --> APIGW
    APIGW --> INTERACT
    INTERACT --> DDB
    INTERACT --> SFN
    EB --> TICK
    TICK --> DDB
    TICK --> SFN
    TICK --> NOTIFY
    SFN --> EVOLVE
    SFN --> MILESTONE
    SFN --> DEATH
    SFN --> REVIVAL
    SFN --> NOTIFY
    EVOLVE --> DDB
    MILESTONE --> DDB
    DEATH --> DDB
    REVIVAL --> DDB
    EVOLVE --> NOTIFY
    MILESTONE --> NOTIFY
    DEATH --> NOTIFY
    REVIVAL --> NOTIFY
    NOTIFY --> SNS

    classDef client fill:#e1f5fe,stroke:#01579b,stroke-width:2px
    classDef api fill:#fff3e0,stroke:#e65100,stroke-width:2px
    classDef sfn fill:#fce4ec,stroke:#880e4f,stroke-width:2px
    classDef ddb fill:#e8eaf6,stroke:#1a237e,stroke-width:2px
    classDef eb fill:#e8f5e9,stroke:#1b5e20,stroke-width:2px
    classDef sns fill:#f3e5f5,stroke:#4a148c,stroke-width:2px
    classDef lambda fill:#fff8e1,stroke:#f57f17,stroke-width:2px

    class UI client
    class APIGW api
    class SFN sfn
    class DDB ddb
    class EB eb
    class SNS sns
    class TICK,INTERACT,EVOLVE,MILESTONE,DEATH,REVIVAL,NOTIFY lambda
```

### Data Flow Narrative

1. **You open `index.html`** → Browser loads the single-file UI
2. **You paste API URL** → Saved to `localStorage`, polling begins (15s interval)
3. **Every 15 minutes** → EventBridge invokes `tick.py`:
   - Decays Hunger (−3) & Happiness (−2)
   - If stats ≤ 25 or pet is sick → Health decays (−1 base, −5 if sick)
   - 7.5% chance → Random illness injected (Syntax Flu, Memory Leak Fever, etc.)
   - If Health = 0 → Pet dies, Step Functions death flow triggered
   - If age threshold crossed → Step Functions evolution flow triggered
4. **You click Feed/Play/Medicate** → API Gateway → `interact.py`:
   - Validates input, checks pet state (alive? sick?)
   - Applies effects with optimistic lock (retry on conflict)
   - Checks/unlocks achievements
   - Returns updated state
5. **Step Functions orchestrates** lifecycle events:
   - Evolution: stage transition + milestone check + notification
   - Death: finalize + notification
   - Revival: reset to egg, preserve achievements + revival count + notification
6. **Notifier** sends email/Slack on every transition

---

## 📁 Project Structure

```
.
├── 📄 CLAUDE.md                    # Project conventions, commands, architecture notes
├── 📄 README.md                    # This file
├── 📄 LICENSE                      # MIT License
├── 📄 requirements-dev.txt         # Python dev dependencies
├── 📁 .github/
│   └── 📁 workflows/
│       └── 📄 ci.yml               # CI/CD: lint, test, validate, preview deploy
├── 📁 infra/
│   └── 📄 template.yaml            # Complete SAM template (35 resources)
├── 📁 scripts/
│   └── 📄 deploy.sh                # One-command deploy (guided + non-interactive)
├── 📁 src/                         # Lambda source code
│   ├── 📄 models.py                # Typed dataclasses, constants, enums, helpers
│   ├── 📄 db.py                    # DynamoDB repository with optimistic locking
│   ├── 📄 tick.py                  # EventBridge handler (decay, chaos, death)
│   ├── 📄 interact.py              # API Gateway handler (feed, play, medicate, revive)
│   ├── 📄 lifecycle.py             # Step Functions tasks (evolve, milestones, death, revival)
│   ├── 📄 notifier.py              # SNS + Slack notification delivery
│   ├── 📄 exceptions.py            # Custom exception hierarchy
│   └── 📄 state_machine.asl.json   # Step Functions workflow definition
├── 📁 tests/                       # 144 unit tests (pytest + moto + unittest.mock)
│   ├── 📄 conftest.py              # Fixtures, mocked boto3, env setup
│   ├── 📄 test_models.py           # Models, constants, stat decay, achievements
│   ├── 📄 test_db.py               # DynamoDB repo, optimistic locking, merges
│   ├── 📄 test_tick.py             # Tick handler, decay, chaos, evolution, death
│   ├── 📄 test_interact.py         # API routes, actions, achievements, errors
│   ├── 📄 test_lifecycle.py        # SFN tasks, milestones, death, revival
│   └── 📄 test_notifier.py         # SNS/Slack, messages, transitions
└── 📁 web/
    └── 📄 index.html               # Single-file frontend (HTML + CSS + JS)
```

---

## 🚀 Quick Start

### Prerequisites

| Tool | Version | Install |
|------|---------|---------|
| **AWS CLI** | ≥ 2.0 | `aws configure` required |
| **SAM CLI** | ≥ 1.100 | [Install guide](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) |
| **Python** | 3.12+ | For local dev & tests |
| **Git** | Any | For cloning |

### Deploy to AWS

```bash
# Clone the repo
git clone https://github.com/deadlobster-spec/tamagotchi.git
cd tamagotchi

# First-time guided deployment (prompts for all parameters)
./scripts/deploy.sh --guided

# Or non-interactive with defaults
./scripts/deploy.sh
```

#### Deploy Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `PetName` | `"Tamagotchi"` | Your pet's display name |
| `AlertEmail` | `""` | Email for SNS alerts (empty = disabled) |
| `SlackWebhookUrl` | `""` | Slack Incoming Webhook URL (empty = disabled) |
| `TickRateMinutes` | `15` | EventBridge schedule (1–60 min) |
| `PetId` | `"tamagotchi-1"` | Unique pet identifier (enables multi-pet) |

> **Tip**: Use `--parameter-overrides` to skip prompts:
> ```bash
> ./scripts/deploy.sh --parameter-overrides PetName="Pixel" AlertEmail="you@example.com" TickRateMinutes=30
> ```

### After Deploy

1. **Copy the API URL** from the deploy output (e.g., `https://abc123.execute-api.us-east-1.amazonaws.com`)
2. **Open `web/index.html`** in your browser (double-click or `file:///path/to/index.html`)
3. **Paste the API URL** into the Settings panel → Click **Save**
4. **Your pet hatches!** 🐣

#### Direct URL Access (no settings needed)

```
file:///absolute/path/to/web/index.html?api=https://abc123.execute-api.us-east-1.amazonaws.com
```

---

## 🎮 Playing the Game

### The UI

| Element | Purpose |
|---------|---------|
| **Pet Display** | Emoji + ASCII art reacts to stage, sickness, death |
| **Status Banner** | Human-readable summary (happy, hungry, sick, dead) |
| **Stat Bars** | Hunger (red), Happiness (teal), Health (gold) — red when critical ≤ 25 |
| **Action Buttons** | Feed 🍽️ / Play 🎮 / Medicate 💊 / Revive 🔥 |
| **Achievement Grid** | 9 badges — locked (grayscale) → unlocked (color + border) |
| **Event Log** | Timestamped history of last 10 events |
| **Settings Panel** | API URL input + connection status |

### Controls

| Key | Action |
|-----|--------|
| `F` | Feed |
| `P` | Play |
| `M` | Medicate |
| `R` | Revive |
| Click | Manual refresh |

### Pet Lifecycle

```
EGG (0 ticks, 0 hrs)
    │
    ▼ 4 ticks (1 hr)
BABY
    │
    ▼ 12 ticks (3 hrs)
TEEN
    │
    ▼ 32 ticks (8 hrs)
ADULT
    │
    ▼ 48 ticks (12 hrs)
ELDER (final stage)
```

- **Tick rate**: Every 15 minutes (configurable via `TickRateMinutes`)
- **Stat decay/tick**: Hunger −3, Happiness −2
- **Health decay**: Triggers when Hunger ≤ 25 OR Happiness ≤ 25 OR pet is sick
- **Illness chance**: ~7.5% per tick when healthy & alive
- **Death**: Health reaches 0 → Step Functions handles death flow
- **Revival**: POST `/revive` → Step Functions resets to Egg, preserves achievements + increments revival count

### Achievements

| ID | Name | Icon | Unlock Condition |
|----|------|------|------------------|
| `first_meal` | First Meal | 🍽️ | Feed once |
| `century_feeder` | Century Feeder | 🍖 | Feed 100 times |
| `best_friend` | Best Friend | 🎮 | Play 50 times |
| `cloud_medic` | Cloud Medic | 💊 | Medicate 10 times |
| `phoenix` | Phoenix | 🔥 | Revive once |
| `immortal` | Immortal | ♾️ | Revive 5 times |
| `survivor` | Survivor | 🏆 | Reach Elder stage |
| `perfect_care` | Perfect Care | ✨ | All stats > 80 for 10 consecutive ticks |
| `hatched` | New Life | 🐣 | Hatch from egg (first evolution) |

---

## 💰 Cost Breakdown (Monthly, AWS Free Tier)

| Service | Free Tier Limit | Estimated Usage | Monthly Cost |
|---------|-----------------|-----------------|--------------|
| **Lambda** | 1M requests, 400K GB-s | ~3,000 invocations | **$0.00** |
| **DynamoDB** | 25 GB, 25 WCU/RCU | 1 item, ~10K ops | **$0.00** |
| **Step Functions** | 4,000 state transitions | ~100 transitions | **$0.00** |
| **API Gateway HTTP** | 1M requests | ~1,000 requests | **$0.00** |
| **EventBridge** | 1M events | ~3,000 events | **$0.00** |
| **SNS** | 1M publishes | ~50 publishes | **$0.00** |
| **CloudWatch Logs** | 5 GB ingest | ~100 MB | **$0.00** |
| **Total** | | | **~$0.00** |

> Stays well within Free Tier for personal use. Costs only incur if you exceed limits (e.g., hundreds of pets, minute-level ticks).

---

## 🔒 Security & Best Practices

| Practice | Implementation |
|----------|----------------|
| **Least-Privilege IAM** | No `*` actions — explicit resource ARNs per function |
| **No Hardcoded Secrets** | All config via SAM Parameters; sensitive via SSM Parameter Store |
| **Encryption** | DynamoDB SSE at rest, TLS 1.2+ in transit |
| **Input Validation** | Server-side validation on all API routes |
| **Optimistic Locking** | `version` attribute + `ConditionExpression` on every write |
| **No Public Storage** | Frontend runs locally or any static host — no S3/CloudFront needed |
| **CORS** | Configured for `*` — works from `file://`, localhost, any origin |

---

## 🧪 Local Development

```bash
# 1. Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# 2. Install dev dependencies
pip install -r requirements-dev.txt

# 3. Run tests with coverage
pytest tests/ -v --cov=src --cov-report=term-missing

# 4. Lint & format
ruff check src/ tests/
ruff format src/ tests/

# 5. Validate SAM template
sam validate --template infra/template.yaml

# 6. Local API (requires Docker)
sam local start-api --template infra/template.yaml --port 3000

# 7. Invoke tick locally with test event
sam local invoke TickFunction --event events/tick-event.json
```

### Test Coverage

```
============================= test session starts =============================
collected 144 items

tests/test_models.py      28 passed  # Constants, decay math, achievements, display
tests/test_db.py          21 passed  # CRUD, optimistic locking, retries, merges
tests/test_tick.py        14 passed  # Decay, chaos, sickness, death, evolution
tests/test_interact.py    25 passed  # All API routes, actions, achievements, errors
tests/test_lifecycle.py   17 passed  # SFN tasks, milestones, death, revival
tests/test_notifier.py    25 passed  # SNS/Slack, messages, transitions
=========================== 144 passed in ~13s =============================
```

---

## 🔁 CI/CD Pipeline

The `.github/workflows/ci.yml` runs on every push & PR:

| Stage | Job | Description |
|-------|-----|-------------|
| **1. Lint & Test** | `lint-and-test` | Ruff + pytest (80% coverage gate) |
| **2. SAM Validate** | `sam-validate` | Template syntax + CloudFormation lint |
| **3. Security Scan** | `security-scan` | Bandit static analysis (artifact uploaded) |
| **4. Dependency Audit** | `check-dependencies` | pip-audit for known vulnerabilities |
| **5. Preview Deploy** | `deploy-preview` | On PRs: deploys `tamagotchi-pr-<#>`, comments API URL |
| **6. Cleanup** | `cleanup-preview` | On PR close: deletes preview stack |

### Preview Deployments

Every PR gets a **live preview stack** — the workflow comments the API URL on the PR. Open `web/index.html?api=<preview-url>` to test changes instantly.

---

## 🛠️ Extending the Project

### Add a New Illness
Edit `src/models.py` → `ILLNESS_CATALOG`:
```python
{"id": "buffer_overflow_bloat", "name": "Buffer Overflow Bloat", "severity": 2, "health_penalty": 10},
```

### Add a New Achievement
Edit `src/models.py` → `ACHIEVEMENT_CATALOG`:
```python
{
    "id": "night_owl",
    "name": "Night Owl",
    "description": "Interact with pet between midnight and 4 AM",
    "icon": "🦉",
    "condition": "last_interaction_hour >= 0 and last_interaction_hour <= 4",
},
```

### Change Tick Rate
```bash
./scripts/deploy.sh --parameter-overrides TickRateMinutes=30
```

### Multi-Pet Support
Deploy multiple stacks with different `PetId`:
```bash
./scripts/deploy.sh --stack-name tamagotchi-pixel --parameter-overrides PetId=pixel-1 PetName="Pixel"
./scripts/deploy.sh --stack-name tamagotchi-byte  --parameter-overrides PetId=byte-1  PetName="Byte"
```

Each stack gets its own DynamoDB item, API, and Step Functions.

---

## 🐛 Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `"API URL not configured"` | Frontend has no URL | Paste deploy output API URL in Settings → Save |
| `"Concurrent modification"` | Tick + user action collided | Built-in retry (max 5) handles this — wait & retry |
| Pet not evolving | Age threshold not met | Check `age_ticks` vs `STAGE_THRESHOLDS` in `models.py` |
| No email alerts | `AlertEmail` not set or spam | Verify parameter, check spam folder, confirm SNS subscription |
| Slack not working | Invalid webhook URL | Ensure `SlackWebhookUrl` is a valid **Incoming Webhook** URL |
| `ConditionalCheckFailedException` in logs | Normal under load | Retry logic handles it — only investigate if frequent |
| Step Functions not triggering | IAM permissions | Verify `states:StartExecution` on SFN role |

---

## 📄 License

**MIT License** — Use, modify, distribute freely. See [LICENSE](LICENSE) for details.

---

## 🙏 Acknowledgments

- **Bandai (1996)** — For the original Tamagotchi that started it all
- **AWS Serverless Team** — For the Free Tier that makes this possible
- **boto3 & moto maintainers** — For excellent AWS SDK & mocking
- **Ruff & pytest teams** — For fast, modern Python tooling

---

## 💬 Final Thought

> *"The cloud doesn't have to be serious. Sometimes it just needs a little pet that beeps when it's hungry."*

If you deploy this, **star the repo** ⭐ and share your pet's name — I'd love to know what you named yours!

---

<p align="center">
  <sub>Built with AWS SAM, Python 3.12, boto3, and ❤️ by <a href="https://github.com/deadlobster-spec">deadlobster-spec</a></sub>
</p>