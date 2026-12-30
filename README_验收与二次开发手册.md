# MyRemoteHub v2.0 · 验收与二次开发手册

**本地根目录**：`E:\codex\远程控制`（所有程序、APK、脚本、配置均集中在此，C 盘仅写入必要的注册表项与系统服务记录）

## 一、 目录结构与二次开发扩展点

- `my_remote_hub.py`：主图形界面（向日葵风格深色 4 标签页，纯 Python 3 标准库 `tkinter`）
- `core/config.py`：配置管理与版本迁移（`config.json` 自动生成与读写）
- `core/transport.py`：**穿透层抽象接口 (`TransportProvider`)**
  - 内置 `EasyTierProvider`（默认，不接管默认出口路由/DNS，与 FlClash / Clash Verge 零冲突）
  - 内置 `TailscaleProvider`（强制 `--accept-dns=false --accept-routes=false`，不干扰代理软件）
  - **二次开发**：继承 `TransportProvider` 并注册到 `TRANSPORT_REGISTRY` 即可接入新穿透协议
- `core/remote_engine.py`：**远控引擎抽象接口 (`RemoteEngine`)**
  - 内置 `RustDeskEngine`（Direct IP 多开控制、文件传输、服务状态探测）
  - **二次开发**：继承 `RemoteEngine` 并注册到 `ENGINE_REGISTRY` 即可接入 Sunshine/Moonlight 或 scrcpy
- `core/render_guard.py`：**渲染与双显卡守卫 (`RenderGuard`)**
  - 自动探测双显卡（`Intel UHD Graphics 770` + `NVIDIA GeForce RTX 5060 Ti`）
  - 将 `RustDesk`、`SolidWorks`、`FlClash`、`Clash Verge` 统一绑定至高性能独显 (`HKCU\Software\Microsoft\DirectX\UserGpuPreferences`)，根治跨 GPU 采集黑屏/白屏
  - 提供实时桌面渲染像素采样验证
- `core/plugin_api.py`：**本地 HTTP JSON 扩展 API（`127.0.0.1:17890`）**
  - `GET /api/status`：获取穿透状态、虚拟 IP、RustDesk 服务状态
  - `GET /api/devices`：获取全部设备清单
  - `GET /api/render/diagnose`：触发 SolidWorks/FlClash 双显卡与画面体检
  - `POST /api/connect`：JSON `{"ip":"10.144.144.20","port":21118,"mode":"desktop"}` 远程拉起连接
- `bin/`：已下载就绪的 `easytier-core.exe` (v2.7.2) + `wintun.dll` + `rustdesk-1.5.5-x86_64.exe`
- `android_apks/`：已下载就绪的 `EasyTier-v2.7.2-arm64.apk` + `RustDesk-1.5.5-aarch64.apk`
- `scripts/setup_admin_all.ps1`：一键管理员注册 RustDesk 系统服务（不占 C 盘）+ 仅放行虚拟网段防火墙
- `scripts/clash_bypass_rules.yaml`：FlClash / Clash Verge 零冲突直连分流规则

## 二、 验收步骤（3 分钟完成）

1. **双击桌面「专属远控中心」快捷方式**打开软件。
2. 切到 **「🎨 SolidWorks/FlClash 渲染修复」** 标签页：
   - 点击 **「🛡️ 3. 管理员安装 RustDesk 服务 + 防火墙」**（点一次 UAC 允许），将 `E:\codex\远程控制\bin\rustdesk-1.5.5-x86_64.exe` 注册为系统服务并放行私有虚拟网段。
   - 打开 `E:\codex\远程控制\bin\rustdesk-1.5.5-x86_64.exe` -> 设置 -> 安全 -> 勾选 **「启用直接 IP 访问」** 并设好固定密码。
3. 切到 **「🌐 0服务器组网与代理共存」** 标签页：
   - 点击 **「📋 复制 FlClash/ClashVerge 零冲突分流规则」** 粘贴到代理软件覆写配置中。
   - 点击右上角 **「启动穿透」**（若提示需管理员创建虚拟网卡，右键桌面快捷方式“以管理员身份运行”）。
4. 切到 **「📱 安卓配对与二次开发API」** 标签页：
   - 点击 **「📂 打开本地 APK 文件夹」**，把两个 APK 发到安卓手机安装。
   - 点击 **「📋 复制安卓配对卡片」** 发到手机照填，即可手机 <-> 电脑双向满速互控！
