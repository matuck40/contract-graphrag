#!/usr/bin/env bash
# Bring up (or update) the local kind cluster with one command.
#   scripts/kind-up.sh            # cluster, image, Secret, manifests, API
#   scripts/kind-up.sh --reload   # the same, and run the ingestion Job again
# Safe to rerun: after changing .env or the code, run it again and the
# cluster gets the new Secret and the new image. A finished Job does not run
# again on its own; --reload is for a change in the ingestion or load code.
set -euo pipefail

RELOAD=false
case "${1:-}" in
  "") ;;
  --reload) RELOAD=true ;;
  *) echo "usage: scripts/kind-up.sh [--reload]" >&2; exit 2 ;;
esac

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

# 4. Every service and the ingestion Job. With --reload, the old Job is
#    deleted first, and its pod with it (foreground), so that two ingestion
#    pods never write to OpenArch at the same time.
if $RELOAD; then
  "${KUBECTL[@]}" delete job ingest --ignore-not-found --cascade=foreground
fi
"${KUBECTL[@]}" apply -f k8s/

# 5. Restart the API so it reads the current Secret and image, then wait.
"${KUBECTL[@]}" rollout restart deployment/api
"${KUBECTL[@]}" rollout status deployment/api --timeout=10m
"${KUBECTL[@]}" wait --for=condition=complete job/ingest --timeout=15m

echo
echo "Ready. To call the API:"
echo "  kubectl --context kind-$CLUSTER port-forward svc/api 8000:8000"
