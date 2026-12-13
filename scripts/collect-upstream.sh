#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Preserve exact upstream source and notices before any build output is created.
set -euo pipefail
checkout=$1
project=$2
revision=$3
staging=${STAGING_DIR:-/staging}
test "$(git -C "$checkout" rev-parse HEAD)" = "$revision"
mkdir -p "$staging/sources/upstream" "$staging/licenses/$project"
git -C "$checkout" archive --format=tar.gz --prefix="$project/" HEAD \
    > "$staging/sources/upstream/${project}-${revision}.tar.gz"
(
    cd "$checkout"
    while IFS= read -r -d '' path; do
        basename=${path##*/}
        case "${basename,,}" in
            *license*|*licence*|*notice*|*copyright*|copying*|authors*)
                mkdir -p "$staging/licenses/$project/$(dirname "$path")"
                cp "$path" "$staging/licenses/$project/$path"
                ;;
        esac
        case "$path" in
            *.h|*.hpp|*.c|*.cc|*.cu)
                printf '\n--- %s ---\n' "$path" >> "$staging/licenses/$project/SOURCE-HEADERS.txt"
                awk '
                  /^[[:space:]]*\/\*/ { block=1 }
                  block { print; if (index($0, "*/")) block=0; next }
                  /^[[:space:]]*\/\// { print; next }
                  /^[[:space:]]*$/ { next }
                  { exit }
                ' "$path" >> "$staging/licenses/$project/SOURCE-HEADERS.txt"
                ;;
        esac
    done < <(git ls-files -z)
)
test -s "$staging/licenses/$project/LICENSE.txt"
printf '%s\t%s\n' "$project" "$revision" >> "$staging/sources/upstream-revisions.tsv"
