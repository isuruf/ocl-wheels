#!/bin/sh
set -eu

DOCKER_IMAGE=${DOCKER_IMAGE:-quay.io/pypa/manylinux2014_x86_64}
echo "$DOCKER_IMAGE"
cd "$(dirname "$0")/.."
docker run --rm -v "$(pwd):/io" \
    -e BUILD_OCLGRIND="${BUILD_OCLGRIND:-1}" \
    -e BUILD_JOBS="${BUILD_JOBS:-16}" \
    "$DOCKER_IMAGE" /io/scripts/build-wheels.sh
