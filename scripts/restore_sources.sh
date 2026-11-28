#!/usr/bin/env bash
# Restore the source files of the release vX.Y.Z into artifacts/, so that
# `dvc repro` reuses them instead of fetching ROR, IPEDS, Wikidata and
# Wikipedia again.
#   scripts/restore_sources.sh TAG
# Downloads ror_dist, ror, wikidata_dist, wikidata, wikipedia and ipeds
# (<stage>.parquet) with gh, checks them against the release's SHA256SUMS, then
# runs `dvc commit -f` on those stages in the os_institutions:dvc image (task
# docker:build:dvc) so dvc.lock records the files as current. DVC still reruns a
# stage whose params.yaml values differ from the ones the files were built with;
# the release's manifest.json has them under sources.params.
# Run it from the repository root. Needs gh, docker.
set -euo pipefail

tag=${1:-}
[[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "usage: $0 vX.Y.Z" >&2; exit 2; }

sources=(ror_dist ror wikidata_dist wikidata wikipedia ipeds)

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

gh release download "$tag" --pattern SHA256SUMS --pattern manifest.json --dir "$work"
for s in "${sources[@]}"; do
  grep -q "  $s.parquet\$" "$work/SHA256SUMS" || { echo "Release $tag has no $s.parquet; it predates shipped sources." >&2; exit 1; }
  gh release download "$tag" --pattern "$s.parquet" --dir "$work"
done
(cd "$work" && grep -E "  ($(IFS='|'; echo "${sources[*]}"))\.parquet\$" SHA256SUMS | shasum -a 256 -c -)

for s in "${sources[@]}"; do
  mkdir -p "artifacts/$s"
  mv "$work/$s.parquet" "artifacts/$s/$s.parquet"
done

echo "Release $tag was built with these params; params.yaml should match them:"
jq -r '.sources.params // {} | to_entries[] | "  \(.key): \(.value)"' "$work/manifest.json"

docker run --rm --platform linux/amd64 -v "$(pwd):/opt/os-institutions" os_institutions:dvc \
  uv run dvc commit -f "${sources[@]}"
