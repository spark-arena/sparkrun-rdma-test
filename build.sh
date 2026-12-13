#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Migrated from Sparkrun; matching-source builds and publication audits added.
# Build on each architecture natively; no emulated CUDA compilation.
# Usage: ./build.sh [--push | --merge]
# Default builds and audits both local artifacts. --push publishes architecture
# tags after building the paired sources. Run --push on ARM64 and AMD64, then
# --merge to publish the runtime and source multi-architecture manifests.
set -euo pipefail
self=$(readlink -f "$0")
cd "$(dirname "$self")"
set -a
# shellcheck source=image.env
source ./image.env
set +a
mode=local
case "${1:-}" in
    '') ;;
    --push) mode=push ;;
    --merge) mode=merge ;;
    -h|--help) sed -n '4,8s/^# //p' "$self"; exit 0 ;;
    *) echo "Usage: $0 [--push | --merge]" >&2; exit 2 ;;
esac
test "$#" -le 1 || { echo "Too many arguments" >&2; exit 2; }
case "$(uname -m)" in
    aarch64|arm64) arch=arm64 ;;
    x86_64|amd64) arch=amd64 ;;
    *) echo "Unsupported native architecture" >&2; exit 1 ;;
esac
if [ "$mode" = merge ]; then
    if docker buildx imagetools inspect "${IMAGE_REPO}:${IMAGE_TAG}" >/dev/null 2>&1; then
        echo "Release tag exists; bump the packaging revision before publishing" >&2
        exit 1
    fi
    for kind in sources runtime; do
        suffix=''
        if [ "$kind" = sources ]; then suffix=-sources; fi
        for other_arch in arm64 amd64; do
            docker buildx imagetools inspect "${IMAGE_REPO}:${IMAGE_TAG}${suffix}-${other_arch}" >/dev/null
        done
        docker buildx imagetools create -t "${IMAGE_REPO}:${IMAGE_TAG}${suffix}" \
            "${IMAGE_REPO}:${IMAGE_TAG}${suffix}-arm64" "${IMAGE_REPO}:${IMAGE_TAG}${suffix}-amd64"
        if [ "$kind" = runtime ]; then
            docker buildx imagetools create --prefer-index=false -t "${IMAGE_REPO}:latest" "${IMAGE_REPO}:${IMAGE_TAG}"
        fi
    done
    exit 0
fi
if [ "$mode" = push ]; then
    git rev-parse --verify HEAD >/dev/null
    test -z "$(git status --porcelain)" || { echo "Commit changes before publishing" >&2; exit 1; }
fi
revision=$(git rev-parse HEAD 2>/dev/null || echo uncommitted)
mkdir -p build
args=(--platform "linux/$arch"
    --build-arg "CUDA_BUILD_IMAGE=$CUDA_BUILD_IMAGE" --build-arg "RUNTIME_BASE_IMAGE=$RUNTIME_BASE_IMAGE"
    --build-arg "NCCL_GIT_REF=$NCCL_VERSION" --build-arg "NCCL_GIT_SHA=$NCCL_COMMIT"
    --build-arg "NCCL_TESTS_GIT_REF=$NCCL_TESTS_VERSION" --build-arg "NCCL_TESTS_GIT_SHA=$NCCL_TESTS_COMMIT"
    --build-arg "NVCC_GENCODE=$NVCC_GENCODE" --build-arg "BUILD_JOBS=${BUILD_JOBS:-4}"
    --build-arg "VCS_REF=$revision")
source_tag="${IMAGE_REPO}:${IMAGE_TAG}-sources-${arch}"
image="${IMAGE_REPO}:${IMAGE_TAG}-${arch}"
if [ "$mode" = push ]; then
    docker buildx build "${args[@]}" --target sources --provenance=mode=max --sbom=true \
        --push -t "$source_tag" --metadata-file "build/sources-${arch}.json" .
    digest=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["containerimage.digest"])' "build/sources-${arch}.json")
    source_ref="${IMAGE_REPO}@${digest}"
    docker buildx imagetools create --prefer-index=false -t "${IMAGE_REPO}:sources-${digest#sha256:}" "$source_ref"
    docker buildx build "${args[@]}" --target runtime --provenance=mode=max --sbom=true \
        --build-arg "SOURCE_IMAGE_REF=$source_ref" --push -t "$image" --metadata-file "build/runtime-${arch}.json" .
    digest=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["containerimage.digest"])' "build/runtime-${arch}.json")
    runtime_ref="${IMAGE_REPO}@${digest}"
    docker pull "$source_ref"
    docker pull "$runtime_ref"
    python3 scripts/audit-image.py "$runtime_ref"
else
    docker buildx build "${args[@]}" --target sources --load -t "$source_tag" .
    docker buildx build "${args[@]}" --target runtime --build-arg "SOURCE_IMAGE_REF=$source_tag" --load -t "$image" .
    python3 scripts/audit-image.py "$image" --local
fi
