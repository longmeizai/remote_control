#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate crisp illustrated diagrams for MyRemoteHub v3.1 manual (docs/images/*.png)."""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "docs" / "images"
OUT.mkdir(parents=True, exist_ok=True)

FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"


def font(size: int, bold: bool = False):
    try:
        return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)
    except Exception:
        return ImageFont.load_default()


def rounded_box(draw: ImageDraw.ImageDraw, xy, fill, outline=None, radius=18, width=2):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def draw_arrow(draw: ImageDraw.ImageDraw, x1, y1, x2, y2, color="#38BDF8", width=4):
    draw.line([(x1, y1), (x2, y2)], fill=color, width=width)
    # simple arrowhead
    if abs(x2 - x1) >= abs(y2 - y1):
        d = 12 if x2 > x1 else -12
        draw.polygon([(x2, y2), (x2 - d, y2 - 7), (x2 - d, y2 + 7)], fill=color)
    else:
        d = 12 if y2 > y1 else -12
        draw.polygon([(x2, y2), (x2 - 7, y2 - d), (x2 + 7, y2 - d)], fill=color)


def make_canvas(title: str, subtitle: str):
    img = Image.new("RGB", (1500, 860), "#0F172A")
    draw = ImageDraw.Draw(img)
    rounded_box(draw, (32, 26, 1468, 128), fill="#1E293B", outline="#334155", radius=16)
    draw.text((62, 42), title, fill="#F8FAFC", font=font(30, True))
    draw.text((62, 86), subtitle, fill="#94A3B8", font=font(18))
    return img, draw


def gen_architecture():
    img, draw = make_canvas(
        "MyRemoteHub v3.1 · 0服务器异地远控与代理零冲突架构图",
        "Tailscale 安全模式 / EasyTier P2P 加密直连 · RustDesk 1.5.5 21118 端口 · 虚拟屏 + 音频跟随 + FlClash 共存",
    )

    # Left: Controller devices
    rounded_box(draw, (50, 175, 420, 780), fill="#162032", outline="#38BDF8", radius=20, width=2)
    draw.text((80, 198), "主控端 (笔记本 / 安卓手机)", fill="#38BDF8", font=font(24, True))

    cards_left = [
        ("Win10/11 笔记本 (LAPTOP)", "MyRemoteHub v3.1 托盘中心\n• 15秒自愈守护 (0黑框闪烁)\n• 音频跟随守护 (M47蓝牙热切)\n• 多开直连 + 文件传输"),
        ("安卓手机 (Android)", "RustDesk 1.5.5 + Tailscale/EasyTier\n• Wi-Fi/校园网直连低延迟\n• 剪贴板双向同步 + 组合键栏\n• 免 Root 反向被控支持"),
        ("GitHub 云端热更新引擎", "longmeizai/remote_control\n• 自动测速直连/gh-proxy/ghproxy\n• SHA256 增量升级 (保 config.json)"),
    ]
    y = 250
    for head, body in cards_left:
        rounded_box(draw, (74, y, 396, y + 150), fill="#1E293B", outline="#334155", radius=14)
        draw.text((92, y + 14), head, fill="#F8FAFC", font=font(19, True))
        draw.multiline_text((92, y + 48), body, fill="#CBD5E1", font=font(15), spacing=6)
        y += 170

    # Middle: P2P Tunnel
    rounded_box(draw, (510, 230, 960, 720), fill="#162032", outline="#22C55E", radius=20, width=2)
    draw.text((555, 255), "0 服务器加密穿透隧道", fill="#22C55E", font=font(24, True))

    mid_cards = [
        ("主通道: Tailscale 安全模式", "--accept-dns=false --accept-routes=false\n--unattended (开机锁屏自动上线)\n• 绝不劫持 FlClash / Clash Verge DNS\n• 放行 UDP 41641 实现 P2P 极速直连"),
        ("备用通道: EasyTier v2.7.2", "去中心化免登录内网 (10.144.144.x)\n• 不接管默认出口路由\n• 国内公共打洞节点兜底"),
        ("代理零冲突与安全边界", "• 仅放行 100.64.0.0/10 & 10.144.144.0/24\n  访问本机 TCP 21118 (拒绝公网扫描)\n• 海外/Google 保持 0 IPv6 泄露"),
    ]
    y = 305
    for head, body in mid_cards:
        rounded_box(draw, (534, y, 936, y + 122), fill="#1E293B", outline="#334155", radius=14)
        draw.text((550, y + 12), head, fill="#F8FAFC", font=font(18, True))
        draw.multiline_text((550, y + 42), body, fill="#CBD5E1", font=font(14), spacing=5)
        y += 136

    # Right: Controlled Host (L2M)
    rounded_box(draw, (1050, 175, 1450, 780), fill="#162032", outline="#F59E0B", radius=20, width=2)
    draw.text((1080, 198), "被控主力电脑 (L2M / 任意PC)", fill="#F59E0B", font=font(24, True))

    cards_right = [
        ("RustDesk 1.5.5 系统服务", "• 0字节 C盘联接 -> 自定义安装目录\n• 固定密码 + 锁屏直连 + TCP 21118\n• 彻底退出中心仅关 RustDesk\n  (绝不误伤 ToDesk / 向日葵)"),
        ("渲染与熄屏保活层", "• SolidWorks / FlClash RTX 独显同卡绑定\n• 离线 Amyuni usbmmidd_v2 虚拟屏\n• 托盘右键一键开/关防熄屏白屏"),
        ("音频与本地 API", "• WASAPI 系统声音抓取直传\n• 本地扩展 API: 127.0.0.1:17890\n• 全部本体文件留存于自定义盘"),
    ]
    y = 250
    for head, body in cards_right:
        rounded_box(draw, (1074, y, 1426, y + 150), fill="#1E293B", outline="#334155", radius=14)
        draw.text((1092, y + 14), head, fill="#F8FAFC", font=font(19, True))
        draw.multiline_text((1092, y + 48), body, fill="#CBD5E1", font=font(15), spacing=6)
        y += 170

    # Arrows
    draw_arrow(draw, 422, 390, 506, 390, "#38BDF8", 5)
    draw_arrow(draw, 506, 560, 422, 560, "#22C55E", 5)
    draw_arrow(draw, 962, 390, 1046, 390, "#38BDF8", 5)
    draw_arrow(draw, 1046, 560, 962, 560, "#F59E0B", 5)

    img.save(OUT / "01_architecture.png")


def gen_setup_and_tray():
    img, draw = make_canvas(
        "MyRemoteHub v3.1 · 新电脑部署、托盘自愈与音频跟随流程",
        "开箱 3 步完成 · 挂托盘自动守护一切 · 彻底退出精准隔离不误伤 ToDesk / 向日葵",
    )

    steps = [
        ("步骤 1 · 安装或补齐组件", "#38BDF8", [
            "• 全新电脑：解压完整包，双击「安装向导_Install.bat」",
            "• 或直接从 GitHub 拉取代码后打开「专属远控中心」",
            "• 首页「环境依赖与一键引导」自动体检 6 大组件：",
            "  RustDesk / Tailscale / EasyTier / 虚拟屏 / APK",
            "• 缺啥点「自动补齐缺失组件」，自动选最快国内镜像下载！",
        ]),
        ("步骤 2 · 管理员一键加固自启", "#22C55E", [
            "• 点击首页「管理员一键全套部署/加固」(仅需点 1 次 UAC)",
            "• 自动建 0 字节 C 盘联接 + 注册 RustDesk 服务 + 21118 端口",
            "• 注册最高权限计划任务 MyRemoteHub_AutoStart",
            "• 开机自动静默缩进右下角托盘 (无黑框、无 UAC 弹窗)",
            "• 桌面自动生成 MyRemoteHub 快捷方式",
        ]),
        ("步骤 3 · 托盘挂载 = 全自动守护", "#F59E0B", [
            "• 每 15 秒后台巡检：服务/联接/21118/Tailscale 掉了自动自愈",
            "• 音频跟随守护：连上/断开蓝牙耳机 (如 M47) 稳定 3 秒后",
            "  自动重连出站 RustDesk 会话，远程声音自动进耳机！",
            "• 点右上角 ×：缩进托盘继续守护，不断开远控",
            "• 点「彻底退出并关远控」：仅关 RustDesk，绝不动 ToDesk/向日葵",
        ]),
    ]

    x = 50
    for idx, (title, accent, lines) in enumerate(steps):
        rounded_box(draw, (x, 175, x + 440, 620), fill="#1E293B", outline=accent, radius=18, width=2)
        rounded_box(draw, (x + 20, 195, x + 420, 245), fill="#0F172A", outline=accent, radius=10, width=1)
        draw.text((x + 36, 207), title, fill=accent, font=font(21, True))
        yy = 270
        for ln in lines:
            draw.text((x + 24, yy), ln, fill="#E2E8F0", font=font(16))
            yy += 54
        if idx < 2:
            draw_arrow(draw, x + 442, 400, x + 478, 400, accent, 5)
        x += 480

    # Bottom bar: Online GitHub Update workflow
    rounded_box(draw, (50, 660, 1450, 815), fill="#162032", outline="#38BDF8", radius=16, width=2)
    draw.text((80, 680), "后续多台电脑同步升级 (再也不用传 87MB 压缩包)", fill="#38BDF8", font=font(22, True))
    draw.text((80, 722), "主电脑优化代码  ->  git push 到 github.com/longmeizai/remote_control  ->  其他电脑双击「一键升级本机_Update.bat」回车", fill="#F8FAFC", font=font(18))
    draw.text((80, 762), "• 自动按 SHA256 仅同步变动文件   • 严格保护各电脑自己的 config.json 与 bin/ 大文件   • 自动多镜像容灾 (无梯子也能秒拉)", fill="#94A3B8", font=font(16))

    img.save(OUT / "02_setup_and_tray.png")


def gen_troubleshooting():
    img, draw = make_canvas(
        "MyRemoteHub v3.1 · 8 大高频故障速查图谱",
        "遇到问题先对号入座，对应终端一键命令均已内置于《使用与故障排查说明书.md》",
    )

    items = [
        ("1. 远控连不上 / 21118 端口没监听", "#EF4444", "多为 RustDesk 服务或 C 盘联接被清理。\n解：点托盘「立即自检修复」或跑 setup_admin_all.ps1。"),
        ("2. 熄屏后 FlClash / 软件白屏卡死", "#F59E0B", "无物理显示器导致 Flutter/ANGLE 停帧。\n解：托盘右键点「开启虚拟屏」；用完再点「关闭虚拟屏」。"),
        ("3. 蓝牙耳机 (M47) 切换后远程无声", "#38BDF8", "RustDesk 1.5.5 不会热切换输出设备。\n解：保持首页「音频跟随守护」开启，3秒自动重连进耳机！"),
        ("4. 手机 5G 流量延迟高 (走海外 DERP)", "#A855F7", "校园网/对称 NAT 无法 UDP 打洞且无出站 IPv6。\n解：Wi-Fi 直连 ~50ms；5G 刚需可自建国内 DERP 节点。"),
        ("5. SolidWorks 3D 视图黑屏 / 闪屏", "#22C55E", "双显卡跨核显/独显采集冲突。\n解：在「渲染修复」页点「一键同卡绑定 (RTX 独显)」。"),
        ("6. GitHub 在线更新提示连接已关闭", "#06B6D4", "未开代理直连 github.com 被重置。\n解：v3.1 已内置 curl + 多国内镜像自动测速容灾，直接重试。"),
        ("7. 退出了专属中心，ToDesk 还能用吗？", "#10B981", "完全不受影响！\n退出仅精准关闭本套件 RustDesk，不碰 ToDesk / 向日葵。"),
        ("8. 想彻底卸载不留垃圾", "#F43F5E", "双击「一键彻底卸载_Uninstall.bat」。\n自动停服务、删 0 字节联接、删计划任务、恢复 Clash 备份。"),
    ]

    for i, (head, color, body) in enumerate(items):
        col = i % 2
        row = i // 2
        x1 = 50 + col * 710
        y1 = 165 + row * 165
        rounded_box(draw, (x1, y1, x1 + 690, y1 + 145), fill="#1E293B", outline=color, radius=14, width=2)
        draw.text((x1 + 22, y1 + 16), head, fill=color, font=font(20, True))
        draw.multiline_text((x1 + 22, y1 + 54), body, fill="#E2E8F0", font=font(16), spacing=8)

    img.save(OUT / "03_troubleshooting.png")


if __name__ == "__main__":
    gen_architecture()
    gen_setup_and_tray()
    gen_troubleshooting()
    print("GEN_IMAGES_OK:", [p.name for p in sorted(OUT.glob("*.png"))])
