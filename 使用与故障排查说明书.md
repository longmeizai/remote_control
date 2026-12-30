# MyRemoteHub v3.1.0 使用与故障排查说明书

> **零自建服务器 · 多设备直连 · 智能镜像补齐 · 蓝牙音频自动跟随 · 托盘静默守护**
>
> - 项目仓库：`https://github.com/longmeizai/remote_control`（公开仓库，`main` 分支）
> - 适用系统：Windows 10 / Windows 11（控制端与被控端通用）+ Android 手机端
> - 设计原则：全部组件与配置收口在自定义安装目录（如 `E:\codex\远程控制` 或 `D:\MyRemoteHub`），C 盘仅保留 0 字节软链接；退出本软件**绝不影响 ToDesk / 向日葵**，亦**不干扰 FlClash / Clash Verge** 代理分流。

---

## 一、整体架构与核心能力

![整体架构与核心能力](docs/images/01_architecture.png)

MyRemoteHub 将内网穿透、远程桌面、虚拟显示器、蓝牙音频跟随与多镜像更新整合在一个轻量级托盘守护中心里：

1. **网络直连层**：默认采用 **Tailscale 安全模式**（`--accept-dns=false --accept-routes=false --unattended`），只分配稳定私网 IP（`100.x.y.z`），不接管系统 DNS 与默认网关，与 FlClash / Clash Verge 完全和平共处；同时保留 **EasyTier v2.7.2** 作为备用 P2P 组网方案。
2. **远控引擎层**：采用 **RustDesk 1.5.5** 开启 IP 直连模式（`direct-server=Y`，TCP 端口 `21118`），无需购买或维护中转服务器；支持统一永久密码（默认 `Long.55555`，可在界面随时修改）。
3. **后台自愈与音频守护层**：
   - **15 秒静默 Watchdog**：自动守护 `C:\Program Files\RustDesk` 软链接、RustDesk 服务、`21118` 监听端口与 Tailscale 连通性（全程 `CREATE_NO_WINDOW`，Win10/Win11 零黑框闪烁）。
   - **v3.1.0 音频跟随守护（`core/audio_follow.py`）**：纯 Python `ctypes` 调用 Windows Core Audio COM（`IMMDeviceEnumerator`）每秒检测默认播放设备；插拔耳机或连接蓝牙耳机（如 M47）时等待 3 秒稳定，自动重连正在进行的 RustDesk 出站会话，让远控声音立刻切入新耳机。
4. **智能镜像与一键升级层**：内置 GitHub 直连 + 4 条国内加速镜像并行测速，缺组件自动下载解压，代码更新自动做 SHA256 增量比对且严格保留 `config.json` 与 `bin/`。

---

## 二、依赖软件总览与自动补齐机制

新电脑无需到处找安装包。启动 `MyRemoteHub` 后，首页 **「🚀 启动引导与依赖管理」** 会自动扫描全部 6 项依赖并测速选择最快的 GitHub 镜像：

| 依赖组件 | 作用说明 | 存放位置 / 检测方式 | 缺失时如何处理 |
| :--- | :--- | :--- | :--- |
| **RustDesk 1.5.5** | 核心远控引擎（直连 `21118` 端口） | `bin\rustdesk\rustdesk.exe` | 点击 **「自动补齐缺失组件」** 自动经最快镜像下载 |
| **Tailscale** | 主力零配置内网穿透（安全模式） | 系统安装（`tailscale.exe`） | 点击 **「安装 Tailscale」** 自动下载官方 MSI/EXE 安装器并启动 |
| **EasyTier v2.7.2** | 备用去中心化 P2P 组网引擎 | `bin\easytier\easytier-core.exe` | 点击 **「自动补齐缺失组件」** 自动下载解压 |
| **Amyuni `usbmmidd_v2`** | 无显示器/息屏防黑屏虚拟显卡驱动 | `bin\usbmmidd_v2\deviceinstaller64.exe` | 点击 **「自动补齐缺失组件」** 自动从官网下载解压 |
| **Android APKs** | 手机端 RustDesk + EasyTier 安装包 | `android_apks\*.apk` | 点击 **「自动补齐缺失组件」** 自动下载，扫码或传手机安装 |
| **Python 3（含 Tk）** | 运行 `my_remote_hub.py` 图形界面与守护 | 系统 `pythonw.exe` / `python.exe` | Windows 微软商店或官网安装 Python 3.10+（勾选 Add to PATH） |

> **自动镜像测速通道（5 路并发择优）**：
> `GitHub 直连`、`https://gh-proxy.com/`、`https://ghproxy.net/`、`https://gh-proxy.org/`、`https://hk.gh-proxy.com/`。每次启动或点击「重新测速镜像」时并行测延迟，后续组件补齐与在线更新自动优先使用最快通道，失败自动顺延回退。

---

## 三、新电脑开箱 3 步配置与日常使用

![新电脑3步配置与托盘守护](docs/images/02_setup_and_tray.png)

### 第 1 步：启动中心并自动补齐依赖
1. 将发布包解压到非系统盘目录（推荐 `D:\MyRemoteHub` 或 `E:\codex\远程控制`）。
2. 双击 **`启动专属远控中心.bat`**（或桌面快捷方式 `MyRemoteHub`）。
3. 进入首页 **「🚀 启动引导与依赖管理」**，查看 6 项依赖状态：
   - 如有缺失项，点击 **「⬇️ 自动补齐缺失组件 (智能镜像)」**，等待进度日志显示全部就绪。
   - 若本机尚未安装 Tailscale，点击 **「🌐 安装 Tailscale」** 完成安装并登录同一 Tailscale 账号。

### 第 2 步：管理员一键部署与加固（每台新电脑只需一次）
1. 在首页点击 **「🛡️ 管理员一键部署/加固」**（或在 `scripts\` 目录右键管理员运行 `setup_admin_all.ps1`）。
2. 脚本会自动完成 5 件事：
   - 创建 `C:\Program Files\RustDesk` → 本目录 `bin\rustdesk` 的 0 字节目录软链接；
   - 注册并启动 `RustDesk` 系统服务，写入 `direct-server=Y`、`enable-audio=Y` 与永久密码；
   - 放行 Windows 防火墙 `TCP/UDP 21115-21119`；
   - 将 Tailscale 设为安全模式（不抢 DNS、不接管代理路由）；
   - 注册高权限开机自启计划任务 `MyRemoteHub_AutoStart`（开机静默托盘运行，**后续唤醒零 UAC 弹窗**）。

### 第 3 步：日常连接、托盘常驻与安全退出
- **日常连接**：在「设备列表与直连」页双击目标设备（如 `L2M: 100.75.196.12`）即可直连；手机端安装 `android_apks\` 里的 RustDesk 与 Tailscale 后输入同样 IP 和密码即可随时远控。
- **最小化到托盘**：点击主窗口右上角 `×` 仅隐藏到右下角系统托盘，后台 15 秒自愈与音频跟随守护持续生效。
- **独立安全退出**：右键托盘图标点击 **「彻底退出并关闭 RustDesk 远控」**，只会停止本套件的 `RustDesk` 服务与 `rustdesk.exe`，**绝不触碰 `ToDesk_Service` 或 `SunloginService`（向日葵）**。
- **音频跟随开关**：在界面勾选 **「音频输出切换时自动重连远控（跟随蓝牙/耳机）」**（默认开启），随时插拔或连接蓝牙耳机都会自动接管远控声音。

---

## 四、多机一键在线升级（GitHub 智能镜像）

当主控机或新版本推送到 GitHub 后，其他电脑（如笔记本 `LAPTOP-KU1QCO3S`）无需重新下载大包：

1. 双击安装目录下的 **`一键升级本机_Update.bat`**。
2. 看到默认仓库地址 `https://github.com/longmeizai/remote_control` 时直接按 **回车**。
3. 升级脚本（`scripts\update_hub.ps1`）会自动：
   - 5 级自动识别本机安装路径（支持任意位置运行）；
   - 通过 `curl.exe` 自动在 **GitHub 直连 + 4 条国内镜像** 间切换下载最新源码；
   - 按 SHA256 仅覆盖有变化的代码、脚本与图文说明书，**完整保留本机 `config.json`、`bin/` 与 `android_apks/`**；
   - 自动重启托盘守护进程使新版本立即生效。

> 也可直接在软件首页 **「🚀 启动引导与依赖管理」** 中点击 **「🔄 一键在线升级 (GitHub)」** 触发同款更新流程。

---

## 五、8 大常见问题与故障排查（复制即用）

![常见故障排查速查图](docs/images/03_troubleshooting.png)

### 问题 1：Win10/Win11 在线更新提示「基础连接已经关闭」或 GitHub 下载超时
- **原因**：旧版 PowerShell `Invoke-WebRequest` 在 Win10 上 TLS/代理兼容性差，或直连 GitHub 被阻断。
- **解决**：v3.1.0 已改用系统自带 `curl.exe` 并内置 5 路镜像自动回退。若旧版脚本升级失败，直接从主控机拷贝最新的 `一键升级本机_Update.bat` 和 `scripts\update_hub.ps1` 覆盖后重试，或点击首页「重新测速镜像」确认可用线路。

### 问题 2：桌面每隔 15 秒闪一下黑色命令行窗口
- **原因**：早期版本后台检测 Tailscale/虚拟屏时未传 `CREATE_NO_WINDOW`。
- **解决**：升级到 v3.0.4+ / v3.1.0 即可彻底消除（`core\transport.py`、`core\render_guard.py` 与 `core\audio_follow.py` 已全部采用无窗口调用或纯内存 COM 接口）。验证方法：任务管理器确认运行的是 `pythonw.exe` 而非 `python.exe`。

### 问题 3：C 盘软链接丢失 / RustDesk 服务报错 / 21118 端口未监听
- **原因**：误点了 RustDesk 内置更新/安装按钮，导致它在 `bin\rustdesk\RustDesk` 下套娃生成了新目录并破坏了 Junction。
- **解决**：不要点击 RustDesk 界面自带的“安装/更新”按钮。右键管理员运行本目录 `scripts\setup_admin_all.ps1`（或在首页点「管理员一键部署/加固」），10 秒内自动重建软链接与服务。验证命令：
  ```powershell
  Get-Service RustDesk; netstat -ano | findstr 21118
  ```

### 问题 4：开启 FlClash / Clash Verge 代理后远控断连，或 Google 报 IPv6 异常
- **原因**：Tailscale 默认会接管 DNS 或路由表，与代理内核的 TUN/规则产生冲突。
- **解决**：在管理员 PowerShell 中重新固化 Tailscale 安全模式（部署脚本已默认执行）：
  ```powershell
  tailscale set --accept-dns=false --accept-routes=false --unattended
  ```

### 问题 5：被控电脑合盖/息屏/拔掉显示器后，远控画面黑屏或鼠标点不动
- **原因**：Windows 在无物理显示器输出时会暂停桌面合成器渲染。
- **解决**：在 MyRemoteHub 界面开启 **「虚拟显示器防黑屏（usbmmidd_v2）」**（依赖缺失时先在首页一键补齐），开启后即使物理屏幕关闭，远控端依然保持 1080P 流畅画面。

### 问题 6：远控能看到画面但无声音（非蓝牙切换场景）
- **排查清单**：
  1. 确认被控端 RustDesk 配置已启用音频（`enable-audio=Y`）；
  2. 确认远控窗口顶部工具栏的 **喇叭图标** 未静音；
  3. 确认被控端 Windows 音量合成器中当前播放应用与系统主音量未静音。

### 问题 7：退出 MyRemoteHub 时会不会误杀 ToDesk 或向日葵？
- **不会**。退出逻辑（`core\remote_engine.py`）做了严格进程与服务名白名单隔离，仅停止 `RustDesk` 服务与 `rustdesk.exe`，绝不触碰 `ToDesk_Service`、`ToDesk.exe`、`SunloginService` 或 `SunloginClient.exe`。

### 问题 8：连接蓝牙耳机（如 M47）后本机音乐有声，但远控完全没声音
- **真实原因（RustDesk 1.5.x 已知限制）**：建立远控会话时，RustDesk 会把音频播放流永久绑定到**当时**的默认输出设备（如笔记本扬声器 `Realtek(R) Audio`）。随后连接蓝牙耳机时，Windows 虽然把系统默认输出切到了 `耳机 (M47 Stereo)`，但旧扬声器仍处于“存活”状态，RustDesk 内置的 `audio_playback_recovery` **不会触发重建**，导致远控声音一直困在旧扬声器里，不会跟随系统切换。
- **v3.1.0 自动解决方案（`AudioFollowGuardian`）**：
  - `core\audio_follow.py` 随 MyRemoteHub 自动启动，通过 Windows Core Audio COM（`IMMDeviceEnumerator::GetDefaultAudioEndpoint`）每秒静默轮询默认输出设备（无子进程、无黑框闪烁）；
  - 检测到输出设备切换后，先防抖等待 **3 秒**（避开蓝牙 `Hands-Free` → `Stereo` 的连续跳变）；
  - 若此时存在正在进行的 RustDesk 出站连接（`rustdesk.exe --connect <目标>`），自动结束旧出站窗口并带原参数无缝重连（已保存密码自动登录），新会话立即绑定到蓝牙耳机；
  - 内置 **12 秒冷却期 + 失败保护**，且绝不触碰 `--service` / `--tray` 服务进程，不会出现反复重连死循环。
  - 若在日志栏看到 `[AUDIO] 默认输出已切换到「耳机 (M47 Stereo)」，已重连远控让声音跟随`，即表示自动切换成功。

---

## 六、彻底卸载说明

如需从某台电脑完整移除本套件，右键以管理员身份运行 `scripts\uninstall_all.ps1`：
- 自动注销 `MyRemoteHub_AutoStart` 开机任务、停止并卸载 `RustDesk` 服务、移除 C 盘 0 字节软链接、清理桌面快捷方式；
- 卸载完成后手动删除安装目录即可，系统不留残留，且不影响 ToDesk / 向日葵。
