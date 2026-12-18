# Responses HTTP 维护与验收

维护分支 `maintenance/responses-http`，交付工作树 `/Users/siyu/codes/github/sub2api-responses-http`。`main` 指向官方源码。通用流程见[部署与回滚](部署与回滚.md)。本机的回滚镜像、备份点和切换门槛以[实机部署附录（仅本地）](../../docs/ops-local/部署附录.md)为准。

## 上游核对

2026-12-08 北京时间查官方 GitHub API，取得 PR 的 head、源文件差异、issue 讨论、正式 release 时间，并 fetch 官方 tag 与 PR head。标签均为 annotated tag。表内 SHA 是解引用后的 **commit**。

| 对象 | commit | 状态或发布时间（北京时间） |
|---|---|---|
| 官方 `v0.2.27` | `4f41f253f4422753ce7ba16f7ad7ab5d0bdf05e5` | 2026-12-02 16:35:24 |
| 官方 `v0.2.28` | `aa5d53fe81509314f371d53e3b3aa6495ac88b00` | 2026-12-07 17:49:17，核对时最新正式版 |
| 官方 `main`、fork 远端 `main`、本地 `main` | 同 `v0.2.28` | 三者 commit 完全相同 |
| PR #8985 | `840a8503cceb49bc8a1b9bcdfa55d5902af8e35d` | open，行为提交 `7760bdf09`，head 另有测试调整 |
| PR #9014 | `062f21c033aa1d5bc08f7174dd3aca585c9f62a2` | open，行为提交 `63f83b1e1`，head 还改了 gorilla/websocket 依赖 |
| issue #8930 | 不适用 | open；有多个客户端、版本、透传模式和用量口径的报告 |

两个 head 和两个行为提交均不在上述正式标签历史中。两个标签的实际出站测试也显示缺口仍在。两个 PR 的修复发布时间均待定。#8985 将 6.2 网关合成默认移到首条 developer，按实际模型处理 system；已有**不同的**客户端前缀时仍会在它之前加一份完整默认。#9014 在普通 OAuth HTTP 同时满足 Codex 客户端识别、规定的前置 developer 消息结构时跳过两次合成入口；其它模型也适用，字符串前缀或缺少前缀沿用默认。它没有把普通合成默认移出顶层。

官方数据可在一次性克隆里重查。复现历史行为请用表中的 SHA；PR 的活动引用以后可能移动。

```bash
P=$PWD   # 在维护工作树根目录执行
T=$(mktemp -d)
git clone -q --no-checkout https://github.com/Wei-Shaw/sub2api.git "$T/up"
git -C "$T/up" fetch origin refs/pull/8985/head:refs/audit/8985 refs/pull/9014/head:refs/audit/9014
git -C "$T/up" rev-parse 'v0.2.27^{commit}' 'v0.2.28^{commit}' refs/audit/{8985,9014}
git ls-remote https://github.com/SuJiurong/sub2api.git refs/heads/main
for n in 8985 9014; do
  curl -fsSL "https://api.github.com/repos/Wei-Shaw/sub2api/pulls/$n" | jq '{state,merged_at,head:.head.sha}'
  git -C "$T/up" diff --stat "v0.2.28...refs/audit/$n"
done
for rev in 840a8503 7760bdf09 062f21c0 63f83b1e1; do
  git -C "$T/up" tag --contains "$rev"
done
for tag in v0.2.27 v0.2.28; do
  curl -fsSL "https://api.github.com/repos/Wei-Shaw/sub2api/releases/tags/$tag" | jq '{tag_name,published_at,draft,prerelease}'
done
curl -fsSL 'https://api.github.com/repos/Wei-Shaw/sub2api/issues/8930' | jq '{number,state,title}'
curl -fsSL 'https://api.github.com/repos/Wei-Shaw/sub2api/issues/8930/comments?per_page=100' | jq -r '.[]|[.id,.html_url]|@tsv'
for pair in 'v0.2.27 legacy' 'v0.2.28 legacy' '840a8503 pr8985' '062f21c0 pr9014'; do
  read -r rev mode <<< "$pair"
  git -C "$T/up" worktree add -q --detach "$T/$rev" "$rev"
  cp "$P/backend/internal/handler/responses_http_contract_test.go" "$T/$rev/backend/internal/handler/"
  (cd "$T/$rev/backend" && RESPONSES_CONTRACT_EXPECT="$mode" go test -tags=unit -count=1 -v -run '^TestResponsesHTTPPrefixContract$' ./internal/handler) || exit 1
done
```

## 出站内容和入账

夹具把 `POST /v1/responses` 注册到生产 `OpenAIGatewayHandler.Responses`，注入合成认证和账户，用真实选号、请求构造、SSE 解析、HTTP 连接池及 `RecordUsage` 跑完整链。测试传输适配器断言原目的地址是 Codex Responses，只把目的地重定向到 loopback，假上游从 socket 读 body。计费仓储记录每次 `Apply` 和 usage `Create`；夹具不做去重，第二次调用会导致断言失败。

对照均由同一套八组路由测试取得。下表普通 OAuth 请求的外部模型为 Astra，账号映射后为 Sol。一个“默认”指与该版本该模型内置默认文本逐字相等的一整份。`fixture-base` 和 `fixture-turn` 是不同的合成文本。

| 输入 | v0.2.27 / v0.2.28 | #8985 head | #9014 head | 本地补丁 |
|---|---|---|---|---|
| 首条 developer，单段 `input_text`，无顶层 | 顶层默认 25,958 UTF-8 字节 | 在客户前面加一条默认，顶层空 | 仅客户前缀 | 仅客户前缀 |
| 首条 developer，字符串内容 | 同上 | 同上 | 顶层默认 | 仅客户前缀 |
| 首条 developer 字符串恰好等于完整模型默认 | 同一文本两份，顶层及前缀各一份 | 仅前缀一份 | 同正式版 | 仅前缀一份 |
| developer + 显式本轮指令 | 前缀一次，本轮一次 | 同左 | 同左 | 同左 |
| system + 显式本轮指令 | system 文本与本轮合并到顶层，共 26 字节 | 转 developer，本轮 12 字节 | 同正式版 | 转 developer，本轮 12 字节 |
| 仅 user | 顶层默认一次 | 首条 developer 默认一次 | 顶层默认一次 | 首条 developer 默认一次，顶层 `""` |
| 映射到 6.1 Sol，字符串 developer | 顶层默认一次 | 同左 | 同左 | 同左 |
| OAuth 透传，模型 Astra，无顶层 | 顶层缺省 | 同左 | 同左 | 同左 |

已有 `developer` 与额外网关默认是两段不同的输入。两次默认注入检查在基线夹具里合计产生一份默认，并非两份相同默认。补丁只处理普通非 compact、非协议桥接的 OpenAI OAuth HTTP、映射后的 GPT-6.2 Sol/Astra 家族。首条消息可为 Codex 内容数组或字符串；保留 additional_tools 前导声明，不把历史中较晚的开发者消息当成本轮前缀。透传有独立的模型判断，对名称含 Codex 的其它模型可能补顶层，不能推广为全平台原样透传。显式配置的强制模板、其它客户端侧注入、真实缓存击中率须另查。

假上游固定发总输入 30、cached 11、输出 7。修复前后均得到同一个本地结算键对应的一次 `Apply`、一条 usage，分别记录未缓存输入 19、cache-read 11、输出 7。`reset_retry` 中假上游已读完第一次 POST 后断开，网关再次发同一内容，两个上游 attempt 只收到一次可结算 usage。上游是否对第一次执行收费由上游决定。本地没有用生产数据库、真实上游发票、缓存引擎或 tokenizer。截图 A 的节省百分比、社区的约 5.4k token 和特定账号配置都不能当作本次测量。

## 采样与查询

真实配置键 `gateway.responses_http_sample_percent`，环境变量 `GATEWAY_RESPONSES_HTTP_SAMPLE_PERCENT`。启动配置默认 1，0 关闭，100 强制每个合格请求采样，范围外拒绝启动。Compose 须在应用服务显式传入环境变量，单写 `.env` 未必进入容器。默认设置已经生效时不需要改 Compose。测试直接设配置结构体，不接受客户端强制采样的 header。

采样决定只在普通 Responses HTTP SSE 入口做一次。原点是同一入站 `Responses` handler 的 `requestStart`，所有 `_us` 都是同一 Go 单调时钟相对这一起点的整数微秒，含入站处理、排队及之前 attempt。`start_us` 是本次调用上游传输前，`got_conn_us` 是传输取得连接，`wrote_request_us` 是首次成功写完请求回调，`headers_us` 是上游 `Do` 返回响应，`upstream_text_us` 是网关 SSE 解析器看到首个 **非空字符串** `response.output_text.delta`。空字符串、注释、空 data、推理和工具事件不计，空格字符是有效输出。此值描述网关读到正文的时刻，客户端显示首字需要客户端另行打点。原有语义 TTFT 的归因、转发和扣费继续走上游实现。

`sample_id` 是网关随机 UUID，`request_id_sha256` 可用请求中间件的 `request_id` 关联。每次 `Do` 递增 `attempt`；同一 `Do` 内再次 `GetConn` 时递增 `wire`，上一个连接尝试记 `transport_replay`。`route=proxy` 表示该次传输传入非空账户代理，`direct` 表示未传入；插件内部、透明网络代理和下游网络不可见。`reused` / `was_idle` 是本机传输元数据。新字段只记哈希、随机 ID、计数、时间和枚举，不复制请求头、正文、URL、代理地址或错误文本。

`null` 表示观察点没有发生或传输没有提供回调；无响应时 `status=0`。典型完整顺序为 `start ≤ got_conn ≤ wrote_request ≤ headers ≤ upstream_text`。并发早响应可能早于写完成，微秒取整可相等。成功读完且有文本为 `completed_text`，无文本正常结束为 `completed_no_text`；HTTP 错误、传输失败、流失败等分别保留，就算读过文本也会排除。另有 `header_timeout`。取样只覆盖普通 Responses 上游和该路径的透传 SSE；转其它协议、WS、compact 及未发起上游的本地拒绝不纳入。日志级别、全局日志二次采样或采集器丢弃可能减少样本数。

```bash
# 从维护工作树根目录执行；所有请求和凭据均为本地合成数据
(cd backend && go test -tags=unit -count=1 -v -run '^TestResponsesHTTP' ./internal/handler) > /tmp/responses-test.log
sed -n 's/^.*SAMPLE //p' /tmp/responses-test.log > /tmp/responses.jsonl
RID=fixture-request
HASH=$(printf %s "$RID" | shasum -a 256 | cut -d' ' -f1)
jq -c --arg key "$HASH" 'select(.request_id_sha256==$key)|{sample_id,attempt,wire,outcome,got_conn_us,wrote_request_us,headers_us,upstream_text_us}' /tmp/responses.jsonl
jq -s -f maintenance/responses/percentiles.jq /tmp/responses.jsonl
jq -s 'group_by(.outcome)|map({outcome:.[0].outcome,n:length})' /tmp/responses.jsonl
```

实际一轮回环记录的投影，单位 µs。数值只用于核对查询。

| 来源 | attempt | reused | got | wrote | headers | text |
|---|---:|---|---:|---:|---:|---:|
| 新代理连接，透传 | 1 | false | 501 | 540 | 998 | 1129 |
| 同请求连接复位 | 1 | false | 1963 | 2029 | null | null |
| 同请求重试成功 | 2 | false | 2471 | 2538 | 2681 | 2845 |

`percentiles.jq` 采用 nearest-rank，按直连/代理、透传、复用、重试分组，同时输出 n。仅纳入 HTTP 2xx、成功有文本、完整有序的单连接记录，缺失值不填 0。`upstream_wait` 为写完到首个文本，`headers_to_text` 为收头到首个文本。现场按固定时间窗口导出该事件的 JSONL，同一请求即使重试也保留相同 `sample_id`。

## 维护与后续发布

产品代码、测试和 workflow 同在一个维护分支。`maintenance/responses/base` 固定上次对齐的官方 commit；`prepare.sh` 用临时 Git index 生成白名单运行时代码 diff，只复制两份测试。维护目录、旧版前端、旧版 Dockerfile 不会覆盖新 release。可本地审阅后合成一个维护提交。以后 `main` 只快进到官方 `main`，该工作流不写任何分支或 tag。

1. 仅在另行授权后将维护分支放到 fork，并把 **fork 默认分支** 设为 `maintenance/responses-http`。在设置里只启用本方案需要的 workflow，尤其留意同仓库继承的上游 release 流程。schedule 从默认分支读取，手动 dispatch 也须默认分支上存在 workflow，选择该维护分支。官方仓库打 tag 不触发 fork。GitHub 可能暂停长期无活动的定时任务，需监控最近一次成功检查。
2. 默认只检查。每六小时轮询正式 releases（默认下限 `v0.2.28`），排除 draft、prerelease 和非 `vX.Y.Z`。检查 release 标签、实际 SHA 和源码 VERSION。`RESPONSES_RELEASE_FLOOR` 可调整起点；手动可选具体 tag。检查回执按正式 tag、upstream SHA、维护 SHA 去重；Actions artifact 到期后会重新检查。
3. 用相同路由夹具先测干净上游行为。完全等价时停止并提示退役；不符已知基线也停止。通过 `git apply --check`、应用、两组端到端测试、完整后端 unit 后，才有资格进入构建。系统在 Actions runner 按官方 Dockerfile 构建 Linux amd64/arm64。部署时按附录选取已经验证的平台镜像。
4. 后续授权发布时配置 GitHub Environment `responses-ghcr` 的审批、分支限制和 fork 对专用 GHCR 包的写权限，再设仓库变量 `RESPONSES_PUBLISH=true`。校验 job 只有 `contents: read`，构建 job 无仓库或包权限。可复用 workflow 调用方声明最大权限，只有 `publish` job 获取 `packages: write`，不 checkout 或执行上游源码。digest 来自已测试源码构建的 OCI index，`skopeo copy --all --preserve-digests` 只写 `ghcr.io/<fork-owner>/<repo>-responses@sha256:…`；只有相同内容能落在同一 digest，无可被覆盖的 `latest` 或 release 标签。成功后复读远端字节比对，digest 与双 SHA 同存 Actions summary 和 `published-*` 回执。保留部署使用的包版本及回执，不清理它。基础镜像使用上游 Dockerfile，重新构建可能产生不同 digest；部署复现用原 digest。
5. 官方完全通过前缀合约后，以该正式 SHA 更新 `base`，在新基线只重放计时插桩、测试和维护工具，删除本地 `openai_responses_prefix.go` 及旧前缀调用点。`prepare.sh` 将要求裸上游直接通过 `fixed` 测试。#8985 或 #9014 仅部分满足合约时，新基线的对照应逐项评估，只保留缺少的行为。保留三点计时，除非将来官方归因、失败语义和字段也通过同等验证。

```bash
# 在维护工作树根目录；T/up 是前文获取正式标签的本地仓库
bash maintenance/responses/dry-run.sh "$T/up"
(cd backend && go test -race -tags=unit -count=1 -run '^TestResponsesHTTP' ./internal/handler)
(cd backend && go test -tags=unit -count=1 ./...)
actionlint .github/workflows/responses-{releases,candidate}.yml
git status --short --branch
git diff --check
```

Dry-run 在自己的临时克隆内验证 `v0.2.28`、合成等价版本、同名文件冲突和行为断言失败。没有发布调用。远端 workflow 调度、GHCR 接受多架构 digest、镜像实际拉起、生产 schema 双向兼容及账单对照，留作授权后的验收。生产机只拉镜像。
