#!/usr/bin/env bash
set -euo pipefail
policy=$(cd "$(dirname "$0")/../.." && pwd)
candidate=$(cd "${1:?fresh official checkout}" && pwd)
tag=${2:?release tag}
sha=${3:?peeled SHA}
[[ $candidate != "$policy" && $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ && $sha =~ ^[a-f0-9]{40}$ ]]
[[ $(git -C "$candidate" rev-parse HEAD) == "$sha" ]]
[[ $(git -C "$candidate" rev-parse "refs/tags/$tag^{commit}") == "$sha" ]]
[[ $(git -C "$candidate" rev-parse --show-toplevel) == "$candidate" ]]
[[ -z $(git -C "$candidate" status --porcelain --untracked-files=all) ]]
[[ $(tr -d '[:space:]' < "$candidate/backend/cmd/server/VERSION") == "${tag#v}" ]]
base=$(cat "$policy/maintenance/responses/base")
[[ $base =~ ^[a-f0-9]{40}$ ]]
git -C "$policy" merge-base --is-ancestor "$base" HEAD
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
prefix_test=backend/internal/handler/responses_http_contract_test.go
timing_test=backend/internal/handler/responses_http_timing_test.go
for fixture in "$prefix_test" "$timing_test"; do
  [[ ! -e "$candidate/$fixture" ]]
  cp "$policy/$fixture" "$candidate/$fixture"
done
prefix_probe() (
  cd "$candidate/backend"
  RESPONSES_CONTRACT_EXPECT="$1" go test -tags=unit -count=1 -run '^TestResponsesHTTPPrefixContract$' ./internal/handler
)
paths=(
  backend/internal/config/config.go
  backend/internal/handler/openai_gateway_handler.go
  backend/internal/service/openai_gateway_forward.go
  backend/internal/service/openai_gateway_passthrough.go
  backend/internal/service/openai_gateway_response_handling.go
  backend/internal/service/openai_responses_timing.go
)
# The fixture measuring timing depends on the fork's config, so enable it after probing upstream.
mv "$candidate/$timing_test" "$scratch/timing.go"
if [[ -f "$policy/backend/internal/service/openai_responses_prefix.go" ]]; then
  if prefix_probe fixed >"$scratch/fixed.log" 2>&1; then
    echo "Official source passes the prefix contract. Retire the prefix patch before publishing." >&2
    exit 3
  fi
  prefix_probe legacy
  paths+=(backend/internal/service/openai_codex_transform.go backend/internal/service/openai_responses_prefix.go)
else
  prefix_probe fixed
fi
mv "$scratch/timing.go" "$candidate/$timing_test"
(
  export GIT_INDEX_FILE="$scratch/index"
  cd "$policy"
  git read-tree "$base"
  git add -- "${paths[@]}"
  git diff --cached --no-ext-diff --binary "$base" -- "${paths[@]}" > "$scratch/runtime.patch"
)
[[ -s "$scratch/runtime.patch" ]]
git -C "$candidate" apply --check --whitespace=error "$scratch/runtime.patch"
git -C "$candidate" apply --whitespace=error "$scratch/runtime.patch"
git -C "$candidate" diff --check
(
  cd "$candidate/backend"
  RESPONSES_CONTRACT_EXPECT=fixed go test -tags=unit -count=1 -run '^TestResponsesHTTP(PrefixContract|Timing)$' ./internal/handler
)
