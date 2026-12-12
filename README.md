# Responses 正式版发布

`automation/responses` 是本 fork 的默认分支。唯一的工作流每四小时检查一次，可在 Actions 选择 `Responses 正式版跟随发布` 并输入正式 tag。`main` 只允许快进到官方 `main`。官方提交含 `.github/workflows` 变更时，`GITHUB_TOKEN` 没有 `workflows` 权限，快进会返回 403；此时只输出警告并继续按官方 tag 发布，不影响版本分支和镜像，需由持有该权限的维护者在本地执行 `git push origin upstream/main:main` 补齐。调度按版本顺序每轮处理一个待发布版本，失败时 Actions 将运行标为失败并按 GitHub 通知设置提醒维护者。

`patches/prefix.patch` 和 `patches/timing.patch` 来自已审阅的运行时提交 `3860dcdc774e85e6d151cbca0ed5741a75f1e8f9`。基线是官方 `v0.2.29`。在独立 Git index 中重放到官方 release 的实际 commit。对已审阅的请求转换和流处理路径采取保守检查，路径变更或重放冲突时先停下来复核。版本分支只创建一次。若官方完整实现了前缀行为，更新审阅基线和版本后缀，从重放序列移除 `prefix`。继续重放 `timing.patch`，核验建连、写完请求、收到首个非空正文的计时行为。

新版本运行上游后端单元和集成测试。构建与两次运行镜像的任务没有仓库写权限或包权限。只有受信任的 Git 操作和镜像传输任务拥有各自所需的临时写权限。发布采用同一包中的版本标签和完整补丁 SHA 标签。在摘要拉取及默认入口的版本核验通过后才创建版本标签。重复运行使用已发布摘要重新验收。部署使用运行摘要里的 `ghcr.io/sujiurong/sub2api-responses@sha256:…`。
