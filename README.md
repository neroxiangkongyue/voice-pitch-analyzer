# Voice Pitch Analyzer

语音基频(F0)可视化工具:加载音频文件或直接录音,提取随时间变化的声音基频曲线,支持缩放查看、时间选区和同步播放。

基于 PySide6(Qt6)构建,音高检测使用 [librosa](https://librosa.org/) 的 pYIN 算法,当前面向 **Windows** 平台。

## 功能特性

- **默认全屏 + 右侧控制台并存** — 启动默认 `showFullScreen()` 全屏;`F11` 或 `fullscreen` 命令随时切换/退出全屏;左侧 75% 为原有界面,右侧 25% 为交互控制台(可通过工具栏「控制台」按钮、`Ctrl+J` 或命令随时隐藏/恢复)
- **交互命令控制台** — 支持 `help`、打开/切换文件、选区/标记、播放/停止/录音回听、循环、缩放、变调、录音、清空叠加、视图定位、状态查询、全屏与退出等命令;带 Up/Down 历史、Tab 补全与彩色日志;输入框聚焦时 Space/方向键(含 Up/Down)/L/Esc 不触发全局快捷键
- **音频加载** — 支持 `wav` / `flac`(原生读取)与 `mp3` / `m4a` / `aac`(经 ffmpeg 转码),支持文件对话框、拖拽导入与控制台 `open` 命令(输入以人声为主的音乐音频即可,不做人声分离)
- **麦克风录音与回听** — 一键录音(或 `rec` 命令),默认输入设备,16 kHz 单声道;有文档时自动叠加黄线并保留原音频,可点「回听录音」、`play-take` 或 `takes` 试听对比
- **快捷变调** — 「降调 / 原调 / 升调」按钮与 `Up` / `Down` 快捷键(±1 st,控制台聚焦时 Up/Down 仍翻历史),控制台支持 `pitch up/down/reset`
- **基频提取** — pYIN 算法,默认搜索范围 50–1000 Hz(避免女声/假声高音截断),输出逐帧 F0 与发声置信度
- **可视化** — 发声段绘制为蓝色实线曲线,未发声帧绘制为底部灰色虚线;时间/频率网格随缩放级别自适应
- **缩放** — 0.25×–16× 七档缩放,支持工具栏按钮、滑块、`Ctrl+滚轮`、`Ctrl+左键拖拽` 与 `zoom` 命令
- **选区与播放** — 左键拖拽框选或 `sel`/`mark` 精确设置时间选区与标记,播放选区或全部音频,红色播放头实时跟随;播放在后台线程执行,界面不卡顿
- **多文件管理** — 文件与录音(`[录音 n]`)保留在会话列表中,点击或 `use` 命令切换,分析结果即时复用
- **中文界面** — Fusion 风格,简体中文 UI

## 快速开始

项目使用 [pixi](https://pixi.sh) 管理 conda + PyPI 依赖(Python 3.12–3.13,ffmpeg 由 conda-forge 提供)。

```powershell
# 1. 安装 pixi(已安装可跳过)
powershell -c "irm https://pixi.sh/install.ps1 | iex"

# 2. 在项目根目录安装依赖并启动(默认全屏)
pixi run run
```

`pixi run run` 会自动创建虚拟环境、安装全部依赖,然后执行 `tasks.run`(`python -m src.main`)。

也可以手动进入环境后启动:

```powershell
pixi shell
python -m src.main
```

> 前置要求:Windows 10/11 x64。无需单独安装 ffmpeg 与 Python,pixi 会一并装好。

### 国内下载加速(pixi 镜像配置)

- **PyPI**:已在 `pixi.toml` 的 `[pypi-options]` 配置清华主源 + 阿里/豆瓣备用源,开箱即用。
- **conda-forge**:不改 `pixi.toml` 的 `channels` URL(保持 `pixi.lock` 内包 URL 与哈希不变,避免 lock 失效),改用 pixi 原生 `[mirrors]` 下载重定向。仓库提供了模板 [`config/pixi-mirror.toml`](config/pixi-mirror.toml)(清华 → 中科大 → 官方源回退):

  ```powershell
  # 项目级配置(.pixi/ 已被 gitignore,不影响仓库与他人机器)
  Copy-Item config/pixi-mirror.toml .pixi/config.toml
  # 生效验证
  pixi config list mirrors
  ```

  也可将 `[mirrors]` 段合并到用户级 `~/.pixi/config.toml` 对所有项目生效。
- **GitHub**:保持 `origin` 为官方 GitHub 仓库直连,不改动 remote 为镜像地址。

## 支持的音频格式

| 格式 | 读取方式 | 加载后采样率 |
| ---- | -------- | ------------ |
| wav / flac | soundfile 原生读取 | 保留原始采样率 |
| mp3 / m4a / aac | 调用 ffmpeg 转码为临时 wav | 统一重采样为 16 kHz 单声道 |

> 注意:文件选择对话框的过滤器中列有 `*.ogg`,但当前加载器尚不支持该格式,选择后会弹出"加载失败"。

## 界面速览

启动默认全屏(`showFullScreen()`)。主窗口用水平 `QSplitter` 分为左右两栏,初始比例约 **75% : 25%**(右侧最小宽度 280px):

```
┌─ 左侧原有界面 (~75%) ──────────────────────┬─ 右侧交互控制台 (~25%, 最小 280px) ─┐
│ 工具栏:打开 录音 清曲线 回听 上下句 播放  │ 交互控制台                    [隐藏] │
│ ┌─────────┬───────────────────────────┐ │ ┌───────────────────────────────────┐ │
│ │文件列表 │  音高曲线视图              │ │ │ 欢迎提示 / 命令回显 / 结果与错误   │ │
│ │         │  (选区 / 网格 / 播放头)    │ │ │ (彩色等宽字体只读日志,可滚动)      │ │
│ │  [添加] │                           │ │ ├───────────────────────────────────┤ │
│ └─────────┴───────────────────────────┘ │ │ > 输入命令 (help 帮助, Tab 补全) _ │ │
│ 控制栏:缩放  变调±st [降调][原调][升调]  │ └───────────────────────────────────┘ │
├─ 状态栏:加载 / 录音 / 播放 / 控制台状态 ─────────────────────────────────────────────┤
└─ 按 F11 或输入 fullscreen / fullscreen off 随时退出或切换全屏 ──────────────────────┘
```

- **退出/切换全屏**:随时按 `F11` 或输入 `fullscreen` / `fullscreen off` 退出全屏(也可 `fullscreen on` 重新进入)。
- **隐藏/恢复控制台**:点击控制台右上角 **隐藏** 按钮、执行 `console hide`、点击左侧工具栏 **控制台** 勾选按钮,或按 `Ctrl+J` 均可隐藏(隐藏时不会把焦点留在隐藏面板上);隐藏后再点工具栏 **控制台** 按钮、按 **`Ctrl+J`**、执行 `console show` 或调用 `set_console_visible(True)` 均可恢复显示、同步按钮勾选状态并聚焦命令输入框。

完整操作说明(手势、快捷键、控制台命令表)见[用户手册](docs/usage.md)。

## 控制台命令一览

在右侧控制台输入回车执行;`Tab` 补全命令名,`Up`/`Down` 切换历史命令。路径含空格或中文时用双引号包裹。

| 命令(别名) | 用法 | 作用 |
| ---- | ---- | ---- |
| `help` (`?`) | `help [命令名]` | 列出全部命令或查看单条命令详情 |
| `open` (`load`) | `open <路径> [路径2 ...]` | 加载音频文件(支持多路径) |
| `files` (`ls`) | `files` | 列出已加载文档(序号、标题、时长、是否当前) |
| `use` | `use <序号\|文件名子串>` | 切换当前激活文档(序号从 1 开始) |
| `play` (`p`) | `play [start [end]]` | 无参播当前选区;带时间参数先设选区再播放指定区间(秒) |
| `stop` | `stop` | 停止播放 |
| `sel` | `sel <t0> [t1]` | 设时间选区 `[t0,t1]`;仅一个参数时设单点标记 |
| `mark` | `mark <t>` | 在 `t` 秒设置单点标记并滚动到可见位置 |
| `clear` (`unsel`) | `clear` | 清除选区 / 标记 |
| `prev` / `next` | `prev` / `next` | 上一句 / 下一句 |
| `loop` | `loop [on\|off]` | 查看循环状态,或设置开/关 |
| `zoom` | `zoom <in\|out\|0-6\|倍率>` | `in/out` 逐级缩放;整数 `0-6` 选档位;`2x`/`2.5` 指定倍率 |
| `pitch` | `pitch <半音\|up [步长]\|down [步长]\|reset>` | 设置变调(-12 ~ 12)、按步长升/降调(默认 1 st)或 `reset`/`orig` 归原调 |
| `rec` (`record`) | `rec` | 开始/停止录音(切换) |
| `play-take` (`ptake`) | `play-take [序号]` | 回听叠加录音原始声音;序号从 1 起,省略或 `0` 播最近一次 |
| `takes` | `takes` | 列出当前叠加录音(序号、落点、时长) |
| `clear-overlay` (`clean`) | `clear-overlay` | 清空黄色录音叠加曲线与回听列表 |
| `seek` | `seek <t>` | 滚动视图使时间点 `t` 可见 |
| `focus` | `focus <t0> <t1>` | 将视图缩放定位到时间范围 `[t0,t1]` |
| `status` (`info`) | `status` | 显示文档、时长、采样率、选区、缩放、变调、循环、播放、全屏状态 |
| `fullscreen` | `fullscreen [on\|off]` | 切换全屏(无参)或显式进入/退出 |
| `console` | `console <hide\|show\|toggle>` | 隐藏 / 显示 / 切换右侧控制台面板 |
| `quit` (`exit`) | `quit` | 退出程序 |

## 目录结构

```
voice_pitch_analyzer/
├── pixi.toml            # 依赖与任务定义(pixi,含 PyPI 国内镜像)
├── pixi.lock            # 锁定依赖版本(保持官方 conda-forge URL)
├── config/
│   └── pixi-mirror.toml # conda-forge 镜像加速模板(复制为 .pixi/config.toml 生效)
├── src/
│   ├── main.py          # 入口:Windows DLL 预加载后启动应用
│   ├── main_window.py   # 主窗口:左右分栏、默认全屏、快捷键编排与业务逻辑
│   ├── console_commands.py # 纯逻辑命令解析与分发(ConsoleController,无 Qt 依赖)
│   ├── console_panel.py # 控制台 UI 面板(ConsolePanel:日志、输入、历史、补全)
│   ├── pitch_view.py    # 音高曲线视图:自绘 QGraphicsView(网格/选区/播放头/缩放手势)
│   ├── pitch_detector.py# pYIN 基频提取与频率范围估计
│   ├── audio_loader.py  # 文件加载(soundfile / ffmpeg)
│   ├── audio_recorder.py# 麦克风录音(sounddevice)
│   └── audio_player.py  # 音频播放与播放进度回调(sounddevice)
├── tests/
│   ├── test_console.py  # 命令解析/逻辑单测与 offscreen GUI 集成测试
│   ├── test_features.py # 50–1000Hz/缓存、录音回听与升降调快捷功能测试
│   ├── test_sentences.py# 句子切分测试
│   └── test_pitch_shift.py # 变调测试
└── docs/                # 项目文档(见下)
```

## 测试

本环境未安装 pytest,测试可直接用标准库 `unittest` 与现有测试脚本运行(全部不访问真实音频设备):

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
pixi run python -m unittest discover -s tests -v   # 控制台 + 扩展功能(test_features)共 39 项
pixi run python -m tests.test_sentences            # 句子切分(7 项)
pixi run python -m tests.test_pitch_shift          # 变调(3 项)
```

> **无 CUDA 机器免手动环境变量**:`pixi.toml` 已在 `[activation] env` 自动注入 `CONDA_OVERRIDE_CUDA=12.8`,且 `pixi.lock` 中 ffmpeg 已锁定为不带 `__cuda >=12.8` 约束的 CPU 构建(同版本 9.0.1);pixi 环境预检与运行时均无需手动设置 `$env:CONDA_OVERRIDE_CUDA`。

## 文档索引(文档驱动)

本项目采用**文档驱动开发**:文档先行、随代码同步更新,改动代码时必须同步修改受影响的文档与 `CHANGELOG.md`。

| 文档 | 内容 | 何时更新 |
| ---- | ---- | -------- |
| [docs/requirements.md](docs/requirements.md) | 需求文档:功能需求、非功能需求、验收标准 | 需求变更时 |
| [docs/design.md](docs/design.md) | 架构与设计:模块划分、数据流、关键技术决策 | 架构/技术选型变化时 |
| [docs/api.md](docs/api.md) | 模块 API 参考:公开函数与类的签名、行为 | 任何对外接口变化时 |
| [docs/usage.md](docs/usage.md) | 用户手册:界面说明、操作手势、常见问题 | 界面/交互变化时 |
| [docs/development.md](docs/development.md) | 开发指南:环境搭建、代码约定、文档同步矩阵 | 工程设施变化时 |
| [docs/roadmap.md](docs/roadmap.md) | 路线图:已知问题、改进计划 | 规划调整时 |
| [CHANGELOG.md](CHANGELOG.md) | 版本变更记录 | 每次合入功能/修复后 |

## 已知限制

- 加载时的文件解码/基频分析由后台 `_LoadWorker` 线程处理,实时麦克风录音后的停止分析仍在 UI 线程执行(详见 [roadmap](docs/roadmap.md))
- 会话内容不持久化:导入的文件与录音关闭后即丢弃,录音暂不支持导出
- 仅支持 Windows;macOS / Linux 未启用

## 许可证

尚未设置开源许可证(详见 [roadmap](docs/roadmap.md))。
