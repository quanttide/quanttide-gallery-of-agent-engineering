# WorkBuddy CLI 接入

## 目标

在本机用命令行调用腾讯 WorkBuddy 的模型服务，凭据与桌面端隔离，登录一次后长期可用。

## 做法

1. 安装：`npm i -g workbuddy-cli`。包名是 `workbuddy-cli`，命令为 `wb` 与 `workbuddy`；`workbuddy` 这个名字在 npm 上是空的，别装错。
2. 登录，三种方式择一。有图形界面直接 `wb login`，浏览器完成授权后命令行进程自己收尾；远程或无头环境用 `wb login --no-browser`，它打印一条授权 URL，在任意能开浏览器的机器上登录即可；也可以 `wb login --api-key`，从 `WORKBUDDY_API_KEY` 或隐藏提示里取用户中心生成的密钥。
3. 验证：`wb status` 看登录态与 token 到期时间，`wb -p "reply with exactly: ok"` 确认对话通路。

## 凭据与运行形态

CLI 独立登录把凭据放在 `~/.workbuddy-cli/auth.json`（0600），与桌面端的 `~/.workbuddy/` 完全分离，互不覆盖。

未登录时还有一条回退路：桌面端在运行时会在 `~/.workbuddy/wbipc/endpoint.json` 暴露本地套接字，CLI 经 HMAC 握手借用桌面端会话。本机桌面端进程在跑但没有这个文件，所以只走独立登录。

## 命令要点

- `wb models` 从服务端拉可用模型清单，`--static` 只看内置表，`--all` 带上图像等专用模型。
- `wb usage` 查积分与签到状态，`wb checkin` 领当日签到积分。
- `wb -c` 续当前目录最近的会话，`wb resume <id>` 按 id 恢复，`wb sessions` 列出已存会话。
- `wb acp` 在标准输入输出上说 Agent Client Protocol，供 T3 Code 一类编辑器把 CLI 当子进程代理调用。

## 验收

- `wb status` 显示已登录、账号、登录方式与 token 到期时间。
- `wb -p` 返回模型回复。
- `wb usage` 显示剩余积分。

## 实况

登录后 `wb models` 从服务端配置拉到 18 个模型，含 Hy4 系列、GLM-5.3 与 5.4、DeepSeek-V4.1-Flash、MiniMax-M4、Qwen、Kimi 等，默认模型为 `deepseek-v3-2-volc`；`wb usage` 显示体验版基础积分与奖励积分各 500，合计 1000。浏览器授权拿到的 token 有效期约一个月。

## 坑

- `pkill -f "wb login"` 会把命令行里含这串字符的父 shell 一起杀掉，停后台登录进程要用更窄的匹配（如 `pkill -f "bin/wb login"`）。
- 登录 URL 带 `state` 参数，超时即失效，重新执行 `wb login --no-browser` 会生成新的。
