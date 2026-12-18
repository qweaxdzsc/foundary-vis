#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
dc=(docker compose --env-file .env -f compose.yaml)
if [[ -n ${EXPECTED_DOCKER_ROOT:-} ]]; then
  [[ $(docker info --format '{{.DockerRootDir}}') = "$EXPECTED_DOCKER_ROOT" ]] || exit 3
fi
"${dc[@]}" config --quiet
"${dc[@]}" up -d --wait --wait-timeout "${START_TIMEOUT:-300}"
"${dc[@]}" ps
