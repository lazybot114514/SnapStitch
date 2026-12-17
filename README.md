<div align="center">

# SnapStitch

**轻便精致的 Windows 桌面截图、滚动长截屏与自由拼图工具**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011%20x64-0078D6.svg)](https://github.com/lazybot114514/SnapStitch/releases)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![Release](https://img.shields.io/github/v/release/lazybot114514/SnapStitch?color=10B981)](https://github.com/lazybot114514/SnapStitch/releases)

[下载便携版 (21 MB)](https://github.com/lazybot114514/SnapStitch/releases/latest) · [核心特性](#核心特性) · [快捷操作](#默认快捷键) · [源码运行与打包](#从源码运行)

</div>

![SnapStitch Annotations Preview](docs/preview_annotations.png)

![SnapStitch Sticky Pin Preview](docs/preview_pin.png)

![SnapStitch Studio Preview](docs/preview_collage.png)

---

## 核心特性

- **极简轻量**：零 OpenCV / 零 NumPy / 零 Electron，单文件独立便携 `.exe` 仅 **~21.6 MB**，常驻系统托盘、绿色免安装、不写注册表。
- **桌面质感便利贴 · 实时进度监控（v1.4 新增）**：
  - 框选后点击工具栏 **「钉桌面」**（或按 `F3`），即可把画面挂在桌面一角始终置顶；
  - **实时跟随窗口进度**：只要原窗口未最小化，哪怕被浏览器或其他软件完全遮挡，便利贴依然能后台实时刷新原窗口进度条/终端日志；若误点最小化，点击便利贴上的 **「后台恢复」** 即可在不抢焦点、不弹出的情况下悄悄恢复到最底层继续监控；
  - **极窄质感便利贴外壳**：仅在钉到桌面时才出现（平时复制/保存/拼图保持纯截图），顶部仅 22px 胶纸条、左右 5px / 底部 6px 极窄留白 + 细腻棉纸纹与柔和投影，不白占桌面空间；支持 **奶油便利贴 / 暖纸白 / 淡鼠尾草绿 / 浅樱雾粉** 4 种低饱和纸色切换；
  - 鼠标移开完全隐形零干扰，悬停才浮现极简操控（实时/定格切换、压到底层、换纸色、复制纯截图、关闭），支持滚轮缩放、`Alt+滚轮` 调透明度、同时挂多张。
- **苹果极简浅色 UI（v1.3 重塑）**：参考 Apple Freeform / CleanShot X 浅白磨砂质感——柔白瓷感面板、极细灰线分隔、SF Symbols 级细笔触单色矢量图标、Windows 11 原生浅白融合标题栏、macOS 分段控件与 iOS 拨动开关，克制耐看。
- **即时截图标注（v1.1 新增）**：
  - 框选后直接支持 **矩形画框、椭圆画圈、箭头、自由画笔、马赛克打码、文字标注** 6 种工具，按住 `Shift` 可画正方形/正圆；
  - 选中工具自动展开二级样式胶囊（**细 / 中 / 粗 3 档粗细 + 6 色圆形色板**），支持 `Ctrl+Z` / `Ctrl+Y` 撤销重做；
  - 所有标注按屏幕原生物理分辨率无损合成，复制 / 保存 / 加入拼图均完整保留。
- **直接截屏 + 滚动长截屏一体化**：
  - 呼出截屏框选后**默认直接截屏**（双击 / `Enter` / 点击复制直达剪贴板）。
  - 工具栏一键切入**滚动长截屏**：四边 2px 镂空外框完全不遮挡原窗口滚轮，支持**闭环自适应自动滚动（按选区高度调步长、等浏览器平滑滚动停稳再滚、到底自动停、鼠标移出自动暂停）**与 **18 FPS 高频手动滚轮实时拼接**。
  - 纯 Qt6 C++ 平滑降采样 + 全重叠 **2D 归一化互相关（2D NCC）** 拼接引擎：抗固定全屏斜向水印、抗大白底重复卡片、支持动态吸顶栏与 O(1) 极速尾部预览，长网页滚到底不断层不卡顿。
- **多图自由拼图 + 创意工作室（v1.2 升级）**：
  - 支持连截多图加入拼图队列、本地拖拽导入、`Ctrl+V` 剪贴板粘贴。
  - **一键排版切换**：`自由` / `纵向` / `横向` / `2列` / `3列` / `自动网格`，排版后依然可自由拖拽微调。
  - **文字、浮层贴图、矢量贴纸 & 画布二次标注（左侧工具栏）**：
    - **文字图层 (`T`)**：点击即放、双击原位编辑，支持拖拽/缩放/旋转，右侧实时调字号、颜色与胶囊底纹；
    - **浮层贴图 & 贴纸**：导入任意图片/透明 PNG 叠在拼图上方**不参与自动排版**，内置自动递增步骤序号（`① ② ③`）与 12 款高清矢量徽章贴纸（`OK` / `重点` / `NEW` / `TIP` / `✓` / `✕` / `★` 等）；
    - **画布二次标注 (`R/O/A/P`)**：在拼好的图上继续画框、画圈、画箭头、自由画笔，且每个标注都是可移动、可改色、可删除的独立图层。
  - **原画质导出**：实时调节外边距、图间距、圆角、柔和投影与背景色（含透明背景），全图层原分辨率一键复制或保存 PNG / JPG。

---

## 快速上手（便携版）

前往 [Releases](https://github.com/lazybot114514/SnapStitch/releases/latest) 下载最新版 `SnapStitch_v1.4.1_Win64.zip`，解压后直接双击 `SnapStitch.exe` 即可运行，无需安装 Python。

配置文件 `config.json` 与默认保存目录 `captures/` 自动保存在程序同级目录下（若所在目录只读则自动回退到用户目录）。

---

## 默认快捷键

| 快捷键 | 功能 |
|---|---|
| `Ctrl + A` | 呼出统一截屏遮罩（默认直接截屏，框选后可切换滚动截屏或加入拼图） |
| `Alt + P` | 打开 / 唤起自由拼图画布 |
| `Enter` / 双击选区 | 确认直接截屏并复制到剪贴板 |
| `F3`（选区后） | 将选中画面以质感便利贴钉在桌面（支持实时监控进度） |
| `Esc` / 右键 | 取消当前选区或退出截屏 |

> **提示**：右键系统托盘图标可一键**「暂停 / 恢复全局快捷键」**（在文档或浏览器需要 `Ctrl+A` 全选时随时切换），也可在**「快捷键与设置...」**中自定义任意组合键（如 `Alt+A`）。

---

## 从源码运行

环境要求：Windows 10 / 11 (64-bit)，Python 3.10+。

```powershell
git clone https://github.com/lazybot114514/SnapStitch.git
cd SnapStitch

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 运行（或双击 启动SnapStitch.vbs 静默启动）
.\.venv\Scripts\python.exe main.py
```

### 构建 21 MB 单文件便携 `.exe`

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean SnapStitch.spec
# 输出产物位于 dist\SnapStitch.exe
```

### 运行测试

```powershell
.\.venv\Scripts\python.exe -m pip install pytest numpy opencv-python
.\.venv\Scripts\python.exe -m pytest -v tests/
```

---

## 项目结构

```text
SnapStitch/
├── main.py                     # 应用入口
├── SnapStitch.spec             # 精简单文件 PyInstaller 打包配置
├── assets/snapstitch.ico       # 多分辨率矢量生成应用图标
├── snapstitch/
│   ├── annotations.py          # 6 种即时截图标注模型与高 DPI 无损烘焙引擎
│   ├── app.py                  # 托盘常驻、Win32 单实例锁与流程调度
│   ├── capture_backend.py      # 多屏高 DPI 截屏、Win32 滚轮注入与后台窗口实时抓取
│   ├── collage.py              # 自由拼图画布、左侧工具栏、一键排版与全图层导出
│   ├── collage_layers.py       # 拼图文字图层、矢量徽章/序号贴纸与画布二次标注图层
│   ├── config.py               # 便携 JSON 配置与只读目录回退
│   ├── hotkeys.py              # Win32 RegisterHotKey 全局热键管理
│   ├── icons.py                # 2x 超采样单色矢量图标库
│   ├── overlay.py              # 统一截屏遮罩、放大镜与浮动工具条
│   ├── pin_window.py           # 桌面极窄质感便利贴置顶浮窗与实时画面监控
│   ├── scroll_session.py       # 镂空外框滚动采集会话与浮窗预览
│   ├── settings_dialog.py      # 偏好设置与键帽快捷键录制弹窗
│   ├── stitcher.py             # 零 OpenCV/NumPy 2D NCC 抗水印垂直滚动拼接引擎
│   └── theme.py                # 苹果极简浅色主题 Token 与 Win11 原生浅色标题栏
└── tests/                      # 滚动拼接、拼图导出与 Windows 集成实测
```

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
