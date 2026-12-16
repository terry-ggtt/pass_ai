# PassAI · 智能备考与高校课程资料库

## AI 核心升级

[技术报告与对照实验](docs/ai-core-report.md) · [启动、评测和部署](docs/ai-core-runbook.md) · [检索结构图](docs/architecture/retrieval.svg) · [生成结构图](docs/architecture/workflow.svg)

- 私有课程和已授权共享资料支持 dense、bm25、hybrid 和 hybrid_rerank。默认 bm25 + fixed。结构化父子切分通过 PASSAI_CHUNK_STRATEGY=structured 开启，变更策略后重建向量。
- 24 个待审核开发问题上，原 Dense 的页级 Recall@3 为 89.58%，BM25 为 97.92%。8 个留出问题上，结构化混合检索命中了全部标注页。小样本结果仅用于当前选型。
- LangGraph 按任务选择本地验算、模型生成、盲解和独立复核。失败原因、检查点、耗时及用量在当前课程内留存，变式仍需用户确认。
- 升级 API 和 Worker 前先备份，执行 python scripts/bootstrap.py 完成迁移。现有 ready 文档回填已索引修订。可选本地精排依赖位于 backend/requirements-rerank.txt。

已配置本地 BGE 和独立开发数据库时，在 PowerShell 中运行以下命令即可复现示例。

```powershell
$env:PYTHONPATH = 'backend'
$py = '.\.venv\Scripts\python.exe'
docker compose up -d --wait
& $py scripts/bootstrap.py
& $py scripts/evaluate_retrieval.py --dataset samples/evaluation/core/demo.json --status synthetic --plans baseline sparse A structured --output data/demo.json
```

## 既有功能记录

2026-11-08 [原题配图与带图生题](docs/question-figures.md)：PDF/图片原件裁剪与框选校对，题干/共享材料/图片选项展示；点线几何、多项式曲线、柱状图按规格绘制，解题与审核读取真实图像；缺图、过期与越权拦截。已同步本机 API/Worker，无数据库迁移；补充横版分栏与电路图恢复，零题结果不再误报成功。

2026-11-07 [全站学习体验优化](docs/product-experience.md)：统一分组导航、继续学习、真实资料准备引导、课程/资料/错题搜索、简化创建、模拟考试续答与手机布局。

当前学生端（2026-11-04）：课程资料 → 考试速通 → 错题库 / 考试模拟。独立考点分析、题库页面已移除；支持速通手动收藏、按选定原卷及卷别生成同结构新试卷、断点继续、开始后计时。详见 [错题库与同结构新卷](docs/paper-simulation-and-mistakes.md)。

[跨课程备考单元与综合题](docs/study-unit-organization.md)：默认按单元归并展示，保留细分考点与原题；支持常考任务、真实小问主次关系、去重共同覆盖分值和可撤销归并，不新增模型调用。升级需执行 Alembic 新迁移。

[变式题生成 v5](docs/variant-generation-v5.md)：生成前构建结构化规格，默认基础巩固；按模式查重，有限数学范围独立验算；未验算结果保持待核对，可编辑/确认/丢弃，支持按课程查看质量指标。安装需同时使用基础锁与数学依赖锁。

[考试速通生命周期修正](docs/sprint-lifecycle-fix.md)：返回直接显示已保存方案；预设先调整再确认；异步结果自动同步；区分可用历史卷/年份与完整计分卷；自测创建即进入，重复请求继续原考试。

[生成可靠性与原件核验](docs/generation-robustness.md)：区分上游 503 与额度错误、选择题唯一选项映射、完整推导展示、关键数据与方法共同变化；对实际 PDF 错识别矩阵定向修正，保留历史并停用错误来源变式。

[变式方法多样性](docs/variant-method-diversity.md)：移除速通底部渐进生成入口；单题每轮生成避开同源历史变式，拒绝仅换数字，要求改变设问或推理路径；历史相同结果合并展示。解题顺序公式统一渲染，无需重生成答案。

[变式练习修正](docs/variant-practice-fix.md)：已有题库筛选与新出题设置分开；速通独立选择题型/难度；允许有实质变化的同题型练习，质量失败重试带原因重新出题，网络中断保留已验证草稿。

修复 [证明题答案边界](docs/proof-answer-boundaries.md)：避免把“证明：待证结论”及页眉装订信息当成原答案；既有污染字段可定向清理，保留原题和有效解答。生成上下文、缓存策略和输出检查同步更新。

考试速通榜单新增“按题型分类 · 解题示例”：按当前课程已验证原题分组，优先展示已有解答与已保存得分要点，附通用答题方法；无解答时按需生成，不打开即批量调用模型。资料校对弹窗顶部固定，滚动仍可关闭。

2026-11-03 界面精简：移除独立“复习计划”和“学习画像与自适应”页面、侧栏入口及计划弹窗；首页“开始练习”进入题库。考试速通内的冲刺安排保留，历史学习记录不删除。

当前本机运行配置按用户要求临时关闭应用内每日次数和token上限：`PASSAI_AI_BUDGET_ENABLED=false`。用量照常记录；恢复为`true`并重启API/Worker即可重新执行原预算。供应商余额与402暂停机制不受影响。示例配置默认保持开启。

新增 [独立年份提取](docs/exam-year-extraction.md)：文件名、全文和PDF边缘日期独立判别；缺失时有界本地OCR，不重提取整卷、不调用模型。区分学年、考试日期与入学年级，回测资料清单可查看来源与冲突，已有文件可单独补处理。

最新 [成本与可靠性修复](docs/cost-control-and-recovery.md)：默认停止全课程自动付费解答，按需单题生成、token预算和402余额熔断；回测支持已校验部分题目并明确日期/完整分值限制；一次自动恢复后跳过无法恢复片段，补齐小问与引用公式。实际Docker运行库和本机开发库独立，勿混淆诊断数据。

面向中国大学生：课程 → 文件上传/OCR → 试题与知识点 → 可解释考点分析 → 答案与变式题 → 模拟考试 → 错题与计划。

**当前 V1.0**：统一学生使用入口，新增首次引导、我的课程卡片、自编示例课程、真实上传进度、个人中心与外部 AI 授权；保留个人备考、高校审核共享、共享知识库及可解释分析。已完成完整容器启动、真实文件/向量/考试验证、停写备份与空环境恢复。

[完整交付报告](docs/v1-delivery-report.md) · [架构图](docs/architecture-v1.md) · [学生使用流程](docs/core-flows-v1.md) · [部署与恢复](docs/deployment-v1.md) · [测试报告](docs/v1-test-report.md) · [实际 API](docs/api-design.md)

## 开始使用

打开平台后，先选择“用示例课程体验”，或创建自己的课程并上传资料。示例有三份自编试卷、一份 PPT 和重点说明，非真实历年考题。开启本人 AI 授权后，可用试题自动整理、匹配上传答案，缺答题自动生成解题步骤，无需逐题确认；点击生成计划时再填写考试日期。

上传资料默认“自动分类”，可混合批量上传；系统结合文件名、格式和解析正文在本地分类，依据可在预览中查看，仍可人工修正。新课程按中国时区自动填写当前学期，已有学期不被覆盖。课程名支持“计网”“高数”等简称补全，已认证用户可查看本校共享课程候选的编号、专业、教师和学期；加入与关联仍需本人明确操作。详见 [自动整理说明](docs/automatic-intake.md)。

外部 AI 处理默认需要本人明确授权，可在资料页或个人中心开关。未开启也能管理资料、使用已确认题库和客观评分；平台还需配置有效模型服务，才能生成新题或进行主观辅助评分。身份图片不会发送给模型。已有 V0.3 用户升级后也需明确选择授权。

大文件采用按题号、跨页分段提取，保存断点并逐段轮转；失败重试复用已完成片段。空响应和截断不成为成功缓存。原文恢复失败的候选单独保留，不阻塞其他可用题；可单独授权试卷图像回读，旧文本授权不会扩展为图像授权。批量上传具有账号队列、并发及调用次数上限，见 [大文件与批量恢复说明](docs/extraction-recovery.md)。

最新 [自动整理、答案匹配与解题说明](docs/automatic-preparation.md)：支持混合卷/独立答案逐题关联，未知分值保持为空，AI 解答直接展示并标明来源；侧栏与我的课程可删除课程。自动处理不会猜造原文缺失的历史题目。

数学资料增量修复：双栏 A/B 卷按版面读取，题后与跨页原答案优先关联，题目和答案的来源错误分别处理；公式统一排版，解答不再被变式难度标签误拒绝，审核超时可复用有效草稿。旧资料点击“重新识别原件”后使用新流程，不自动覆盖已有结果。见 [设计与真实资料验收](docs/math-material-fix.md)。

若升级后仍看到 `$...$` 原文且选择题没有选项，请先 `Ctrl+Shift+R` 强制刷新页面；这通常是仍在运行旧页面。HTML 入口现禁止缓存，新页面会在后续版本更新时提示保存输入并刷新，不自动打断作答。已有选项无需再次提取即可显示。

生成解答/变式题现在在原题处展示提交、排队、生成和校验进度，处理期间禁止重复提交；成功的新题直接展开在原题下方，失败显示原因并提供重试。成绩页的评分点与理由也统一渲染公式，历史成绩不需重考。见 [生成反馈与成绩展示](docs/generation-feedback.md)。

课程资料新增：答案片段与当前课程风格参考、相邻原文自动补全、同修订重复提取跳过、资料清单删除，以及与正式历史统计分开展示的现有资料试算。说明及公式见 [课程资料体验](docs/course-material-experience.md)。

新增 [考试速通](docs/exam-sprint.md)：按剩余时间、目标与基础生成考试价值榜、学习收益榜和冲刺计划；支持来源、典型原题、5道渐进变式、核心/S级自测及年份回测。学习成本为估算，历史分值覆盖不等于得分，不能保证及格。升级需迁移新增私有 `sprint_reports` 表。

速通页面现分为榜单、专项练习、计划、回测四个视图；点击考点直接练对应原题，依据单独弹窗。已移除每日复习时间输入，设置默认收起，题目及计划分页展示，旧计划和后台任务保留。

## 完整 Docker 部署

```powershell
Copy-Item .env.production.example .env.production
# 本机编辑：替换随机 POSTGRES_PASSWORD；本地 HTTP 使用 COOKIE_SECURE=false。
# 公网使用自己的域名/HTTPS、COOKIE_SECURE=true、SMTP 和真实审核员。
docker compose --env-file .env.production -f compose.production.yaml build
docker compose --env-file .env.production -f compose.production.yaml up -d
```

应用镜像会构建 React 并由 FastAPI 同源提供，自动先迁移/补齐学校元数据、初始化本地模型，再启动 API/Worker。默认只开放本机 8000，不暴露数据库端口。详见 [TLS、网络受限构建、备份与空目标恢复](docs/deployment-v1.md)。Docker Hub 当前网络受限时，可使用文档中已验证的官方 ECR 镜像构建参数。

## 本轮实测

完整 Linux 容器环境走通真实文件/BGE检索、客观考试、错题和计划；恢复后原件摘要与已完成计划保留，旧登录会话失效。另有一次自编资料的真实外部变式生成成功，题目仍需用户确认。结果及性能规模限制见 [交付报告](docs/v1-delivery-report.md)。当前未配置公网 DNS/证书或真实学校 SMTP，也没有把自编评测当作专家金标。

## 历史能力与兼容说明

## V0.3 使用

最近交互调整：资料清单支持“全部提取”、行内红色失败原因与重试；概览任务显示文件名和中文结果。课程表单支持高校搜索选择、学期下拉；考试日期在生成复习计划时填写。详见 [交互调整说明](docs/document-experience-update.md)。

先升级数据库并重启 API/Worker，启动命令见下文。共享页面新增“课程共享知识库”；私人课程新增“学习画像与自适应”。审核通过自动增量索引，同卷多次上传只增加来源，不增加考频；撤销后旧索引也不能返回内容。

离线评测：设置 `PYTHONPATH=backend` 后运行 `.venv\Scripts\python.exe scripts/evaluate.py`，输出 `docs/v0.3-evaluation-report.json`。当前为自编小样本解析/规则基线，未获得独立教师签署，不代表线上 LLM 的真实课程效果。

## V0.2 使用与管理员

升级后重启 API/Worker。网页侧栏新增“高校与共享资料库”：绑定高校 → 校园邮箱验证或提交证件 → 加入/创建校园课程 → 关联私人课程 → 按范围上传或开启共享 → 审核 → 成员预览/下载 → 作者随时撤销。

高校和可信邮箱域名由管理员依据可靠资料维护，不从学校名称或主页猜测。没有默认管理员；先注册审核员账户，再由本机部署者执行：

```powershell
$env:PYTHONPATH='backend'
& .\.venv\Scripts\python.exe scripts/campus_admin.py grant --email '已注册的审核员邮箱'
```

刷新页面后进入“审核工作台”。不能审核自己的凭证或资料。SMTP 当前未配置实际邮件服务商；人工审核可以使用，校园邮箱自动投递需补齐 `.env.example` 中 SMTP 参数和有依据的学校域名。真实本地 SMTP 链路已测试，但不冒充已经核验真实学校或学生。凭证图片审核后删除，默认未处理 72 小时到期；Worker 必须持续运行清理。详见 [配置、隐私及已知限制](docs/v0.2-campus-sharing.md)。

## 本地启动（Windows PowerShell）

需要 Python 3.12、Node.js 20+、Docker Desktop。命令在仓库根目录执行；当前机器已建立 `.venv` 并启动三个数据服务。

```powershell
# 新机器：用 Python 3.12 建环境；已有 .venv 则跳过
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock.txt -r backend/requirements-math.lock.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up -d
& .\.venv\Scripts\python.exe scripts/bootstrap.py
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build

# 终端一：后端 + 构建后的前端
$env:PYTHONPATH='backend'
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 终端二：异步 Worker（同一仓库目录）
$env:PYTHONPATH='backend'
& .\.venv\Scripts\python.exe -m app.jobs
```

打开 [本地平台](http://127.0.0.1:8000)，注册自己的账户。API 文档：[Swagger](http://127.0.0.1:8000/api/docs)。前端开发可另运行 `npm.cmd --prefix frontend run dev`，端口 5173 代理后端。此版本为本地/受控试用部署，未执行公网部署。

## 配置真实 AI

在本机 `.env` 配置，**不要把密钥提交到仓库或粘贴到聊天**。需要同时启用 `PASSAI_AI_CONSENT=true`，明确授权将所选课程片段发送给配置的提供商。模型必须支持 JSON 输出和 Embedding 接口。

```dotenv
PASSAI_AI_CONSENT=true
PASSAI_API_KEY=填写可用密钥
PASSAI_LLM_BASE=https://api.deepseek.com
PASSAI_LLM_MODEL=deepseek-flash
PASSAI_EMBEDDING_PROVIDER=local
PASSAI_EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5
PASSAI_EMBEDDING_DIM=512
```

本地 Embedding 首次下载约 95MB ONNX 权重（`data/models`），其后在本机 CPU 推理，不发送课程文本。也可将 provider 设为 remote，使用 `PASSAI_EMBEDDING_BASE`、`PASSAI_EMBEDDING_API_KEY` 单独配置远程向量服务；不填时沿用语言模型端点与密钥。DeepSeek 语言接口不能直接当作 Embedding 接口。

若模型下载库长时间无进度，可运行 `& .\.venv\Scripts\python.exe scripts/download_embedding.py`，脚本按固定官方仓库版本下载并验证 ONNX SHA-256；完成后设置 `PASSAI_EMBEDDING_LOCAL_PATH=data/models/bge-small-zh-v1.5`。当前机器已完成此步骤，不必重复下载。

模型适配器还可使用环境中的 `DASHSCOPE_API_KEY` 或 `OPENAI_API_KEY`，前者存在时优先选择 DashScope 默认配置。使用其他兼容服务时显式设置上述全部模型参数，避免环境默认值混用。修改配置后重启 API/Worker。默认每日每课程最多 150 次远程模型请求，失败请求也计额度。模型请求超时 100 秒；失败任务有重试入口。没有远程语言模型时可解析/OCR、人工修正并确认资料；选择本地 Embedding 仍可索引和检索，但不会自动生成知识点、答案或主观评分。

## 试用顺序

1. 建课程，选择课程名称和学校，按需填写专业与教师；学期按当前时间建议。
2. 开启本人 AI 授权并上传资料，等待自动结构化、答案匹配和缺答解题；图像回读需另行授权。
3. 直接查看可用题与解答。精确历史统计需要有依据的年份、完整试卷及去重标识；可选预览/修正入口保留。
4. 计算考点权重，查看分量、覆盖、逐年题型与来源。模型推断不会计为历史考频。
5. 在题库生成三版答案、评分点和同知识点变式题；核对生成题后确认，才能组卷。
6. 选择历史/权重/知识点组卷，保存作答、交卷，查看评分点、错题和复习计划。

DOCX 为逻辑页码（显式分页符），需要精确排版页码请导出 PDF；复杂公式/双栏/OCR 仍可能恢复失败，可上传更清晰的原件。单文件 30MB、300 页，分段提取最多 256 片段；图像回读默认前 6 页。支持 PDF/PPTX/DOCX/PNG/JPEG/WebP，不接收宏文件。默认保持私有；开启高校课程共享必须单独授权并经审核，未开放全平台 public。

## 验证与资料

V0.2 测试依赖还包含真实本地 SMTP 接收器。请在独立测试终端安装 `backend/requirements-dev.lock.txt`，使用隔离数据库/文件目录，不覆盖真实 `.env`：

```powershell
& .\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.lock.txt
# 首次建立即可；已存在时不要删除或重建数据库
 docker compose exec -T postgres createdb -U passai passai_test
$env:PASSAI_DATABASE_URL='postgresql+psycopg://passai:passai_local@127.0.0.1:55432/passai_test?connect_timeout=5'
$env:PASSAI_STORAGE='data/test-files'
$env:PASSAI_IDENTITY_STORAGE='data/test-identity-private'
$env:PASSAI_MAIL_OUTBOX='data/test-mail-private'
$env:PASSAI_AI_CONSENT='false'
& .\.venv\Scripts\python.exe scripts/bootstrap.py
```

以下后端检查在上述终端运行。浏览器验收的 API、Worker 和 npm 终端也设置同一组测试环境变量；测试结束关闭这些终端，再按正常配置启动。不要让测试 Worker 领取正常备考队列。测试学校/凭证都是虚构或合成，审核员角色在测试结束后撤销。

```powershell
& .\.venv\Scripts\python.exe scripts/make_samples.py
& .\.venv\Scripts\python.exe scripts/fetch_real_samples.py
& .\.venv\Scripts\python.exe -m pytest -q
& .\.venv\Scripts\alembic.exe check
& .\.venv\Scripts\python.exe scripts/audit_docs.py
# API/Worker 已启动、已安装 Edge 时：
npm.cmd --prefix frontend run test:e2e
# 有可用密钥、停止其他 Worker 后运行真实 AI 验收：
$env:PYTHONPATH='backend'
$env:PASSAI_AI_CONSENT='true'
& .\.venv\Scripts\python.exe scripts/live_acceptance.py
```

普通集成测试需要真实本地 PG/Redis/Qdrant；运行时暂停其他 Worker，避免测试与 Worker 同时领取验收队列。测试创建隔离的随机账户/课程，不清空已有数据库。[自编中文高数样卷](samples/calculus/README.md)用于可重复测试；[MIT OCW 真课程资料](samples/mit-ocw/README.md)提供来源清单，可用 `python scripts/fetch_real_samples.py` 下载 PDF，仅用于遵守其许可的本地测试，不自动作为产品公共资料。当前安装锁文件来自 Windows Python 3.12；Linux 使用 requirements.txt 解析并验证后另锁。

## 工程与设计

模块化单体：`backend/app`（API/业务、解析、权重、检索、LangGraph、任务），`frontend/src`（React），`backend/migrations`（Alembic）。PG 保存业务与任务，Redis 只作唤醒，Qdrant 保存带课程/修订过滤的向量。无 Celery：首版采用短小的持久任务轮询器，避免维护两套任务状态；LangGraph 仅编排生成/校验/复核。

- [V0.2 高校共享与配置](docs/v0.2-campus-sharing.md) · [V0.2 数据库增量](docs/v0.2-database.md)
- [V0.1 实施与 V0.0 差异](docs/v0.1-implementation.md)
- [API 与实际 OpenAPI](docs/api-design.md)
- [数据库迁移](docs/migrations.md)
- [算法公式](docs/exam-analysis-algorithm.md)
- [原产品领域设计](docs/product-requirements.md) · [原系统设计](docs/system-architecture.md) · [原数据库设计](docs/database-design.md) · [原 AI 设计](docs/ai-workflow.md)

默认数据库口令和非 Secure Cookie 仅适用于本机。公网试用前需要 TLS、独立凭据、Secure Cookie、备份恢复演练及密码找回。高校认证与课程共享已加入；public、社交和资料社区仍未开放。

2026-11-04：单元列表每页6项，点击后进入独立单元详情视图；原题练习单独展示，返回列表保留页码。此为前端导航调整，无API或数据库迁移。

2026-11-04：学生端移除模拟考试、错题复习页面及间接入口（含速通限时自测），停止自动读取exams/wrong-questions。已有考试/错题历史及受所有权保护的后端接口保留。无数据库迁移。

2026-11-04：最近任务摘要统一渲染数学公式，后端80字摘要保留跨边界的完整公式（单公式最多扩展2000字符，过长则在公式前结束）；单元分值覆盖使用统一列宽和数字对齐，手机端另行展示。

## 高校课程社区与资料评价

已认证学生可在“高校与共享资料库 → 课程资料与社区”进入已加入课程，浏览资料、使用夯/普通/拉评价、选择五种排序，并发布考试经验与讨论。支持评论回复、点赞、资料关联和举报处理；共享资料可以引用到自己的备考课程，原文件不重复存储。

新增迁移：`96d0697ec7b2`。接口、排序配置、权限边界与验收见 [课程社区说明](docs/course-community.md)。引用授权失效时，目前会暂停整个目标备考项目的内容访问，尚不支持精细到单题的自动恢复。
