# ZYourRoad OSM DSH Bundle

这是 ZYourRoad 的外部 DeepSeek Harness bundle，不修改 `third_party/deepseek-harness`。

Bundle 通过官方 `@deepseek-ai/dsh-mcp-client` 启动 Python MCP 服务器：

```text
DSH Agent
  → @deepseek-ai/dsh-mcp-client
  → python -m backend.app.mcp_server
  → OSMnx / NetworkX / Datasets
```

模型看到的工具名称带有稳定命名空间：

```text
mcp__zyourroad__geocode_location
mcp__zyourroad__search_tourism_pois
mcp__zyourroad__plan_walking_route
mcp__zyourroad__optimize_itinerary_order
mcp__zyourroad__publish_tourism_itinerary
mcp__zyourroad__prepare_osm_region
```

## 环境变量

- `ZYOURROAD_ROOT`：项目绝对路径；
- `ZYOURROAD_PYTHON`：`zyourroad` Conda 环境的 Python 绝对路径；
- `DEEPSEEK_API_KEY`：只由 DSH 模型适配器读取，不传给 MCP 子进程。

## 通过 Python SDK 使用

后端把本目录的 `cordis.patch.yml` 作为 `DeepSeekHarness(..., patches=(...))`
的启动覆盖层，不需要修改 DSH 源码。

## 安装为持久 Profile Bundle

`cordis.patch.yml` 只声明要加载的组件，不负责安装 npm 依赖。首次运行前，MCP
客户端包必须存在于当前 profile 的 `node_modules`，否则 Agent 只能看到基础
工具，看不到 `mcp__zyourroad__*`。

只安装 MCP 客户端（后端会自动传入本目录的 patch）：

```powershell
$env:DSH_HOME = (Join-Path (Get-Location) ".dsh-home")
dsh plugin --profile sdk-minimal add "@deepseek-ai/dsh-mcp-client@0.2.2-rc.2"
```

或者把 bundle 作为文件依赖安装；`plugins/zyourroad-osm/package.json` 已声明
MCP 客户端依赖：

```powershell
$env:DSH_HOME = (Join-Path (Get-Location) ".dsh-home")
$PluginPath = (Resolve-Path ".\plugins\zyourroad-osm").Path.Replace("\", "/")
dsh plugin --profile sdk-minimal add "file:$PluginPath"
```

macOS / Linux 使用同一个命令，只需把 `DSH_HOME` 换成项目内的 `.dsh-home`，
并确保 `dsh` 指向 SDK 运行时（例如 `.venv` 中的
`deepseek-harness-sdk-runtime-*`）。

## 启动检查

```bash
.venv/bin/python -m backend.app.mcp_server
```

正常启动时进程会等待 stdio 输入，不打印错误。若输出 `SyntaxError` 或
`ModuleNotFoundError`，后端健康检查会返回 `mcp_importable: false`，前端
Agent 也会提示工具链未就绪。

安装完成后重启后端（让 DSH 重新加载 profile），新建会话再提问。已存在的
旧会话不会自动补上 MCP 工具列表。
