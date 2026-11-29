# Serverless Tamagotchi — Project Conventions

## Project Overview
Production-grade serverless Tamagotchi on AWS using AWS SAM, Python 3.12, and vanilla HTML/CSS/JS frontend. Designed to stay within AWS Free Tier (~$0.00/month).

## Architecture Summary
- **DynamoDB**: Single-table design with `pet_id` partition key, optimistic locking via `version` attribute
- **Lambda Functions**: 5 functions (tick, interact, lifecycle, notifier, revive)
- **Step Functions**: Standard Workflow for lifecycle transitions (egg → baby → teen → adult → elder)
- **EventBridge**: 15-minute schedule triggers tick function
- **API Gateway HTTP API**: REST endpoints with native CORS
- **SNS**: Email alerts for state transitions
- **Frontend**: Single `web/index.html` file, no build step

## Development Commands

### Python Environment
```bash
# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Linux/macOS
# .venv\Scripts\activate   # Windows

# Install dev dependencies
pip install -r requirements-dev.txt
```

### Testing
```bash
# Run all tests with coverage
pytest tests/ -v --cov=src --cov-report=term-missing

# Run specific test file
pytest tests/test_db.py -v

# Run with moto mocking
pytest tests/ -v -k "not integration"
```

### Linting & Formatting
```bash
# Ruff linting
ruff check src/ tests/

# Ruff formatting
ruff format src/ tests/
```

### SAM Operations
```bash
# Validate template
sam validate --template infra/template.yaml

# Build
sam build --template infra/template.yaml

# Deploy (guided first time)
sam deploy --guided --template infra/template.yaml --stack-name tamagotchi --capabilities CAPABILITY_IAM

# Deploy non-interactive (after first deploy)
sam deploy --template infra/template.yaml --stack-name tamagotchi --capabilities CAPABILITY_IAM --no-confirm-changeset --no-fail-on-empty-changeset

# Delete stack
sam delete --stack-name tamagotchi
```

### Local Development
```bash
# Start local API
sam local start-api --template infra/template.yaml --port 3000

# Invoke function locally
sam local invoke TickFunction --event events/tick-event.json --template infra/template.yaml
```

## Code Style & Conventions

### Python
- **Type hints**: Required on all public functions and class methods
- **Structured logging**: Use `structlog` or stdlib `logging` with JSON format, include `request_id`/`correlation_id`
- **Error handling**: Custom exceptions in `src/exceptions.py`, never bare `except:`
- **DynamoDB**: Always use `ConditionExpression` for writes, retry on `ConditionalCheckFailedException`
- **Dependencies**: Minimal — only `boto3` (pre-installed), `boto3-stubs` for type hints, `pytest`/`moto` for tests

### SAM Template
- **Parameters**: All configurable values (email, Slack webhook, schedule rate) as Parameters
- **Least-privilege IAM**: No wildcard `*` actions; explicit resource ARNs
- **No hardcoded secrets**: Use Parameters + SSM Parameter Store for sensitive values
- **Outputs**: Export API URL, DynamoDB table name for frontend/scripts

### Frontend
- **Single file**: `web/index.html` — self-contained HTML/CSS/JS
- **No build step**: Vanilla ES6 modules via `<script type="module">`
- **API URL**: Read from `?api=` query param or `localStorage`
- **Polling**: 15-second interval for `GET /state`

## Project Structure
```
.
├── CLAUDE.md                    # This file
├── infra/
│   └── template.yaml            # SAM template
├── src/
│   ├── models.py                # Typed dataclasses, constants
│   ├── db.py                    # DynamoDB repository
│   ├── tick.py                  # EventBridge scheduled handler
│   ├── interact.py              # API Gateway handler
│   ├── lifecycle.py             # Step Functions task functions
│   ├── notifier.py              # SNS/Slack notifications
│   ├── exceptions.py            # Custom exceptions
│   └── state_machine.asl.json   # Step Functions definition
├── web/
│   └── index.html               # Single-file frontend
├── tests/
│   ├── conftest.py              # Pytest fixtures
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
└── README.md                    # Documentation
```

## AWS Free Tier Considerations
- **Lambda**: 1M requests/month free → ~15 min tick = ~2,880 invocations/month
- **DynamoDB**: 25 GB storage, 25 WCU/RCU free → single item well within limits
- **Step Functions**: 4,000 state transitions/month free → only invoked on lifecycle events
- **API Gateway**: 1M requests/month free (HTTP API)
- **EventBridge**: 1M events/month free
- **SNS**: 1M publishes/month free
- **CloudWatch Logs**: 5 GB ingest free

## Deployment Notes
1. First deploy: `sam deploy --guided` to capture parameters
2. Parameters: `PetName`, `AlertEmail`, `SlackWebhookUrl` (optional), `TickRateMinutes` (default 15)
3. After deploy, copy API URL from outputs to frontend or use `scripts/deploy.sh`
4. Frontend works from `file://` protocol thanks to CORS config

## Testing Strategy
- **Unit tests**: Mock AWS with `moto` for DynamoDB, `unittest.mock` for SNS/Step Functions
- **Integration tests**: Optional, run against deployed stack (marked `@pytest.mark.integration`)
- **Key test scenarios**:
  - Optimistic locking retry logic (concurrent writes)
  - Stat decay math and boundaries
  - Chaos event injection probabilities
  - API input validation and idempotency
  - Achievement unlock conditions
  - State machine transitions