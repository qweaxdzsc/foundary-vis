#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
: "${VIS_IMAGE:?Set the output image tag}"
if [[ -n ${EXPECTED_DOCKER_ROOT:-} ]]; then
  [[ $(docker info --format '{{.DockerRootDir}}') == "$EXPECTED_DOCKER_ROOT" ]] || exit 3
fi
# A fixed build context prevents private site configuration from entering the build.
context=$(mktemp -d)
trap 'rm -rf -- "$context"' EXIT
install -m 644 Dockerfile.combined launch.py admin_config.py combined.py nginx.conf "$context/"
docker build --network none -t "$VIS_IMAGE" -f "$context/Dockerfile.combined" "$@" "$context"
docker image inspect --format '{{.Id}}' "$VIS_IMAGE"
