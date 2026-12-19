#!/usr/bin/env bash
# Sync frontend/ to the private S3 bucket (served over HTTPS via API Gateway + Lambda).
set -euo pipefail

STACK_NAME="${1:-aasra}"
REGION="${2:-ap-southeast-2}"
PROFILE="${3:-aasra}"

get_output() {
  aws cloudformation describe-stacks \
    --stack-name "$STACK_NAME" \
    --region "$REGION" \
    --profile "$PROFILE" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" \
    --output text
}

BUCKET="$(get_output FrontendBucketName)"
APP_URL="$(get_output PublicAppUrl)"

if [[ -z "$BUCKET" || "$BUCKET" == "None" ]]; then
  echo "Error: FrontendBucketName output not found on stack '$STACK_NAME'." >&2
  exit 1
fi

echo "Uploading frontend/ to private bucket s3://$BUCKET ..."
aws s3 sync frontend/ "s3://$BUCKET/" \
  --delete \
  --region "$REGION" \
  --profile "$PROFILE"

echo "Done! Public app URL: $APP_URL"
