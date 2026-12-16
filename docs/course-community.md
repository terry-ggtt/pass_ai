# 高校课程社区与资料评价

## 入口与使用

进入“高校与共享资料库”，默认显示“发现课程”。主导航收敛为“发现课程 / 已加入课程 / 我的共享”；高校认证位于顶部学校栏，未认证时显示下一步引导。按名称、编号、教师或专业搜索课程，核对教师和学期后加入，直接进入课程资料。每门课程内提供“课程资料 / 考试经验 / 考点与知识库”，知识库默认锁定当前课程，仍可显式比较其他已加入的教学班。课程边界继续使用 SharedCourse ID（高校、课程编号、专业、教师、学期）；不会把同名但未明确关联的教学班合并。

社区支持考试经验、资料推荐、普通讨论，发布/编辑/删除自己的帖子，分页评论、回复、修改/删除自己的评论，点赞/取消点赞，关联本课程审核资料，最新/热门排序。删除帖子同时清空回复内容和点赞；单独删除评论保留空占位以保存子回复关系。普通用户不能读取其他学校社区，管理员通过独立举报队列处理内容。

资料页支持关键词、类型、五种排序、三档评价、解析预览、原件下载和“加入我的备考资料”。用户显式选择目标私人课程；加入操作具有幂等性，保留原 FileBlob，复制的仅是用于现有题目/索引流程的元数据。

## 评价与推荐

拉=0、普通=1、夯=2。material_ratings 的唯一键为 (document_id, revision, user_id)，不以可重新发布的 grant_id 去重。PostgreSQL ON CONFLICT 更新当前评价；统计从有效行聚合，不通过累加计数器实现。上传者的评价可保存但不计入分布和排序。不同原件版本不混用评价。

平滑评分 `(评分总和 + prior_weight × prior_mean) / (评价数 + prior_weight)`，默认先验权重 5、均值 1。先按高校认证、成员资格、当前授权、审核版本过滤；当前页面进一步限定课程。综合推荐依次计算教师/目标学期/考试类型匹配、来源可信度、平滑评分和上传时效。来源权重：教师 1、学生整理 0.7、未知 0.3、AI 推断 0.1。时效项 `1 / (1 + 上传天数/180)`。匹配是准确匹配，不自动推断教师、专业或同名课程相同。

可通过 PASSAI_MATERIAL_RATING_PRIOR_WEIGHT、PASSAI_MATERIAL_RATING_PRIOR_MEAN、PASSAI_MATERIAL_MATCH_WEIGHT（10）、PASSAI_MATERIAL_TRUST_WEIGHT（2）、PASSAI_MATERIAL_RATING_WEIGHT（2）、PASSAI_MATERIAL_RECENCY_WEIGHT（1）调整。全部候选排序后再分页，避免只重排最近上传的前一百条。最高评价使用平滑评分；最多使用复用已有按人/原件/UTC 日期去重的 MaterialUse，不是浏览次数。

## REST API

| 接口 | 作用 |
| --- | --- |
| GET/POST /api/v1/shared-courses/{id}/posts | 列表（latest/hot、offset、limit）/发布 |
| GET/PUT/DELETE /api/v1/community/posts/{id} | 详情（评论 offset）/编辑/删除 |
| POST /api/v1/community/posts/{id}/replies | 评论或回复，parent_id 可选 |
| PUT/DELETE /api/v1/community/replies/{id} | 修改/删除自己评论 |
| PUT/DELETE /api/v1/community/posts/{id}/like | 幂等点赞/取消 |
| PUT /api/v1/shared-materials/{id}/rating | value 为 0/1/2，修改本人评价 |
| GET /api/v1/shared-materials | 增加 sort、teacher、target_semester、exam_type、offset |
| POST /api/v1/shared-materials/{id}/reference | course_id 指定私人目标项目 |
| GET /api/v1/courses/{id}/material-references | 只返回本人引用 ID 和当前授权状态 |
| POST /api/v1/community/reports | target_type、target_id、reason |
| GET /api/v1/moderation/community-reports | 管理员待处理队列 |
| POST /api/v1/moderation/community-reports/{id} | action=remove/dismiss，note 必填 |

## 引用权限与当前限制

API 的 course_owned 和后台任务的读取/发布检查都会重新检查所有引用的当前授权与版本。取消共享、删除原件、原件版本改变、读者/上传者认证失效、退出课程都会使引用失效。引用不能再次共享，避免绕过原作者撤销权限。生成、分析、答案读取等继续使用已有流程，不额外引入向量社区或模型推荐。

当前采用保守的项目级关闭策略：任意引用失效后，该备考项目的数据与衍生结果整体暂停访问。尚未实现只屏蔽受影响题目、自动移除引用并重建依赖链的恢复界面。用户仍可以从首页删除整个私人项目；删除只清理其私人投影，不删除其他上传记录。授权失效不会撤销用户此前已下载到自己设备的文件。

其他边界：当前课程沿用教师/学期教学班边界；最近学期排序在单一教学班里可能相同。社区热门为现存点赞数加未删除评论数，没有时间衰减。资料排序当前读取授权候选并聚合，适合初期数据量，不声称支持大规模检索。举报是人工处理，没有自动风控。推荐帖关联选择器显示本课程前一百条可见资料。

## 数据库与部署

迁移 96d0697ec7b2（上游 d73a091b6240）新增 community_posts、community_replies、community_likes、community_reports、material_ratings、material_references 六张表，包含外键、索引、点赞/评价唯一约束。无原有表删改。升级执行 `python -m alembic upgrade head`；降级会删除新增业务数据，应先备份。

数据库迁移前已保存本地备份 data/before-community-20261104.dump；回退镜像 passai:before-community-20261104。当前以已有运行时镜像增量打包代码和前端部署；未变更第三方运行时依赖。

## 验证

backend/tests/test_community.py 使用真实 PostgreSQL、Redis、认证与审核流程，三名学生、两所虚构高校、多门课程，验证跨校/跨课程权限、所有权、并发重复评价、修改统计、自评排除、共享撤销、引用 FileBlob 复用及衍生访问关闭。现有校园与共享知识库回归同时运行。frontend/tests/community.spec.ts 使用独立浏览器会话验证发帖、评论回复、点赞、举报处理、删除及移动端布局。

时效参数也可通过 PASSAI_MATERIAL_RECENCY_DAYS 调整；来源系数由 PASSAI_MATERIAL_PROVENANCE_SCORES JSON 映射配置。最新上传与时效按原始上传时间计算，重新发布不会刷新资料年龄。

## 2026-11-04 交付验收结果

- 开发库、本地部署库均已执行新增迁移，部署库版本为 96d0697ec7b2。
- 社区/校园/共享知识库专项：12 passed；进一步扩展的社区测试（资料关联、管理员移除、真实索引与私人分析）单独复验通过。
- 前端 TypeScript 与生产构建通过。部署浏览器验证资料评价修改、预览、加入项目，以及双用户帖子/评论/回复/点赞/举报/删除，手机截图无横向溢出。
- 扩大后端回归（排除 cost_and_recovery 模块）：174 passed、1 failed。失败是 test_extraction_recovery.py 中期待每日调用配额拦截的旧断言。最初全量尝试还在 test_cost_and_recovery.py 的 token_reservation 额度断言处失败（43 passed 后停止）。现有代码已取消配额，但这些测试仍期待拦截；本次未修改额度功能，也没有将全量回归记为通过。
- 文档链接/代码围栏/函数文档审计通过。API readiness 数据库、队列、检索均正常；保留数据库备份和回退镜像。
- 尚未实现：失效引用的单题级依赖清理与自动恢复、跨教学班自动合并社区、复杂风控/私信/实时聊天/推荐模型。后四项不属于本次承诺范围；失效引用的项目级关闭为本次明确的使用限制。


## 2026-11-07 资料库体验重构

- 参考 Studocu 的学校—课程—资料路径与 Notion 的筛选组织方式，沿用 PassAI 原有绿色视觉。
- 课程以卡片展示名称、编号、专业、教师和学期；创建入口按需展开。退出、私人课程关联归入课程管理。
- 资料搜索有 250ms 输入等待，类型改为快捷筛选，排序留在搜索旁；预览与加入备考为主要动作，评价默认收起。加载、空结果和错误分别呈现，刷新评价时保留展开状态。
- 共享按选择文件、设置范围与来源、提交审核组织；新上传默认折叠。未勾选传播授权或未关联课程时不能提交课程共享。后端仍独立校验认证、成员与授权。
- 课程目录接口仍最多返回最近100门；搜索在已加载列表内进行，达到100门时提示范围。完整目录服务端分页和教师/专业检索是后续扩展，不声称已实现全校检索。
- 本次不迁移数据库、不改变资料权限、不调用真实模型。页面回归使用隔离接口数据；社区联调使用独立自编测试账户，不能当作真实学校认证或真实资料质量评测。

设计参考：[Studocu 资料查找](https://help.studocu.com/hc/en-us/articles/360054732371-How-do-I-find-documents-on-Studocu)、[Notion 筛选与视图](https://www.notion.com/help/views-filters-and-sorts)。

## 2026-11-10 第一期功能更新

- 课程目录支持服务端 q/semester/joined_only/offset/limit；名称别名、编号、教师、专业检索覆盖完整本校目录，旧客户端仍接收数组，默认最多100条。新页面每页25条，额外读取1条判断下一页，切换个人已加入范围重置分页。创建课程输入名称后显示至多5个相似课程，必须核对教师/专业/学期并明确加入，不自动合并。
- 资料卡显示教师、年份、页数、完整性声明、参考答案存在标记、修订及来源/授权说明。答案标记仅表示存在参考答案，审核不保证数学正确；未检测到时显示“答案情况未确认”。
- 失效引用采用原件恢复方案：在私人课程显示恢复入口，经本人明确点击，新建独立课程并仅复用自有上传的 FileBlob，本地重新解析。共享投影、原解析文本、题目、AI解答、考试和历史任务均不复制；原项目继续保留并执行原有阻断规则。不自动恢复已撤回权限、不自动调用外部模型。恢复按原课程使用稳定目标ID并在课程锁内去重，多次请求返回同一个新课程；恢复课程删除后返回冲突，不悄悄再建。仅有共享资料的项目恢复为空课程；缺失原件和旧无FileBlob记录不复制。
- API: POST /api/v1/courses/{id}/recover-owned-originals；所有权/CSRF和至少一个当前失效引用是前提。无迁移。尚未实现同一项目内按题依赖隔离，也未实现后续答疑采纳、通知和FAQ。
