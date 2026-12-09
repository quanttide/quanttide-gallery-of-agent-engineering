# MCP 连接器上架 WorkBuddy（量潮课堂全程）

## 目标

把量潮课堂（qtclass）的 MCP 连接器资产包提交到 WorkBuddy 开放平台审核，走通从打包到「审核中」的全过程。

## 前置：包先对齐后端

工具清单必须一一对应 provider 现行路由，未上线的能力不能写进包——本次动手前发现包定稿早于 provider 重写，播放器、排期、任务、完成记录等工具对应的端点已整体下线，先按现行路由（查课程、查班级、看登录人、报名、查我的报名）把 connector-meta、SKILL、README 重写一遍才打包。认证口径同样以代码现状为准：provider 已自带令牌校验（回查身份云 `/userinfo`，撤销/过期/缺失分三个错误码），包里「服务端不校验」的旧论述全部作废。

## 资产包

一个目录，五类文件，打成 zip（≤20MB）：

| 文件 | 内容 |
|:--|:--|
| `connector-meta.json` | 目录元数据：名称、描述、示例、`source`、`auth_mode`、`version` |
| `mcp.json` | 远程 MCP 连接参数（`url` + `type` + `timeout`，凭证走 `${VAR}` 注入） |
| `token-schema.json` | 令牌表单，仅 `auth_mode=token` 时要 |
| `icon.svg` | 图标，文件名固定 icon |
| `skills/<名>/SKILL.md` | 教 Agent 怎么调，可多个子目录 |

`PACKAGING.json` 由官方工具生成，不手写，上传时不用带。字段惯例取自本机市场缓存（632 个已上架连接器目录与 `connectors.json` 逐条对照）：`name`/`description` 是必填基础字段（中文产品默认值填中文），`_zh`/`_en` 是变体，只写变体不算数。

## 接管浏览器

Chrome 151 不允许在默认 profile 上开远程调试（报 `DevTools remote debugging requires a non-default data directory`），而开放平台的登录态在默认 profile 里，解法是搬 profile 不搬登录：

1. 优雅关闭 Chrome（SIGTERM 主进程）；
2. rsync profile 到独立目录，排除 `Cache`、`Code Cache`、`Service Worker` 等缓存，删 `Singleton*` 锁；
3. 副本目录启动：`chrome --user-data-dir=<副本> --remote-debugging-port=9222`；
4. playwright `connect_over_cdp("http://127.0.0.1:9222")` 驱动——登录态随 Cookies 走，同机可解密，无需重新登录。

## 提交流程

入口：开放平台 → 发布管理 → 连接器 → 创建。四步：

1. **配置连接器**：上传 zip，平台自动开包解析并生成连接器 ID。实测三条硬校验：缺 `name`/`description`、缺 `version`（首次发布必填）、`mcp.json` 的 `url` 必须是合法 http(s) 地址——占位符 `https://<待部署主机>/...` 直接判非法，逐条按报错补齐。
2. **连接自测**：token（用户自填凭证）型连接器页面明示「当前连接器无需联通自测」，直接过；只有「服务端认证」型才要走授权跳转。
3. **确认信息**：名称、版本、示例、头像都从包里解析带过来，只补必填的服务类目（1–5 个）。
4. **提交审核**：确认页逐项核对后点提交。

服务类目是**两级级联菜单**：点大类只是展开子菜单，叶子项才是可选值。选「教育服务」会追加必填的资质材料（JPG/PNG、最多 3 张）——没有可传的资质就换类目，最终选「工具 - 预约/报名」，正对连接器的报名行动，无资质要求。

## 工具链：下次直接走

一次性浏览器脚本已固化为同目录 `workbuddy-submit.py`，四条命令对应四件事：

```bash
python workbuddy-submit.py pack <资产包目录> -o /tmp/connector.zip    # 打包 + 前置校验
python workbuddy-submit.py submit --zip /tmp/connector.zip --category 工具 --subcategory 预约/报名
python workbuddy-submit.py status                                     # 列表与审核状态
python workbuddy-submit.py credential --id oc_xxx --token qtpat_xxx   # 填测试 Key；加 --submit 才交
```

- `pack` 把平台三条硬校验前置：`name`/`description`/`version` 齐全、`url` 必须 https 且非占位符、`skills/*/SKILL.md` 在包；README/CHANGELOG 不入包。
- 浏览器前置与「接管浏览器」节相同（CDP 9222 + 已登录）；系统 python 没有 playwright 时，用装了 playwright 的解释器跑。
- `pack` 与 `status` 已实跑验证（status 实测拉到列表页与审核状态）；`submit`/`credential` 的选择器取自本次走通的原样脚本，未做端到端重放——重放会产生真实提审记录，首次复用逐条看输出。
- 测试 Key 在账号中心「访问令牌」签 `qtpat_` 令牌（建议设过期），审完可吊销；凭据只进平台表单，不入仓。

## 结果

- 量潮课堂 v0.1.0 已提交审核，状态「审核中」（平台侧资产 ID 属账号信息，不入仓）；当日提审额度 1/10；
- 审核约 7 个工作日、三道安全扫描；通过后转「待发布」，**再点发布才上架**；
- 上线后任何改动递增 `version` 重新提审。

## 坑

- `pkill -f "/opt/google/chrome/chrome"` 的模式匹配到执行命令的 shell 自身（命令行里含同一串），把自己杀了——匹配串要窄到不落在自己的命令行里。
- 占位符 URL 过不了解析，而 MCP Server 尚不存在：按网关规律填的预定地址能过校验，但端点当前 404，审核与端侧连通都等部署。上传的包与仓内正本必须同一次改齐，别只改一边。
- 类目选择器点大类不落值不是 bug，是没进到叶子层；教育类目会隐性带出资质材料必填项，删该行资质要求才消失。
- 版本号平台必填、发布规则里又归人定：冲突时取组织既有惯例（新包走 0.1.x 预发布段）当场报备，留改版本重提的口子。
- 提交审核不等于上架：审核通过后还有「点发布」这一动作，别把「已提交」当「已上线」汇报。
