#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run before adding source-collection tools, so their packages are not included.
set -euo pipefail
destination=/usr/share/sparkrun-rdma-test
mkdir -p "$destination"
dpkg-query -W -f='${binary:Package}\t${Version}\t${source:Package}\t${source:Version}\n' \
    | LC_ALL=C sort > "$destination/runtime-packages.tsv"
while IFS=$'\t' read -r package _rest; do
    if ! test -s "/usr/share/doc/${package%%:*}/copyright"; then
        echo "Missing runtime copyright file for $package" >&2
        exit 1
    fi
done < "$destination/runtime-packages.tsv"
test -d /usr/share/common-licenses
