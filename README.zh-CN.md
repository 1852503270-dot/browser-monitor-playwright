# browser-monitor-playwright

[English](README.md) | 简体中文

**登录态复用 + 定时监控 + 变化告警 + 失败截图** 的浏览器自动化示例项目，基于 Python 3.12 + Playwright。

项目自带一个只用标准库实现的本地演示站点（登录页、会话 cookie、数值会变化的仪表盘），因此**全程离线即可演示**，不依赖任何外部网站、真实账号或密钥。

## 功能一览

| 能力 | 实现位置 | 说明 |
| --- | --- | --- |
| 登录态保存与复用 | `src/browser_monitor/playwright_adapter.py` | 首次访问被跳转到登录页时自动登录，并保存 `storage_state.json`；之后直接复用其中的 cookie，不再重复登录。会话失效时会自动重新登录并覆盖保存。 |
| 定时监控 | `monitor.py`、`src/browser_monitor/runner.py` | 按 `--interval` 轮询指定选择器的文本；`--once` 只检查一次。 |
| 变化告警 | `src/browser_monitor/diff.py`、`artifacts/changes.jsonl` | 文本（归一化空白后）与上次不同即写入一行 JSON：时间、旧值、新值、URL、选择器。 |
| 失败重试与截图 | `src/browser_monitor/runner.py` | 每轮最多重试 `retries` 次（每次重建页面上下文）；仍失败则保存整页截图到 `artifacts/screenshots/` 并写日志。 |
| 离线演示站点 | `demo_site/server.py` | 登录页 `/login`、仪表盘 `/`、变化接口 `/change`、退出 `/logout`。 |

## 3 分钟演示

环境要求：Python 3.11+（CI 使用 3.12）。

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium

# 终端 1：启动本地演示站点（http://127.0.0.1:8765，账号 demo / demo123）
python demo_site/server.py

# 终端 2：每 5 秒轮询仪表盘上的订单数
python monitor.py --interval 5
```

另开一个终端模拟数据变化，观察监控输出：

```bash
curl "http://127.0.0.1:8765/change?to=250"   # 指定新值
curl "http://127.0.0.1:8765/change?by=3"     # 在当前值基础上 +3
curl "http://127.0.0.1:8765/change"           # 默认 +1
```

监控终端会输出类似：

```
2026-12-20 08:00:00 INFO 检测到变化（initial）：None -> '100'
2026-12-20 08:00:10 INFO 检测到变化（change）：'100' -> '250'
```

结果文件（均在 `artifacts/` 下，已被 `.gitignore` 忽略）：

| 文件 | 内容 |
| --- | --- |
| `changes.jsonl` | 每次变化一行：`timestamp`、`event`（`initial`/`change`）、`url`、`selector`、`old_value`、`new_value` |
| `storage_state.json` | Playwright 登录态（cookie 与 localStorage），下次启动直接复用 |
| `state.json` | 上次观测值，用于重启后继续比较 |
| `screenshots/failure-*.png` | 读取失败时的整页截图 |
| `monitor.log` | 运行日志（重试告警、失败原因、截图路径） |

重启 `monitor.py` 时不会再提交登录表单（站点内存中的 `login_count` 不变），说明登录态被复用。

## 命令行参数

```bash
python monitor.py --once                                   # 只检查一次后退出，非 0 表示读取失败
python monitor.py --interval 30                            # 每 30 秒轮询一次
python monitor.py --url http://127.0.0.1:8765/ --selector "#metric-value"
python monitor.py --retries 5                               # 每轮最多重试 5 次
python monitor.py --config config.json                     # 使用自己的配置
python monitor.py --show-browser                           # 显示浏览器窗口
```

| 参数 | 默认值（见 `config.example.json`） | 说明 |
| --- | --- | --- |
| `--config` | `config.example.json` | JSON 配置文件；相对路径按配置文件所在目录解析 |
| `--url` | `http://127.0.0.1:8765/` | 监控的页面地址 |
| `--selector` | `#metric-value` | 要读取文本的 CSS 选择器 |
| `--once` | 关闭 | 只检查一次 |
| `--interval` | `10` 秒 | 轮询间隔 |
| `--retries` | `3` | 每轮读取失败后的最大尝试次数 |
| `--show-browser` | 无头模式 | 显示浏览器窗口 |

## 接入自己的站点

1. 复制配置：`cp config.example.json config.json`（`config.json` 已被 `.gitignore` 忽略，不会被提交）。
2. 修改 `url`、`selector`，以及 `login` 中的账号与字段选择器：

```json
{
  "url": "https://example.com/dashboard",
  "selector": "#price",
  "login": {
    "url_includes": "/signin",
    "username": "your-account",
    "password": "your-password",
    "fields": { "username": "#email", "password": "#password", "submit": "button[type=submit]" }
  }
}
```

3. `login` 设为 `null` 表示页面无需登录。
4. 启动：`python monitor.py --config config.json --interval 60`。

判定规则：打开 `url` 后，如果浏览器地址栏包含 `login.url_includes`，就认为处于登录页并执行登录；登录后仍停留在登录页则按失败处理（重试、截图、写日志）。

`browser` 选项：默认使用 `playwright install chromium` 下载的浏览器；把 `channel` 设为 `"chrome"` 或 `"msedge"` 可改用本机已安装的浏览器，`args` 是传给浏览器的额外启动参数（例如 Linux 容器中可能需要 `["--no-sandbox"]`）。

## 运行测试

```bash
pip install -r requirements.txt
python -m playwright install chromium
python -m pytest -v
```

- 单元测试（diff 逻辑、状态存储、重试与失败截图）使用 fake adapter，不需要浏览器。
- 集成测试会启动本地演示站点并用真实浏览器跑通登录、登录态复用、变化检测与失败截图；浏览器不可用时自动跳过。CI 中设置了 `BROWSER_MONITOR_REQUIRE_BROWSER=1`，此时集成测试不允许被跳过。本机未下载 chromium 但装有 Chrome 时，可用 `BROWSER_MONITOR_TEST_CHANNEL=chrome python -m pytest` 指定使用系统 Chrome。
- 所有测试只访问 `127.0.0.1`，不访问外网。

## 合规声明

本项目仅用于**已获得授权的站点**，例如你自己的系统、客户书面委托的系统，或站点条款明确允许自动化的场景。使用前请确认：

- 你有权登录并自动化访问目标站点，且不违反该站点的服务条款或 `robots` 规则；
- 轮询频率合理，不给目标站点造成额外负担；
- 需要验证码、短信或扫码验证时，由账号持有人手动完成，本项目不提供也不会尝试绕过任何风控；
- 仓库中只包含演示账号（`demo` / `demo123`）。请勿提交真实的 cookie、账号、密码、API 密钥或客户数据；`config.json` 与 `artifacts/` 已被 `.gitignore` 忽略，提交前仍请自行检查。

## 局限

- 只监控**一个 URL 上的一个 CSS 选择器**的文本；不支持多页面、多选择器、数值阈值告警或通知渠道（邮件、Webhook 等）。
- 变化判定是归一化空白后的字符串比较，不理解数值语义。
- 登录流程只支持“用户名 + 密码 + 提交按钮”的表单，并通过 URL 片段判断是否在登录页；验证码、SSO、多步登录需要自行扩展 `PlaywrightAdapter._login`。
- 状态与变更记录保存在本地文件中，没有并发控制，同一配置目录同时只应运行一个监控进程。
- 只使用 chromium；定时能力是进程内的轮询循环，长期运行需自行配合系统计划任务或进程守护工具。

## 目录结构

```
monitor.py                     命令行入口
config.example.json            示例配置（演示账号）
demo_site/server.py            标准库实现的离线演示站点
src/browser_monitor/
  config.py                    配置加载与路径解析
  diff.py                      文本归一化与变化检测
  runner.py                    轮询、重试、截图、记录变化
  playwright_adapter.py        Playwright 适配器（登录态保存与复用）
  storage.py                   state.json 与 JSONL 的读写
tests/                         单元测试 + 本地站点集成测试
```

## License

[MIT](LICENSE)
