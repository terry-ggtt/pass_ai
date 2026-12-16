# V1.0 部署、升级、备份与恢复

## 单机部署

需要 Docker Engine/Desktop 与 Compose。完整应用在 `compose.production.yaml`，原 `compose.yaml` 保留为宿主机开发的三个依赖服务。完整配置的数据库、Redis、Qdrant 仅在内部网络开放，API 默认仅绑定 `127.0.0.1:8000`。

若同机已有宿主机 API 占用 8000，先在维护窗口停掉它和对应 Worker，或在新配置中选择其他宿主端口。新 Compose 项目使用新卷，不会自动接管旧开发库；迁移旧数据按下文备份/空目标恢复，验证后再切换入口。

```powershell
Copy-Item .env.production.example .env.production
# 在本机编辑 .env.production：用随机 URL 安全密码替换 POSTGRES_PASSWORD。
# 本机 HTTP 体验设置 PASSAI_COOKIE_SECURE=false；公网 HTTPS 必须 true。
docker compose --env-file .env.production -f compose.production.yaml build
docker compose --env-file .env.production -f compose.production.yaml up -d
docker compose --env-file .env.production -f compose.production.yaml ps
```

首次构建需要下载系统依赖、Python/Node 依赖，耗时受网络影响；`.env`、私人资料和宿主机依赖目录不进入构建上下文。镜像以 UID 10001 的普通账户运行。迁移服务先前向升级，再只补充缺失的官方学校元数据，不覆盖管理员维护条目，不创建默认密码、默认管理员或推测邮箱域名。

本地 BGE 模型由 `model-init` 下载至模型卷，校验 ONNX 摘要；API 等迁移和模型初始化完成后启动，Worker 等 API readiness 通过后启动。真实联调使用已下载模型的只读挂载验证，不把缓存命中描述为本次重新下载。远程模型接口密钥只放服务环境文件；平台 `PASSAI_AI_CONSENT` 与用户个人授权均需开启，才允许外发。

本机 Docker Hub 授权地址连接失败时，本次使用 Docker Official Images 的 [ECR Public 发布](https://www.docker.com/blog/news-from-aws-reinvent-docker-official-images-on-amazon-ecr-public/)构建，实际命令：

```powershell
docker build --build-arg NODE_IMAGE=public.ecr.aws/docker/library/node:22-bookworm-slim --build-arg PYTHON_IMAGE=public.ecr.aws/docker/library/python:3.12-slim-bookworm -t passai:1.0.0 .
docker compose --env-file .env.production -f compose.production.yaml up -d --no-build
```

## HTTPS 与真实邮件

公网使用前设置自己的域名解析、`PASSAI_DOMAIN`、真实运维邮箱 `PASSAI_TLS_EMAIL`，将 Cookie Secure 设为 true，配置 SMTP；再启用 HTTPS profile：

```powershell
docker compose --env-file .env.production -f compose.production.yaml --profile https up -d
```

Caddy 管理 TLS、上传体积上限、压缩和安全头，应用继续提供同源页面/API。没有域名与 DNS 授权时不执行公网发布；本轮只验证配置和本机容器链路，不声称颁发了公网证书。反向代理下若需要真实客户端 IP，明确设置可信代理范围，不允许任意公网客户端伪造代理头。

校园邮箱验证还需管理员录入有可靠依据的精确域名。SMTP 未配置时可使用人工审核，但必须安排真实审核人员；学校目录本身不证明任何学生身份。管理员初始化：注册自己的账户，再在受控主机执行原 `scripts/campus_admin.py grant --email ...`，没有注册自助提权。

## 数据、日志与运行检查

持久卷：pgdata（主数据）、files（原件）、identity（短期身份图片）、mail（仅开发邮件）、models、qdrantdata。凭证审核后删除，未处理最长 72 小时，需要 Worker 持续维护。备份策略排除身份原图和邮件令牌，避免已核验图片在普通备份中长期留存。

`GET /api/v1/health` 为进程存活，`GET /api/v1/ready` 探测 PG/Redis/Qdrant，不暴露连接信息。Worker 独立心跳探针包含长任务租约期间续期。管理员 `GET /api/v1/ops/status` 查看聚合积压、最老等待和 Worker 状态，普通学生不可访问。`scripts/diagnose_runtime.py` 仅供部署侧运维执行，输出队列与 SQL 计时，不导出学生内容。

PostgreSQL 配置 500ms 慢语句阈值、隐藏参数日志；应用日志滚动保留，定期按运维制度轮转其他容器日志。现有每课程额度、租约恢复和来源版本检查保留。监控队列等待增长、失败比例、磁盘容量、DB 连接、Worker 心跳；不把增加 Worker 当作所有问题的默认解法。

## 一致性备份

在维护窗口执行。工具会停止当前正在运行的 API/Worker/HTTPS 服务，导出 PostgreSQL 自定义格式及原件归档，再在 finally 中恢复之前运行的服务。执行期间不能有其他程序直接写数据库/文件。

```powershell
.venv\Scripts\python.exe scripts/stack_backup.py --project passai-production --env-file .env.production backup data/backups/2026-11-01
```

输出 database.dump、files.tar、manifest.json（SHA256）。不包含身份原图、邮件令牌、模型缓存、`.env`、Redis 唤醒或向量索引。**备份含学生邮箱、密码散列、私人资料和学习记录，必须置于受限或加密存储；脚本本身不加密、不上传。** 环境密钥另行安全托管，制定备份保留/删除规则；文件归档可能含尚未被周期清理的原件，不能无限期保留。

## 恢复到新环境

只恢复到全新空数据库与空文件卷，拒绝覆盖正在运行或已经有表的目标。先校验备份摘要和归档路径，恢复 PG/原件，应用前向迁移，删除所有旧会话、废止待核验凭证/邮箱令牌，重置中断工作并排队重建向量。已核验身份、共享审核记录、答卷、错题和计划保留；待核验者需重新提交。提供商在中断前可能已处理的模型请求无法保证不重复计费，保留额度记录。

```powershell
# 用新的项目名和单独的恢复配置文件，不复用生产卷。
docker compose --env-file .env.restore -p passai-restored -f compose.production.yaml up -d postgres redis qdrant model-init
.venv\Scripts\python.exe scripts/stack_backup.py --project passai-restored --env-file .env.restore restore data/backups/2026-11-01
docker compose --env-file .env.restore -p passai-restored -f compose.production.yaml up -d --no-build
```

恢复后所有人重新登录，等待索引就绪再验证检索；核对原件摘要、答卷分数、错题、已完成计划项和共享撤销。确认后再切换域名/流量。失败目标保留供排查，不自动删除数据库或生产卷。不要使用 `down -v` 作为已有数据环境的日常重启或回滚方式。

## 本轮验证范围

独立项目 `passai-v1check` 完整启动并走通真实文件、BGE 检索、客观考试和计划；备份恢复至独立空项目 `passai-v1restore`。旧会话失效、原件 SHA256、错题、昵称和已完成计划项通过真实 HTTP 校验。测试环境的模型使用已有缓存，外部 LLM 关闭；没有重复消耗真实模型费用，没有部署到公网主机。结果详见 [交付报告](v1-delivery-report.md)。
