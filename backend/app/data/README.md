# 只读高校名称目录

`universities-2026.json` 从教育部 2026 年全国普通高等学校名单附件构建，2952 条，快照截至 2026-06-17。原页面、附件地址和附件 SHA256 在 JSON 顶层。

仅用于私人课程学校名称补全，不生成学校认证、学校邮箱域名、学校 API 或共享权限。不覆盖成人高校、港澳台学校。既有平台高校目录和人工审核流程独立维护。

更新前核对教育部原始附件，下载至本地后执行构建脚本；脚本校验 2026 名单数量和学校标识唯一性，不自动猜测新版本字段。

```powershell
.venv\Scripts\python.exe -m pip install --target data/catalogue-build-tools xlrd==2.0.1
.venv\Scripts\python.exe scripts/build_university_catalogue.py --source data/universities-2026.xls --reader-path data/catalogue-build-tools
```

xlrd 只用于一次性构建，应用运行只需要标准库 JSON。若更新到其他年份，必须同步脚本期望数量、来源说明和测试。
