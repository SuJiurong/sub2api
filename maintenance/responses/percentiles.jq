def nearest($p): sort | .[((length * $p | ceil) - 1)];
map(select(.msg == "responses.http.attempt"
  and .outcome == "completed_text" and .status >= 200 and .status < 300
  and .got_conn_count == 1 and (.reused | type) == "boolean"
  and ([.start_us,.got_conn_us,.wrote_request_us,.headers_us,.upstream_text_us] |
    all(type == "number") and . == sort)))
| group_by([.route,.passthrough,.reused,(.attempt > 1 or .wire > 1)])
| map({
  route: .[0].route, passthrough: .[0].passthrough, reused: .[0].reused,
  retry: (.[0].attempt > 1 or .[0].wire > 1), n: length,
  us: (map({
    acquire: (.got_conn_us - .start_us),
    write: (.wrote_request_us - .got_conn_us),
    upstream_wait: (.upstream_text_us - .wrote_request_us),
    headers_to_text: (.upstream_text_us - .headers_us),
    ingress_to_text: .upstream_text_us
  }) | . as $times | .[0] | with_entries(.key as $key |
    .value = ($times | map(.[$key]) | {p50: nearest(0.50), p95: nearest(0.95)})))
})
