#!/usr/bin/env bash
# Sync frontend/ to the private S3 bucket and invalidate CloudFront cache.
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
DIST_ID="$(get_output CloudFrontDistributionId)"
APP_URL="$(get_output PublicAppUrl)"

if [[ -z "$BUCKET" || "$BUCKET" == "None" ]]; then
  echo "Error: FrontendBucketName output not found on stack '$STACK_NAME'." >&2
  exit 1
fi

echo "Uploading frontend/ to s3://$BUCKET ..."
aws s3 sync frontend/ "s3://$BUCKET/" \
  --delete \
  --cache-control "no-cache" \
  --region "$REGION" \
  --profile "$PROFILE"

if [[ -n "$DIST_ID" && "$DIST_ID" != "None" ]]; then
  echo "Invalidating CloudFront distribution $DIST_ID ..."
  aws cloudfront create-invalidation \
    --distribution-id "$DIST_ID" \
    --paths "/*" \
    --profile "$PROFILE" >/dev/null
fi

echo "Done! Public app URL: $APP_URL"
