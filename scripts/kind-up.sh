#!/usr/bin/env bash
# Bring up (or update) the local kind cluster with one command.
#   scripts/kind-up.sh
# Safe to rerun: after changing .env or the code, run it again and the
# cluster gets the new Secret and the new image.
set -euo pipefail

CLUSTER=contract-graphrag
IMAGE=contract-graphrag:latest
# Always talk to the kind cluster, never to another one kubectl may point at.
KUBECTL=(kubectl --context "kind-$CLUSTER")

# Run from the repository root: kind-config.yaml mounts ./data from here.
cd "$(dirname "$0")/.."
[ -f .env ] || { echo ".env not found: copy .env.example and fill it in" >&2; exit 1; }

# 1. The cluster, only if it does not exist yet.
if ! kind get clusters | grep -qx "$CLUSTER"; then
  kind create cluster --name "$CLUSTER" --config infra/kind-config.yaml
fi

# 2. Our image: built here (cached layers make a rebuild fast) and copied
#    into the node, because it is not in any registry.
docker build -t "$IMAGE" .
kind load docker-image "$IMAGE" --name "$CLUSTER"

# 3. The Secret, from .env. "create --dry-run | apply" writes it whether it
#    exists or not, so a changed key replaces the old one.
"${KUBECTL[@]}" create secret generic contract-graphrag-secrets \
  --from-env-file=.env --dry-run=client -o yaml | "${KUBECTL[@]}" apply -f -

# 4. Every service and the ingestion Job.
"${KUBECTL[@]}" apply -f k8s/

# 5. Restart the API so it reads the current Secret and image, then wait.
"${KUBECTL[@]}" rollout restart deployment/api
"${KUBECTL[@]}" rollout status deployment/api --timeout=10m
"${KUBECTL[@]}" wait --for=condition=complete job/ingest --timeout=15m

echo
echo "Ready. To call the API:"
echo "  kubectl --context kind-$CLUSTER port-forward svc/api 8000:8000"
