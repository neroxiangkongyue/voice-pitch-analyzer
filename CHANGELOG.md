# 更新日志(Changelog)

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 格式,
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### Added

- **人声基频默认范围扩至 50–1000 Hz**:`extract_pitch` 默认 `fmax` 由 500 改为 1000 Hz,避免女声/假声高音截断;磁盘缓存键纳入实际 `fmin`/`fmax` 并将版本串升级为 `v3`,防止旧 500 Hz 上限缓存误命中
- **录音自动上图 + 原始音频回听**:新增 `RecordedTake` 数据类与 `MainWindow._takes` 列表,与视图 overlay 一一对应(编号取 `len(_takes)` 从 1 连续);有文档录音叠加黄线后保留原音频,新增工具栏「回听录音」按钮、`_play_take(index=None)` 及 `_play_offset` 播放头对齐(回听为原始音调,不随变调);清空叠加或切换文档同步清空 `_takes`;控制台新增 `play-take [序号]`(别名 `ptake`,省略或 `0` 表示最近一次)与 `takes` 命令
- **快捷升降调**:控制栏变调输入框旁新增紧凑「降调 / 原调 / 升调」按钮;新增 `MainWindow.step_pitch(delta_st)` / `reset_pitch()`(夹在 spinbox 范围内);新增 `Up`(+1 st)/ `Down`(-1 st)快捷键并复用双层控制台焦点隔离(控制台内 Up/Down 仍只翻历史命令);`pitch` 命令扩展 `pitch up [步长]`、`pitch down [步长]`(默认 1.0,非法步长或超范围抛 `ConsoleCommandError`)与 `pitch reset` / `pitch orig`
- 新增 `tests/test_features.py`(12 项 `unittest.TestCase` 测试,覆盖 pYIN 参数与缓存 key、录音 take 保存/回听偏移/清理不变量/无文档分支、`play-take`/`takes` 正常与越界、变调按钮/命令/夹取与 Up/Down 焦点隔离);`unittest discover` 总计 39 项
- **默认全屏运行**:`main()` 启动调用 `showFullScreen()`;新增 `F11` 全局快捷键与 `fullscreen [on|off]` 命令随时切换/退出全屏,退出时恢复进入前的最大化状态
- **右侧交互控制台**:主窗口改为水平 `QSplitter` 左右分栏(初始约 75% 原界面 : 25% 控制台,右栏最小宽 280px,拉伸因子 3:1,窗口显示后按实际宽度设定初始 sizes)
- 新增 `src/console_commands.py`(纯逻辑、无 Qt 依赖的 `ConsoleController` 命令分发、`parse_command_line` Windows 路径友好解析、`ConsoleCommandError` 友好错误)与 `src/console_panel.py`(`ConsolePanel` 彩色等宽只读日志、命令输入行、Up/Down 历史、Tab 补全)
- 控制台命令集:`help/?`、`open/load`、`files/ls`、`use`、`play/p`、`stop`、`sel`、`mark`、`clear/unsel`、`prev`、`next`、`loop`、`zoom`、`pitch`、`rec/record`、`clear-overlay/clean`、`seek`、`focus`、`status/info`、`fullscreen`、`console hide|show|toggle`、`quit/exit`
- 控制台隐藏/恢复多入口:面板"隐藏"按钮、`console` 命令、工具栏"控制台"勾选按钮与 `Ctrl+J` 快捷键(`MainWindow.toggle_console` 恢复显示时自动聚焦输入框)
- `PitchView.set_selection(start, end=None)`:公开的编程式选区/单点标记接口(夹取到 `[0, duration]`,重绘并发 `selection_changed`)
- `MainWindow` 公开控制方法 `toggle_fullscreen(force=None)`、`set_console_visible(visible)`、`is_console_visible()`、`toggle_console()`
- 新增 `tests/test_console.py`(27 项,兼容 `unittest` 与 `pytest`,含 offscreen 下分栏比例、默认全屏、控制台聚焦时 Space/方向键/L/Esc 快捷键隔离及 6 项 QA 边界回归测试,播放与录音均以 mock 隔离硬件)
- `config/pixi-mirror.toml` conda-forge 国内镜像加速模板(清华 → 中科大 → 官方回退),通过项目级 `.pixi/config.toml` 的 `[mirrors]` 生效

### Changed

- 快捷键隔离:原 `Space`/`Escape`/`Left`/`Right`/`L` 全局快捷键改为带控制台焦点守卫的窗口快捷键,配合输入框 `ShortcutOverride` 拦截,在控制台输入时不再触发播放、选区微调、循环或清选区

### Fixed

- 控制台修复 QA 回归项:无句子时 `next/prev` 不再误报旧选区;`pitch` 回报采用 spinbox 实际值;`play` 按视图实际夹取选区播放并拒绝越界起点/失败启动;`use` 拒绝空白子串并友好提示负序号越界;解析前检查引号配对(兼容末尾反斜杠与嵌套异种引号);工具栏/`set_console_visible`/`console show` 恢复控制台时统一同步勾选态并聚焦输入框

### Docs

- 同步 README(界面速览、控制台命令表、F11 与镜像说明)、usage、design、api、requirements、roadmap、development 文档

### Environment / 工程

- `pixi.toml` 新增 `[activation] env` 自动注入 `CONDA_OVERRIDE_CUDA=12.8`,并将 lock 中 ffmpeg 9.0.1 从带 `__cuda >=12.8` 约束的 CUDA 构建重锁为同版本 CPU 构建 `gpl_h5b1f16c_101`(及少量必要传递依赖 build/版本对齐,所有 URL 仍为官方 `conda.anaconda.org`,`channels = ["conda-forge"]` 不变);解决 pixi 0.87 预检先于 activation 导致无 CUDA 机器 `pixi run` 被拒的问题,实测清空 `CONDA_OVERRIDE_CUDA` 后 `pixi run` 与 `pixi lock --check` 均通过;conda 加速继续走 `.pixi/config.toml` 的 `[mirrors]` 下载重定向,Git `origin` 保持官方 GitHub 地址不变

### 计划中

- 基频分析移入工作线程并增加进度反馈(见 [roadmap](docs/roadmap.md) B-8)
- 支持 .ogg 加载,消除过滤器与加载器白名单不一致(B-4)
- 确定开源许可证

## [0.2.0] - 2026-08-31

### Added

- 文件列表多文件管理:会话内保留多个文件与录音(`[录音 n]`),点击切换并复用缓存的分析结果;重复导入同一文件直接切换,不重复分析
- 播放结束(含自然播完)后界面自动复位:按钮、播放头与位置标签
- 录音停止后的分析环节增加异常保护("分析失败"对话框)

### Changed

- 播放改为非阻塞:基于 `sd.OutputStream` 回调流 + 后台线程,UI 以 30 ms 定时器轮询播放位置;后台侧不触碰 Qt 对象
- `PitchView.set_data` 现在会重置当前选区(选区以秒存储,跨数据集无意义)
- 清理未使用的导入与死代码(旧播放定时器链路、`_draw_pitch_curve` 中未使用的临时 line item)

### Fixed

- 播放调用不存在的 `sd.Player` API:v0.1.0 点击"播放"必然抛 `AttributeError`,播放从未真正可用,已改用 `sd.OutputStream` 实现
- 选区播放时播放头越界不显示、位置标签偏大(时间二次叠加;`current_time` 统一为音频时间轴绝对时间)
- 重绘(缩放/切文件)后选区高亮不可见:场景清空后选区矩形未重新加入
- 播放头线在场景中重复 `addItem` / 移除未加入的 item(消除 Qt 告警与潜在崩溃)

### Docs

- 建立文档驱动文档集:README、docs/(requirements / design / api / usage / development / roadmap)、CHANGELOG

## [0.1.0] - 2026-08-24

首个可用版本。

### Added

- 音频文件加载:wav / flac(soundfile 原生)与 mp3 / m4a / aac(ffmpeg 转码 16 kHz 单声道),支持对话框多选与拖拽导入
- pYIN 基频提取(librosa)与自动频率轴适配(5%/95% 分位数 + 边距;搜索上限在 Unreleased 扩至 1000 Hz)
- 自绘音高曲线视图(QGraphicsView):发声段蓝色实线、未发声帧灰色虚线、时间/频率自适应网格
- 七档缩放(0.25×–16×):工具栏按钮、滑块、`Ctrl+滚轮`、`Ctrl+左键拖拽` 手势
- 时间选区:左键拖拽框选,支持"播放选区"右键菜单
- 播放与实时播放头、播放位置显示
- 麦克风录音(默认设备,16 kHz 单声道)并自动分析
- pixi 工程:Python 3.12–3.13、conda-forge ffmpeg、`run` 任务
- Windows 启动器:PySide6 Qt DLL 预加载(`python -m src.main`)

[Unreleased]: https://github.com/placeholder/voice_pitch_analyzer/compare/0.2.0...HEAD
[0.2.0]: https://github.com/placeholder/voice_pitch_analyzer/compare/0.1.0...0.2.0
[0.1.0]: https://github.com/placeholder/voice_pitch_analyzer/releases/tag/0.1.0
