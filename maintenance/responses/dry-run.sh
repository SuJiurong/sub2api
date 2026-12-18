#!/usr/bin/env bash
set -euo pipefail
policy=$(cd "$(dirname "$0")/../.." && pwd)
source_repo=${1:?local repository containing official v0.2.28}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
tag=v0.2.28
sha=aa5d53fe81509314f371d53e3b3aa6495ac88b00
git clone -q --shared --no-checkout "$source_repo" "$work/official"
git -C "$work/official" checkout -q --detach "$sha"
test "$(git -C "$work/official" rev-parse "$tag^{commit}")" = "$sha"
prepare() { bash "$policy/maintenance/responses/prepare.sh" "$work/official" "$1" "$2"; }
expect_stop() {
  local status=0
  prepare "$2" "$3" > "$work/failure.log" 2>&1 || status=$?
  if [[ "$status" != "$1" ]] || ! grep -Fq "$4" "$work/failure.log"; then
    cat "$work/failure.log" >&2
    return 1
  fi
  echo "Stopped before build/publish ($status): $4"
}
prepare "$tag" "$sha"
git -C "$work/official" diff --stat
echo "Clean release applied and tested."
reset_fixture() {
  git -C "$work/official" reset -q --hard "$sha"
  git -C "$work/official" clean -qfd
}
snapshot() {
  printf '%s\n' "${1#v}" > "$work/official/backend/cmd/server/VERSION"
  git -C "$work/official" add backend
  local tree commit
  tree=$(git -C "$work/official" write-tree)
  commit=$(git -C "$work/official" -c user.name=Fixture -c user.email=fixture@localhost commit-tree "$tree" -p "$sha" -m fixture)
  git -C "$work/official" tag "$1" "$commit"
  git -C "$work/official" checkout -q --detach "$commit"
  echo "$commit"
}
rm "$work/official/backend/internal/handler/"responses_http_{contract,timing}_test.go
equivalent=$(snapshot v99.0.1)
expect_stop 3 v99.0.1 "$equivalent" 'passes the prefix contract'
reset_fixture
printf 'package service\n' > "$work/official/backend/internal/service/openai_responses_timing.go"
conflict=$(snapshot v99.0.2)
expect_stop 1 v99.0.2 "$conflict" 'already exists'
reset_fixture
awk '/func defaultCodexSynthInstructions\(model string\) string \{/ {print; print "\tif model == \"gpt-6.2-sol\" { return \"fixture mismatch\" }"; next} {print}' \
  "$work/official/backend/internal/service/openai_codex_transform.go" > "$work/changed.go"
cp "$work/changed.go" "$work/official/backend/internal/service/openai_codex_transform.go"
broken=$(snapshot v99.0.3)
expect_stop 1 v99.0.3 "$broken" 'FAIL: TestResponsesHTTPPrefixContract'
