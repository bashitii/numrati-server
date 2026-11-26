#!/bin/bash
# Turns OFF public access to the live Numrati API on Cloud Run (nothing is deleted).
# To turn it back on, double-click "Deploy to Cloud Run.command".
PROJECT=midyear-diorama-514913-a7
REGION=europe-west1
SERVICE=numrati-api
G="$HOME/google-cloud-sdk/bin/gcloud"
export CLOUDSDK_PYTHON="$("$HOME/.local/bin/uv" python find 3.12)"

echo "Turning off public access to $SERVICE..."
"$G" run services update "$SERVICE" --region "$REGION" --project "$PROJECT" --ingress internal --quiet \
  && echo "" && echo "Done. The live server no longer answers from the internet."
echo ""
read -r -p "Press Enter to close."
