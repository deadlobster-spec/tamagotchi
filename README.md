# Serverless Tamagotchi 🐣

A production-grade virtual pet built entirely on AWS serverless services, designed to run completely within the **AWS Free Tier** (~$0.00/month).

![Architecture](architecture.png)

## Overview

| Aspect | Details |
|--------|---------|
| **Runtime** | Python 3.12 on AWS Lambda |
| **Infrastructure** | AWS SAM (CloudFormation) |
| **Database** | DynamoDB (single item, PAY_PER_REQUEST) |
| **Orchestration** | Step Functions Standard Workflow |
| **Scheduler** | EventBridge Scheduler (15-min ticks) |
| **API** | API Gateway HTTP API with native CORS |
| **Notifications** | SNS (email) + optional Slack webhook |
| **Frontend** | Single vanilla HTML/CSS/JS file (no build) |

## Architecture

```mermaid
flowchart TB
    subgraph Client["🖥️ Client"]
        UI["web/index.html<br/>(file:// or static host)"]
    end

    subgraph AWS["☁️ AWS Cloud"]
        APIGW["API Gateway HTTP API<br/>GET /state, POST /feed,<br/>POST /play, POST /medicate,<br/>POST /revive"]
        SNS["SNS Topic<br/>Email + Slack alerts"]
        SFN["Step Functions<br/>Lifecycle Orchestration"]
        DDB[("DynamoDB<br/>Single pet item<br/>Optimistic locking")]
        EB["EventBridge Scheduler<br/>Rate: 15 minutes"]
    end

    subgraph Lambda["⚡ Lambda Functions"]
        TICK["tick.py<br/>Stat decay, chaos events,<br/>death detection"]
        INTERACT["interact.py<br/>User actions API"]
        EVOLVE["evolve_stage.py<br/>Stage transitions"]
        MILESTONE["check_milestones.py<br/>Achievements"]
        DEATH["handle_death.py<br/>Death handling"]
        REVIVAL["handle_revival.py<br/>Revival handling"]
        NOTIFY["notifier.py<br/>SNS/Slack alerts"]
    end

    UI <-- "HTTPS + CORS" --> APIGW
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

    style UI fill:#e1f5fe,stroke:#01579b
    style APIGW fill:#fff3e0,stroke:#e65100
    style SFN fill:#fce4ec,stroke:#880e4f
    style DDB fill:#e8eaf6,stroke:#1a237e
    style EB fill:#e8f5e9,stroke:#1b5e20
    style SNS fill:#f3e5f5,stroke:#4a148c
    style TICK fill:#fff8e1,stroke:#f57f17
    style INTERACT fill:#fff8e1,stroke:#f57f17
    style EVOLVE fill:#fff8e1,stroke:#f57f17
    style MILESTONE fill:#fff8e1,stroke:#f57f17
    style DEATH fill:#fff8e1,stroke:#f57f17
    style REVIVAL fill:#fff8e1,stroke:#f57f17
    style NOTIFY fill:#fff8e1,stroke:#f57f17
```

## Project Structure

```
.
├── CLAUDE.md                    # Project conventions & commands
├── infra/
│   └── template.yaml            # Complete SAM template
├── src/
│   ├── models.py                # Typed dataclasses, constants, enums
│   ├── db.py                    # DynamoDB repo with optimistic locking
│   ├── tick.py                  # EventBridge tick handler
│   ├── interact.py              # API Gateway handler
│   ├── lifecycle.py             # Step Functions task functions
│   ├── notifier.py              # SNS/Slack notifications
│   ├── exceptions.py            # Custom exceptions
│   └── state_machine.asl.json   # Step Functions definition
├── web/
│   └── index.html               # Single-file frontend
├── tests/
│   ├── conftest.py              # Pytest fixtures & mocks
│   ├── test_models.py
│   ├── test_db.py
│   ├── test_tick.py
│   ├── test_interact.py
│   ├── test_lifecycle.py
│   └── test_notifier.py
├── scripts/
│   └── deploy.sh                # One-command deploy script
├── .github/
│   └── workflows/
│       └── ci.yml               # CI pipeline
├── requirements-dev.txt         # Dev dependencies
└── README.md                    # This file
```

## Quick Start

### Prerequisites
- AWS CLI configured (`aws configure`)
- SAM CLI installed (`sam --version`)
- Python 3.12+ (for local development)

### Deploy

```bash
# First-time guided deployment (prompts for parameters)
./scripts/deploy.sh --guided

# Or non-interactive with defaults
./scripts/deploy.sh
```

**Parameters** (set during guided deploy or via `--parameter-overrides`):
| Parameter | Default | Description |
|-----------|---------|-------------|
| `PetName` | "Tamagotchi" | Your pet's name |
| `AlertEmail` | "" | Email for SNS alerts (empty = disabled) |
| `SlackWebhookUrl` | "" | Slack Incoming Webhook URL (empty = disabled) |
| `TickRateMinutes` | 15 | EventBridge schedule rate (1-60 min) |
| `PetId` | "tamagotchi-1" | Unique pet identifier |

### After Deploy

1. Copy the **API URL** from the deploy output
2. Open `web/index.html` in your browser
3. Paste the API URL into the settings panel and click **Save**
4. Start caring for your Tamagotchi! 🎮

Or open directly with the API URL:
```
file:///path/to/web/index.html?api=https://xxxx.execute-api.us-east-1.amazonaws.com
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/state` | Get full pet state + computed fields |
| POST | `/feed` | Feed pet (hunger +25, happiness +2) |
| POST | `/play` | Play with pet (happiness +20, hunger -5) |
| POST | `/medicate` | Cure illness (health +30, happiness -5) |
| POST | `/revive` | Revive dead pet via Step Functions |

**CORS**: Configured for `*` origin — works from `file://` protocol.

## Pet Lifecycle

```
EGG (0 ticks) → BABY (4 ticks = 1hr) → TEEN (16 ticks = 4hr)
                                                    ↓
                                              ADULT (48 ticks = 12hr)
                                                    ↓
                                              ELDER (96 ticks = 24hr)
```

- **Tick rate**: Every 15 minutes (configurable)
- **Stat decay per tick**: Hunger -3, Happiness -2
- **Health decay**: Triggered when hunger/happiness ≤ 25 OR pet is sick
- **Chaos events**: ~7.5% chance per tick to contract illness
- **Death**: Health reaches 0 → Step Functions handles death flow

## Achievements

| ID | Name | Condition | Icon |
|----|------|-----------|------|
| `first_meal` | First Meal | Feed once | 🍽️ |
| `century_feeder` | Century Feeder | Feed 100 times | 🍖 |
| `best_friend` | Best Friend | Play 50 times | 🎮 |
| `cloud_medic` | Cloud Medic | Medicate 10 times | 💊 |
| `phoenix` | Phoenix | Revive once | 🔥 |
| `immortal` | Immortal | Revive 5 times | ♾️ |
| `survivor` | Survivor | Reach Elder stage | 🏆 |
| `perfect_care` | Perfect Care | All stats >80 for 10 ticks | ✨ |
| `hatched` | New Life | Hatch from egg | 🐣 |

## Concurrency Safety

All DynamoDB writes use **optimistic locking** via `version` attribute:

```python
# Every write includes:
ConditionExpression = "version = :expected_version"
# On ConditionalCheckFailedException: retry with exponential backoff (max 5)
```

This prevents race conditions between:
- EventBridge tick (runs every 15 min)
- User API calls (feed, play, medicate, revive)

## Local Development

```bash
# Create venv & install deps
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

# Run tests
pytest tests/ -v --cov=src

# Lint
ruff check src/ tests/
ruff format src/ tests/

# Validate SAM template
sam validate --template infra/template.yaml

# Local API (requires Docker)
sam local start-api --template infra/template.yaml --port 3000

# Invoke tick locally
sam local invoke TickFunction --event events/tick-event.json
```

## Cost Breakdown (Monthly, Free Tier)

| Service | Free Tier Limit | Estimated Usage | Cost |
|---------|-----------------|-----------------|------|
| Lambda | 1M requests, 400K GB-s | ~3K invocations | $0.00 |
| DynamoDB | 25 GB, 25 WCU/RCU | 1 item, ~10K ops | $0.00 |
| Step Functions | 4K state transitions | ~100 transitions | $0.00 |
| API Gateway HTTP | 1M requests | ~1K requests | $0.00 |
| EventBridge | 1M events | ~3K events | $0.00 |
| SNS | 1M publishes | ~50 publishes | $0.00 |
| CloudWatch Logs | 5 GB ingest | ~100 MB | $0.00 |
| **Total** | | | **~$0.00** |

*Stays well within Free Tier for personal use. Costs only incur if you exceed limits.*

## Security

- **Least-privilege IAM**: No wildcard `*` actions in policies
- **No hardcoded secrets**: All config via SAM Parameters + SSM
- **Encryption**: DynamoDB encryption at rest (SSE), TLS in transit
- **Input validation**: All API inputs validated server-side
- **No public S3/CloudFront**: Frontend runs locally or on any static host

## CI/CD Pipeline

The `.github/workflows/ci.yml` runs on every push/PR:

1. **Lint & Test**: Ruff + pytest with 80% coverage gate
2. **SAM Validate**: Template syntax check
3. **Security Scan**: Bandit static analysis
4. **Dependency Audit**: pip-audit for vulnerabilities
5. **Preview Deploy**: On PRs, deploys a preview stack and comments API URL

## Extending

### Add a New Illness
Edit `src/models.py` → `ILLNESS_CATALOG` list.

### Add a New Achievement
Edit `src/models.py` → `ACHIEVEMENT_CATALOG` list with a `condition` string.

### Change Tick Rate
Deploy with `--parameter-overrides TickRateMinutes=30`.

### Multi-Pet Support
The `PetId` parameter enables multiple pets — deploy multiple stacks with different `PetId` values.

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "API URL not configured" | Paste the deploy output API URL in frontend settings |
| "Concurrent modification" | Built-in retry handles this; wait and retry |
| Pet not evolving | Check `age_ticks` vs `STAGE_THRESHOLDS` in models.py |
| No email alerts | Verify `AlertEmail` parameter and check spam folder |
| Slack not working | Ensure `SlackWebhookUrl` is a valid Incoming Webhook URL |

## License

MIT License — feel free to use, modify, and distribute.

## Acknowledgments

- Inspired by the original Tamagotchi (Bandai, 1996)
- Built with AWS SAM, boto3, and ❤️
- Architecture designed for zero-cost Free Tier operation