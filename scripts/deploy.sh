#!/usr/bin/env bash
# Serverless Tamagotchi - One-command deploy script
# Usage: ./scripts/deploy.sh [--guided] [--stack-name NAME] [--region REGION]

set -euo pipefail

# Default values
STACK_NAME="tamagotchi"
REGION="us-east-1"
GUIDED=false
TEMPLATE="infra/template.yaml"
BUILD_DIR=".aws-sam/build"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

log_info() { echo -e "${BLUE}[INFO]${NC} $*"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $*"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }

usage() {
  cat <<EOF
Usage: $0 [OPTIONS]

Deploy Serverless Tamagotchi to AWS.

OPTIONS:
  --guided              Run guided deployment (prompts for parameters)
  --stack-name NAME     CloudFormation stack name (default: tamagotchi)
  --region REGION       AWS region (default: us-east-1)
  --template PATH       SAM template path (default: infra/template.yaml)
  -h, --help            Show this help

EXAMPLES:
  $0                           # Non-interactive deploy with defaults
  $0 --guided                  # First-time guided deploy
  $0 --stack-name my-pet       # Custom stack name
  $0 --region eu-west-1        # Deploy to EU

PREREQUISITES:
  - AWS CLI configured with credentials
  - SAM CLI installed (sam --version)
  - AWS account with Free Tier eligibility

EOF
}

# Parse arguments
while [[ $# -gt 0 ]]; do
  case $1 in
    --guided) GUIDED=true; shift ;;
    --stack-name) STACK_NAME="$2"; shift 2 ;;
    --region) REGION="$2"; shift 2 ;;
    --template) TEMPLATE="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) log_error "Unknown option: $1"; usage; exit 1 ;;
  esac
done

# Check prerequisites
check_prereqs() {
  log_info "Checking prerequisites..."

  if ! command -v aws &> /dev/null; then
    log_error "AWS CLI not found. Install from https://aws.amazon.com/cli/"
    exit 1
  fi

  if ! command -v sam &> /dev/null; then
    log_error "SAM CLI not found. Install from https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html"
    exit 1
  fi

  if ! aws sts get-caller-identity &> /dev/null; then
    log_error "AWS credentials not configured. Run 'aws configure'"
    exit 1
  fi

  log_success "Prerequisites OK"
}

# Validate SAM template
validate_template() {
  log_info "Validating SAM template..."
  if sam validate --template "$TEMPLATE" --region "$REGION" > /dev/null; then
    log_success "Template valid"
  else
    log_error "Template validation failed"
    exit 1
  fi
}

# Build SAM application
build_app() {
  log_info "Building SAM application..."
  if sam build --template "$TEMPLATE" --build-dir "$BUILD_DIR" --region "$REGION"; then
    log_success "Build complete"
  else
    log_error "Build failed"
    exit 1
  fi
}

# Deploy
deploy_stack() {
  local deploy_args=(
    --template "$TEMPLATE"
    --stack-name "$STACK_NAME"
    --region "$REGION"
    --capabilities CAPABILITY_IAM
    --resolve-s3
  )

  if [[ "$GUIDED" == "true" ]]; then
    log_info "Starting guided deployment..."
    deploy_args+=(--guided)
  else
    log_info "Deploying stack: $STACK_NAME (region: $REGION)..."
    deploy_args+=(--no-confirm-changeset --no-fail-on-empty-changeset)
  fi

  if sam deploy "${deploy_args[@]}"; then
    log_success "Deployment complete!"
  else
    log_error "Deployment failed"
    exit 1
  fi
}

# Get outputs
show_outputs() {
  log_info "Fetching stack outputs..."
  local outputs
  outputs=$(aws cloudformation describe-stacks \
    --stack-name "$STACK_NAME" \
    --region "$REGION" \
    --query 'Stacks[0].Outputs' \
    --output json 2>/dev/null) || return 1

  echo "$outputs" | jq -r '.[] | "\(.OutputKey)=\(.OutputValue)"' | while IFS='=' read -r key value; do
    case "$key" in
      ApiUrl) API_URL="$value" ;;
      PetTableName) TABLE_NAME="$value" ;;
      StateMachineArn) STATE_MACHINE="$value" ;;
      AlertTopicArn) TOPIC_ARN="$value" ;;
    esac
  done

  if [[ -n "${API_URL:-}" ]]; then
    echo
    log_success "=========================================="
    log_success "  Deployment Successful! 🎉"
    log_success "=========================================="
    echo
    echo -e "  ${GREEN}API URL:${NC}      $API_URL"
    echo -e "  ${GREEN}DynamoDB Table:${NC} $TABLE_NAME"
    echo -e "  ${GREEN}State Machine:${NC}  $STATE_MACHINE"
    echo -e "  ${GREEN}SNS Topic:${NC}      $TOPIC_ARN"
    echo
    echo -e "  ${BLUE}Frontend:${NC} Open web/index.html in browser"
    echo -e "  ${BLUE}Or use:${NC} file://$(pwd)/web/index.html?api=$API_URL"
    echo
    echo -e "  ${YELLOW}Next steps:${NC}"
    echo "  1. Open web/index.html in your browser"
    echo "  2. Paste the API URL above into the settings panel"
    echo "  3. Start caring for your Tamagotchi!"
    echo
  fi
}

# Main
main() {
  echo -e "${BLUE}"
  cat <<'EOF'
   _____ _                 _       _____            _     _
  / ____| |               | |     |  __ \          | |   | |
 | (___ | |_ ___  ___ __ _| |___  | |  | | ___  ___| |__ | | ___
  \___ \| __/ _ \/ __/ _` | / __| | |  | |/ _ \/ __| '_ \| |/ _ \
  ____) | ||  __/ (_| (_| | \__ \ | |__| |  __/ (__| | | | |  __/
 |_____/ \__\___|\___\__,_|_|___/ |_____/ \___|\___|_| |_|_|\___|
EOF
  echo -e "${NC}"
  echo "Serverless Tamagotchi Deploy Script"
  echo "===================================="
  echo

  check_prereqs
  validate_template
  build_app
  deploy_stack
  show_outputs
}

main "$@"