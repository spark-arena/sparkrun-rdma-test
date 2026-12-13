# Sparkrun RDMA test image

Standalone build and release repository for
`ghcr.io/spark-arena/sparkrun-rdma-test`, used by `sparkrun setup rdma-test`.
It provides perftest (`ib_write_bw`, `ib_write_lat`), MPI-enabled nccl-tests,
NCCL, the CUDA runtime, and the userspace RDMA providers. The host supplies the
NVIDIA driver, GPU devices, and RDMA devices; this repository does not configure
or run tests against a cluster during an image build.

ARM64 and AMD64 images are compiled on native machines. GPU code covers sm_90,
sm_100, sm_120, and sm_121 (DGX Spark/GB10). CUDA compiler images are build-only;
the runtime remains Ubuntu with the required shared libraries, binaries, and
notices. Large source archives are published separately, not sent to each node
when Sparkrun pulls the diagnostic image.

## Build locally

Linux, Docker with Buildx, Python 3, and Git are required. No Python packages
or emulation layer are required for the build helpers.

```sh
python3 scripts/verify-notices.py
python3 -m unittest discover -s tests -v
./build.sh
```

The helper builds the exact Ubuntu/upstream sources first, then builds the
runtime, and audits the pair. Compilation does not require an accessible GPU.
`BUILD_JOBS=4` is the default; adjust it for the build machine. Docker's normal
build network is used; pass network options directly to Buildx if your local
Docker bridge cannot reach package repositories. Builds stop if an exact source
package or a required license/copyright file is unavailable. Do not bypass those
failures to publish an image: update or snapshot the package inputs instead.

`image.env` owns all inputs. Base images use immutable multi-architecture index
digests. NCCL and nccl-tests tags are checked against full Git commits. The tag
tracks the NCCL release with a packaging revision for standalone releases;
`nccl-2.31.2-1-r1` is the first compliance-complete standalone build.

## Publish a release

The `RDMA Test Image` workflow builds on `ubuntu-24.04-arm` and `ubuntu-24.04`.
Pull requests build and audit without publishing. Pushes run lightweight tests.
Publishing requires a manual workflow dispatch with `push=true`; source and
runtime manifests are tagged only after both architecture audits succeed.
SBOM and maximum-mode build-provenance attestations are enabled for published
artifacts. Existing version tags are not silently overwritten by the workflow.

Before the first release, allow this repository's Actions workflows to write
the existing GHCR package (`spark-arena/sparkrun-rdma-test`, Package settings →
Manage Actions access), and keep that package public for anonymous pulls.
A new repository does not automatically inherit the old publisher's package
access. `GITHUB_TOKEN` is sufficient after that grant; no separate token is
stored in this repository.

Manual publishing is also supported. Commit the checkout first, authenticate
Docker to GHCR, run the following once on each native architecture, then merge:

```sh
./build.sh --push        # once on ARM64, once on AMD64
./build.sh --merge       # after both architecture builds/audits succeed
```

Each runtime's `dev.sparkrun.sources.image` label identifies its exact source
image by digest in the same GHCR package. The `${IMAGE_TAG}-sources` manifest
is a convenient multi-architecture discovery tag. Permanent `sources-<sha256>`
tags protect the exact source indexes referenced by runtimes, including failed
or retried releases. Preserve these tags and all published source blobs while
any paired runtime is distributed. Publishing a new runtime does not retire
older source-delivery obligations.

## Retrieve licenses and corresponding source

```sh
image=ghcr.io/spark-arena/sparkrun-rdma-test:nccl-2.31.2-1-r1
docker pull "$image"
source_image=$(docker image inspect --format '{{ index .Config.Labels "dev.sparkrun.sources.image" }}' "$image")
docker pull "$source_image"
container=$(docker create "$source_image" /source-artifact-inspection)
docker cp "$container:/sources" ./rdma-corresponding-sources
docker rm "$container"
(cd rdma-corresponding-sources && sha256sum --check SHA256SUMS)
```

License and notice paths, the exact component versions, and source-delivery
requirements are described in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
This repository's own files are Apache-2.0; the image is an aggregate, including
proprietary CUDA runtime components, and is not uniformly Apache-2.0 licensed.

## Cutover from the main Sparkrun repository

The original image name remains the same; this repository takes over its build
and publication. The new packaging revision will replace Sparkrun's current
default after the native builds, source audits, and first GHCR release succeed.
Then update `DEFAULT_RDMA_TEST_IMAGE` in Sparkrun to that published tag and remove
its `docker/rdma-test/` directory and `.github/workflows/rdma-test-image.yml`.
Move Dockerfile/build-only tests here; retain Sparkrun's consumer/runtime tests
there. Keep the old published version available for existing installations.
Do not run two publishing workflows for this image after the cutover.

Original source and modification attribution are retained in [NOTICE](NOTICE).
