# Third-party components in the RDMA image

The Apache-2.0 license in `LICENSE` covers this repository's own build,
maintenance, and test files. The container is an aggregate of separately
licensed components; it is not entirely Apache-2.0 licensed. No endorsement
by NVIDIA, Ubuntu, Open MPI, or any other upstream project is implied.

| Component | Exact input | Terms and retained notices |
| --- | --- | --- |
| NVIDIA NCCL | v2.31.2-1, 7b83616df3ae082a1f32bb74c27458bfe8153a13 | Apache-2.0, retained BSD terms, and embedded third-party terms; `third_party/nccl/LICENSE.txt` and `ThirdPartyNotices.txt` |
| NVIDIA nccl-tests | v2.19.7, 1a65d7f0514b8da6a61ae235d1c5f38549478e29 | BSD-3-Clause; `third_party/nccl-tests/LICENSE.txt`, Copyright 2016-2017 NVIDIA CORPORATION |
| NVIDIA CUDA Runtime | CUDA 13.3.1 / cudart 13.3.29 | NVIDIA CUDA Toolkit terms; exact runtime archive `third_party/cuda/LICENSE`, SDK `EULA.html`, plus the installed CUDA package's copyright file |
| Ubuntu and installed packages | Exact binary/source versions in `runtime-packages.tsv` | Per-package `/usr/share/doc/<package>/copyright`, shared texts in `/usr/share/common-licenses`; includes GPL, LGPL, BSD, Apache, MIT, and other component terms |

NCCL and nccl-tests source is unmodified. Build configuration selects CUDA
architectures and enables MPI. The build retains upstream license/notice files,
and exact source archives preserve copyright and license notices in source
headers. CUDA runtime shared libraries and the CUDA runtime statically linked into NCCL
are redistributed with the diagnostic application under the CUDA redistribution
terms, not relicensed. The proprietary
CUDA compiler/toolkit builder image and NVIDIA driver are not redistributed in
the runtime. A host NVIDIA driver remains a separate prerequisite.

## Files distributed inside every runtime image

- `/usr/share/licenses/sparkrun-rdma-test/`: project license/NOTICE, this file,
  exact upstream legal snapshots, runtime CUDA package notices, and notices
  collected from the pinned NCCL/nccl-tests trees.
- `/usr/share/doc/*/copyright` and `/usr/share/common-licenses/`: distribution
  package notices and full common license texts; a missing package copyright
  stops the build.
- `/usr/share/sparkrun-rdma-test/runtime-packages.tsv`: exact runtime binary and
  source package versions, recorded before installing source-collection tools.
- `/usr/share/sparkrun-rdma-test/ubuntu-sources.json`: source archive filenames,
  versions, and SHA-256 checksums.
- `/usr/share/sparkrun-rdma-test/source-image.txt` and OCI label
  `dev.sparkrun.sources.image`: the exact corresponding-source image reference.

## Corresponding source delivery

Every architecture's runtime publication is paired with a source-only image
in the **same GHCR package**, published first. Its immutable digest is embedded
in the runtime. It includes complete authenticated Ubuntu source packages
(`.dsc`, upstream archives, distribution patches), exact NCCL/nccl-tests source
archives, this repository's build instructions and legal snapshots, and a
`SHA256SUMS` inventory. Sources are supplied alongside binaries; this project
does not rely solely on upstream hyperlinks or make a written source offer.

The release gate compares runtime and source inventories, checks archive
checksums, and refuses a missing exact source version. Never delete source
manifests/blobs while distributing their paired runtimes, including untagged
source images retained by runtime digest references. Retag sources as needed
to protect them from package-cleanup policies. Redistributors must preserve
notices, retain/provide the paired sources, and review CUDA redistribution terms.

See `README.md` for extraction and release instructions. `third_party/manifest.json`
records where each legal snapshot came from and its SHA-256 checksum. These
checks verify retained artifacts and pairing; they are not a claim that a single
license applies to the whole container.
