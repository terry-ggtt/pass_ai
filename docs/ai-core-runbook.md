# AI 核心模块运行手册

## 本机启动

要求 Python 3.12、Docker Compose、Node.js 22。以下 PowerShell 命令从项目根目录运行。已有环境保留原配置。开发环境只绑定回环地址，使用独立数据库。确认没有其他 Worker 消费测试队列后再运行集成测试。

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
if (!(Test-Path .venv/Scripts/python.exe)) { py -3.12 -m venv .venv }
$py = '.\.venv\Scripts\python.exe'
$env:PYTHONPATH = 'backend'
$env:PYTHONUTF8 = '1'
& $py -m pip install -r backend/requirements-dev.lock.txt
$env:PASSAI_EMBEDDING_PROVIDER = 'local'
$env:PASSAI_EMBEDDING_MODEL = 'BAAI/bge-small-zh-v1.5'
$env:PASSAI_EMBEDDING_DIM = '512'
$env:PASSAI_EMBEDDING_LOCAL_PATH = 'data/models/bge-small-zh-v1.5'
docker compose up -d --wait
& $py scripts/download_embedding.py
& $py scripts/bootstrap.py
& $py -m alembic check
& $py scripts/evaluate.py --output data/parser.json
& $py scripts/evaluate_retrieval.py --dataset samples/evaluation/core/demo.json --status synthetic --plans baseline sparse A structured --output data/demo.json
```

在已配置本地模型的同一终端用 `& $py -m uvicorn app.main:app --host 127.0.0.1 --port 8000` 启动 API。另一个终端配置相同的环境变量后用 `& $py -m app.jobs` 启动 Worker。也可以将上述四个 Embedding 变量写入本地 `.env`。前端可在 frontend 下运行 `npm ci` 和 `npm run build` 后由 API 提供。运行 `& $py scripts/smoke_ai_core.py --output data/smoke.json` 创建临时课程，验证三种检索及原文位置，并提交课程删除。测试账号留在测试库中。

交互演示可注册测试账号、建立示例课程，等待五份资料就绪，在原题下请求解答或变式。使用新课程上传自编资料并确认原文和知识点后也能复现。真实外部生成需要平台开关、模型凭证和个人文字授权，图片另行授权。测试脚本默认不会向服务商发送本地真实试卷。

## 检索模式与版本

私有搜索使用已登录会话，POST 请求需附 CSRF 令牌。接口路径为 `/api/v1/courses/{course_id}/search`，请求体示例如下。

```json
{"query":"页号与页内偏移如何计算","mode":"hybrid","explain":true}
```

省略 explain 保持原列表响应。打开后返回 hits、sufficient、message 和 trace。空列表不能证明问题无解。证据不足时应补充资料或检查确认、索引和授权状态。课程所有者、共享成员与授权修订均由服务端解析。共享搜索跟随服务端模式，不能由客户端指定投影或用户 ID。

| 配置 | 行为 |
|---|---|
| PASSAI_RETRIEVAL_MODE | bm25 默认、dense、hybrid、hybrid_rerank |
| PASSAI_CHUNK_STRATEGY | fixed 保持原窗口，structured 启用章节、试题与父子关联 |
| PASSAI_RETRIEVAL_CANDIDATES / PASSAI_RRF_K / PASSAI_RERANK_LIMIT | 每路 32，融合常数 60，精排前 12 |
| PASSAI_DENSE_MIN_SCORE / PASSAI_RERANK_MIN_SCORE | 余弦门槛 0.30，精排 sigmoid 门槛 0。不同通道分数不能直接比较 |
| PASSAI_ANSWER_CONTEXT_TOKENS / PASSAI_VARIANT_CONTEXT_TOKENS | 证据区估算预算 3200 / 4400，最多 3 / 6 段，模型用量按真实 usage 单独核算 |
| PASSAI_EMBEDDING_REVISION | 自定义权重版本。变更会切换向量集合，需重建 |
| PASSAI_RERANKER_PATH | 本地包含 tokenizer、配置和 safetensors 的单分数交叉编码器目录 |

仅切检索模式不需要重新索引。切换切分、权重版本或维度时，保持 API 与 Worker 配置一致。先迁移并用 `& $py scripts/reindex_course.py <course_uuid>` 预览，再加 `--apply` 排入当前课程。共享投影由维护任务补齐。重建期间使用 bm25 可从已发布页即时检索。旧集合与新集合隔离，回滚切换原配置即可。新策略建好前直接查新 Dense 集合可能返回空。相同集合内对旧修订做清理，切换 Embedding 模型后旧集合的物理清理由运维在核对无使用者后处理。

Alembic 从 96d0697ec7b2 连续升级至 0c0faabb0172 和 1d0bb71891bc。前者添加就绪文档和调用时间索引，后者给 documents 增加 indexed_revision，仅回填 ready 行。升级前备份并安排维护窗口，建索引和回填需要表锁。回滚时先停写并恢复旧应用和原切分配置，再在备份与旧库版本确认后执行 `alembic downgrade 96d0697ec7b2`。迁移不会回滚 Qdrant 数据。

## 复现实验

在独立测试库中运行。B、C 需要本地精排权重。安装可选依赖后执行 pip check。示例路径用的是本次验证的 Hugging Face 快照。没有本机私有 PDF 时可以运行上面的自编演示。

```powershell
& $py -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.9.1
& $py -m pip install -c backend/requirements.lock.txt -r backend/requirements-rerank.txt
& $py -m pip check
$env:PASSAI_RERANKER_PATH = "$env:USERPROFILE\.cache\huggingface\hub\models--BAAI--bge-reranker-base\snapshots\2cfc18c9415c912f9d8155881c133215df768a70"
$ml = (Get-ChildItem 'D:\course-data\ml' -Recurse -Filter '机器学习综合复习资料(2020级).pdf').FullName
$os = 'D:\course-data\os\《操作系统》题库.pdf'
foreach ($split in 'dev','holdout') {
  & $py scripts/evaluate_retrieval.py --os $os --ml $ml --split $split --plans baseline sparse A B C structured --output "data/$split.json"
  if ($LASTEXITCODE) { throw 'retrieval failed' }
}
& $py scripts/compare_retrieval.py docs/experiments/dev.json data/dev.json --base sparse --candidate sparse --output data/regression.json
& $py scripts/compare_retrieval.py data/holdout.json data/holdout.json --candidate C --output data/ablation.json
& $py -m pytest -q -p no:cacheprovider backend/tests
```

脚本按 SHA-256 检查两份原始资料，验证标签页码，预测器只接收查询和文档。每份文档拥有独立的临时账号和课程，最终回滚测试事务并删除该课程的向量。可加 `--cache data/private-eval` 复用本地解析，每个缓存文件包含原文，禁止对外分发。换解析器后使用新的空缓存目录。对照时脚本核对原文摘要、数据集版本、划分、题号、状态和 K。任一质量指标低于容忍度时退出码为 1，可用 `--tolerance` 设置绝对容忍值，`--p95-limit` 设置毫秒上限。排名对照和原始逐题预测保存在 docs/experiments。

### 标注与审核

samples/evaluation/core/retrieval.json 中 32 条为真实资料的待审核问题。dev 用于选型，holdout 用于复验。它们共享课程文档，按查询划分。审核员独立查看原文，检查是否存在多个正确页、跨页答案或题意歧义。主依据权重 2，补充依据 1。更正查询、拆分或来源时生成新版本，不覆盖旧版，也不要根据检索返回的名次修改标签。审核表格式如下，实际填写时替换示例值。

```json
{"dataset_sha256":"源JSON的完整SHA256","version":"private-pages-v2","decisions":[
  {"id":"os3","approved":true,"reviewer":"审核人标识","rationale":"独立核查结论及依据","relevance":{"23":2}}
]}
```

运行 `& $py scripts/review_cases.py samples/evaluation/core/retrieval.json data/review.json data/reviewed.json`。仅显式批准、有审核人和理由的 pending 条目可转为 confirmed。用 `--dataset data/reviewed.json --status confirmed` 单独出报告。自编样本使用 synthetic。审核记录由操作者负责真实性，脚本校验字段和版本，不提供身份签名。

### 生成评测及治理

`scripts/evaluate.py` 复用原有微积分 PDF、知识点匹配、引用及规则变式，支持传入冻结预测。独立运行下列脚本需要获准的外部服务和专用测试库。会产生用量，使用项目内自编题。真实模型凭证只放运行环境，禁止写进报告。基线保存在 docs/experiments/generation-before.json。前后评分仅看直接答案、引用 ID 和调用成本。步骤质量和语义正确性需另行人工审核。

```powershell
& $py scripts/benchmark_generation.py --allow-provider --output data/answers.json
& $py scripts/compare_generation.py docs/experiments/generation-before.json data/answers.json data/answer-diff.json --rates samples/evaluation/core/rates.json
& $py scripts/probe_ai_core.py --allow-provider --output data/variant.json
```

简单题与复杂题可通过 PASSAI_SIMPLE_MODEL、PASSAI_COMPLEX_MODEL 指定，复核使用 PASSAI_REVIEW_MODEL，未填时继承主模型。复核是单独请求。需要模型多样性时显式指定不同审核模型。临时网络或服务错误可在同一已授权端点使用 PASSAI_FALLBACK_MODEL，图片请求禁止盲目切换。不对鉴权、余额和证据缺失做空重试。原始题型、条件、难度、引用和修订均需匹配，自动修复后重新校验。生成与复核分别限 1、3 次，修复和降级共用 1 次额外预算。以 job 和调用记录做并发扣减，另有课程和账号的每日限额。修改缓存版本可使旧请求失效，默认有效期 168 小时。价格配置按每百万 Token 的输入未命中、命中、输出排列，未配置的外部用量成本保持空值。

`GET /api/v1/courses/{course_id}/generation-metrics` 返回生成任务结果、失败分类、阶段分位延迟及已追踪成功任务的估算成本。旧任务可能没有 trace。课程 jobs 响应不包含原始租约、内部检查点和失败答案草稿。审核失败不会发布新题，变式默认仍需人工确认。

## Compose 验证

复制 .env.production.example 为独立的测试环境文件，设置随机 URL 安全数据库密码、PASSAI_RUNTIME_ENV 指向该文件、独立镜像标签、回环 HTTP 与数据库端口。HTTP 本地测试使用 PASSAI_COOKIE_SECURE=false，正式 HTTPS 保持 true。不要让验证栈复用业务数据卷。示例使用 .env.smoke、PASSAI_RUNTIME_ENV=.env.smoke、PASSAI_HTTP_PORT=58770、PASSAI_POSTGRES_PORT=57433。已下载本地权重时使用下面的只读覆盖文件，无权重时去掉第二个 -f，model-init 将尝试按固定版本下载 BGE。

```powershell
docker compose --env-file .env.smoke -p passai-smoke -f compose.production.yaml -f compose.local-models.yaml up -d --build --wait
& $py scripts/smoke_ai_core.py --url http://127.0.0.1:58770 --output data/docker.json
```

示例端口 58770 须和测试配置一致。生产镜像默认不装 PyTorch。容器启用精排需配置 PASSAI_WITH_RERANKER=1，重新构建，并将本地模型路径映射到 /app/data/models 下。Docker Hub 无法访问时，可用 Dockerfile 的 NODE_IMAGE 和 PYTHON_IMAGE 构建参数，分别设为 public.ecr.aws/docker/library/node:22-bookworm-slim 和 public.ecr.aws/docker/library/python:3.12-slim-bookworm，再让 Compose 用同一镜像标签执行 --no-build。
