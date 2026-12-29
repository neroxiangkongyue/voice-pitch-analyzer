# 架构与设计(Design)

> 状态:v0.2.0。描述系统的模块划分、数据流与关键技术决策。
> 架构或技术选型变化时须同步更新本文档与 [CHANGELOG.md](../CHANGELOG.md)。

## 1. 总体架构

单进程桌面应用,自上而下分为四层:

```
┌─────────────────────────── 入口层 ───────────────────────────┐
│ main.py — Windows DLL 预加载,调用 main_window.main()(全屏显示) │
├─────────────────────────── UI 层 ────────────────────────────┤
│ main_window.MainWindow      主窗口、左右分栏/全屏、快捷键编排、业务编排 │
│ pitch_view.PitchView        自绘曲线视图(选区/播放头/缩放手势) │
│ console_panel.ConsolePanel  控制台面板(日志着色/输入/历史/补全)│
│ console_commands.ConsoleController  纯逻辑命令解析与分发(不依赖 Qt)│
├────────────────────────── 算法层 ────────────────────────────┤
│ pitch_detector.extract_pitch / detect_frequency_range         │
├────────────────────────── 音频 IO 层 ────────────────────────┤
│ audio_loader.load_audio      文件加载(soundfile / ffmpeg)     │
│ audio_recorder.AudioRecorder 麦克风录音(sounddevice)          │
│ audio_player.AudioPlayer     播放(sounddevice)                │
└──────────────────────────────────────────────────────────────┘
```

依赖方向:`MainWindow` 创建并持有 `ConsoleController(self)` 与 `ConsolePanel(controller)`;`ConsolePanel` 只做输入与日志展示并调用 `controller.execute(line)`;`ConsoleController` 通过鸭子类型调用窗口上下文(`MainWindow` 或测试假上下文)的公开/既有方法完成任务,不 import PySide6,也不 import `main_window`(避免循环依赖)。`ConsolePanel` 与 `MainWindow` 单向依赖 `console_commands`。

## 2. 数据流

```
                ┌─────────── 导入 ────────────┐
   音频文件 ──▶ │ load_audio()                │──┐
   麦克风   ──▶ │ AudioRecorder.start/stop()  │  │ (samples: float32 单声道, sr)
                └─────────────────────────────┘  ▼
                                   ┌─────────────────────────────┐
                                   │ extract_pitch()             │
                                   │  librosa.pyin               │──▶ (times, f0, confidence)
                                   └─────────────────────────────┘            │
                                   ┌─────────────────────────────┐            ▼
                                   │ detect_frequency_range(f0)  │──▶ (fmin, fmax)
                                   └─────────────────────────────┘            │
                                                ┌─────────────────────────────┘
                                                ▼
                     MainWindow._docs: list[AudioDocument](音频+分析结果缓存)
                     MainWindow._doc 为激活文档,调用 PitchView.set_data()
                                                │
                                                ▼
                              PitchView._redraw():网格 + 曲线 + 选区 + 播放头
                                                ▲
   播放:AudioPlayer.play()(非阻塞,后台线程)              │
        UI 定时器(30 ms)轮询 player.current_time ────────┘
        (更新播放头与位置标签)
```

会话状态由 `AudioDocument` 列表承载:`MainWindow._docs` 持有全部已导入文档(音频样本 + 分析结果),`_doc` 指向当前激活文档。同一文件重复导入直接切换,不重复分析;切换文档时播放自动停止,选区重置(选区以秒存储,跨数据集无意义)。`PitchView` 只接收当前文档的引用用于绘制,不修改主窗口状态(缩放与选区播放通过调用 `parent._zoom_to_index` / `parent._start_playback` 反向联动,见 §4.5)。

## 3. 模块职责

| 模块 | 职责 | 不负责 |
| ---- | ---- | ------ |
| `src/main.py` | 在导入 PySide6 之前预加载 Qt DLL(见 §4.1);组装 `QApplication` 并进入事件循环 | 任何业务逻辑 |
| `src/main_window.py` | 界面搭建(75:25 左右分栏与默认全屏)、全局快捷键编排与焦点隔离、用户动作处理、多文档状态(`AudioDocument` 列表) | 绘制细节、音频算法 |
| `src/pitch_view.py` | 场景绘制(网格/曲线/选区/播放头)、鼠标与滚轮手势、`set_selection` 编程式选区接口、拖放转发 | 音频解码、分析 |
| `src/console_commands.py` | `parse_command_line` 分词(Windows 路径友好)、`ConsoleController` 命令表分发、`ConsoleCommandError` 友好错误 | Qt 控件、直接弹窗或触碰音频硬件细节 |
| `src/console_panel.py` | 控制台 UI(只读着色日志 `QTextBrowser`、输入 `QLineEdit`、Up/Down 历史、Tab 补全、`ShortcutOverride` 拦截) | 具体命令业务语义(委托给 `ConsoleController`) |
| `src/pitch_detector.py` | pYIN 基频估计、显示频率范围估计 | 界面 |
| `src/audio_loader.py` | 按扩展名分发:wav/flac 用 soundfile;mp3/m4a/aac 调 ffmpeg 转 16 kHz 单声道临时 wav | 录音、播放 |
| `src/audio_recorder.py` | sounddevice `InputStream` 回调式采集,聚合为 float32 数组 | 播放、文件 IO |
| `src/audio_player.py` | `sd.OutputStream` 回调播放指定片段,后台线程等待结束并释放资源;维护 `current_time` 供 UI 轮询 | UI(经轮询解耦) |

## 4. 关键技术决策

### 4.1 Windows DLL 预加载(`main.py`)

在 `import` 任何 PySide6 模块**之前**,用 `ctypes.WinDLL` 以 `LOAD_WITH_ALTERED_SEARCH_PATH (0x8)` 依次预加载 `Qt6Core.dll`、`Qt6Gui.dll`、`Qt6Widgets.dll`,并把 PySide6 包目录加入 `PATH` 与 `os.add_dll_directory`。

原因:pixi/conda 环境下 Python 对 Qt DLL 的搜索顺序偶发失败(找不到 Qt6Core.dll),显式预加载绕开该问题。因此**必须以 `python -m src.main` 方式启动**,直接运行 `main_window.py` 会绕过预加载。

### 4.2 音频解码策略(`audio_loader.py`)

- `soundfile`(libsndfile)原生支持 wav/flac,直接读取并混为单声道,**保留原始采样率**。
- mp3/m4a/aac 由外部 `ffmpeg` 进程转码为 **16 kHz 单声道**的临时 wav(`原文件名.tmp.wav`,60 s 超时,finally 中删除)后读取。
- ffmpeg 依赖由 pixi 从 conda-forge 安装进环境,保证 `PATH` 可用。
- 统一输出 `float32` 单声道 numpy 数组,后续算法与播放不再关心来源差异。

### 4.3 基频算法:`librosa.pyin`(`pitch_detector.py`)

- 选择 pYIN:概率化的 YIN,对单声道人声基频估计准确且自带**逐帧发声置信度**,可直接用于区分发声/未发声帧,无需额外的 VAD。
- 参数:默认 `fmin=50 Hz`、`fmax=1000 Hz`(50–1000 Hz 覆盖含女声/假声在内的人声基频,避免 494 Hz 以上高音被截断)、`frame_length=1024`(`ANALYSIS_FRAME`,约 64 ms 窗口)、`hop_length=None` 时取 `ANALYSIS_HOP=256`(约 16 ms 帧移 @16 kHz)。
- 输出 `f0` 中 `NaN` 表示该帧未检出音高;`voiced_confidence` 为 0–1 置信度。
- 显示范围估计 `detect_frequency_range`:取有效 F0 的 5%/95% 分位数,加 10% 边距,夹取在 [50, 2000] Hz,避免离群值撑爆纵轴;无有效数据时回退 (50, 500)(显示兜底,不影响 pYIN 搜索范围)。
- 磁盘缓存 `extract_pitch_cached(filepath, audio, sr, fmin=50.0, fmax=1000.0)` 透传搜索范围给 `extract_pitch`;缓存文件路径 `_cache_file_for` 的 key 纳入 `sr`、分析帧参数与实际 `fmin`/`fmax`,版本串为 `v3`(旧 v2/500 Hz 上限缓存不会误命中)。

### 4.4 渲染:Qt Graphics View 自绘(`pitch_view.py`)

- 未使用 pyqtgraph 的 PlotWidget(pyqtgraph 仅作为依赖保留并设置全局背景色),而是基于 `QGraphicsView` + `QGraphicsScene` 自绘。原因:需要高度自定义的交互——左键拖拽选区、`Ctrl+拖拽`手势缩放、自绘播放头与自适应网格,PlotDataItem 的默认交互模型不够贴合。
- 坐标换算:视图内预留边距(左 60 / 上 30 / 右 20 / 下 30 px)得到绘图区 `_view_rect`;时间→x、频率→y 均为线性映射,`显示时长 = 总时长 ÷ zoom`。
- 缩放档位固定为 `[0.25, 0.5, 1, 2, 4, 8, 16]`,主窗口滑块索引与该表对齐。
- 网格自适应:缩放 ≥4 → 0.1 s 步长,≥2 → 0.5 s,否则 1 s;频率步长按量程取 25/50/100 Hz。
- 曲线:发声帧用蓝色 `QGraphicsPolygonItem` 折线;未发声帧(含低置信度帧)画在 `fmin` 高度的灰色虚线折线上,提示"此处有帧但无声"。
- 数据量:每次缩放/数据变更全量重绘场景;当前实现为逐帧折线,未做降采样(见 roadmap)。

### 4.5 缩放联动模型

`PitchView` 缩放手势(`Ctrl+滚轮`、`Ctrl+拖拽`)不自行改状态,而是回调 `parent._zoom_to_index(index)`,由 `MainWindow` 统一更新滑块、倍率标签和视图,保证所有缩放入口(按钮/滑块/手势)状态一致。

### 4.6 播放模型:回调流 + 后台线程 + UI 定时轮询

`AudioPlayer.play()` 立即返回:为片段创建 `sd.OutputStream`(512 帧/块,16 kHz 下约 32 ms)并以 PortAudio 回调喂数据,回调内逐块推进 `current_time`(音频时间轴绝对秒数),片段播完或被停止时抛 `CallbackStop`;一个守护线程等待流结束并负责 `stop()/close()` 清理。`stop()` 置位停止标志并 join 该线程(至多 0.5 s),返回时资源必然已释放、`is_playing` 必为 False。

UI 侧由 `MainWindow._on_play_tick`(30 ms `QTimer`)轮询 `is_playing` / `current_time`,在 **UI 线程内**更新播放头与位置标签,并在检测到播放结束(含自然播完)后复位按钮。PortAudio 回调线程与等待线程都不触碰任何 Qt 对象,规避跨线程 UI 调用。

播放头时间统一计算为 `t = self._player.current_time + self._play_offset`:
- 普通文档播放 `_start_playback(start, end)` 传 `start` 给 `AudioPlayer.play`,其 `current_time` 已是绝对时间,因此 `_play_offset = 0.0`;
- 回听录音 `_play_take` 从 `start=0.0` 播整个录音 buffer,设 `_play_offset = take.anchor`,使播放头落在黄线所在的 `anchor ~ anchor+duration` 区间;
- `_reset_play_ui()` 始终把 `_play_offset` 归零,避免下次普通播放残留偏移。

> v0.1.0 的实现调用的是并不存在的 `sd.Player` API(点击播放必然抛 `AttributeError`,播放从未真正工作),且在 UI 线程内同步轮询阻塞事件循环;v0.2.0 一并修正。

### 4.7 录音模型与叠加回听(`RecordedTake`)

`AudioRecorder` 用 sounddevice `InputStream`(16 kHz、单声道、blocksize 4096)回调采集,回调内仅做 `copy()` 入 list(音频线程内不做重活);`stop()` 时拼接并混为单声道 `float32` 返回。

- **无激活文档**:分析后作为独立 `AudioDocument`(`[录音 n]` 标题,计数用 `_recording_counter`)加入 `_docs` 并激活;不进入 `_takes`。
- **有激活文档**:分析(`extract_pitch(audio, sr)` 默认 50–1000 Hz)后将 `times + anchor` 传给 `PitchView.add_overlay` 画黄线,并把原始 `audio`、`sr`、落点 `anchor` 和时长 `duration` 封装为 `RecordedTake` 追加到 `MainWindow._takes`。`_takes` 与 `PitchView` 的 overlay 严格一一对应(`len(_takes) == pv.overlay_count()`),叠加编号直接取 `len(self._takes)`(从 1 连续,不受独立文档计数器影响)。
- **不变量同步**:`PitchView.set_data()` 会清空 overlays,故 `_activate_document` 同步 `self._takes.clear()`;`_on_clear_overlays` 也无条件清空 `self._takes`。
- **回听播放**:`_play_take(index=None)`(`index` 从 1 计,`None` 表示最近一次,越界/无录音返回 False 并写状态栏)直接调用 `self._player.play(take.audio, take.sr, start=0.0, end=None, loop=self._loop_enabled)`——回听的是原始未变调音频,不调用 `_playback_audio()` 的重合成变调;成功时复用 `_play_timer` 与 `_play_btn`「停止」状态,异常或返回 False 时 `_reset_play_ui()` 并按异常类型弹窗/状态栏提示。`PitchView.add_overlay` 会把超出底稿末尾的时间轴长度扩展到 overlay 末尾,并在重绘时把 overlay 的发声段纳入纵轴自适应范围。

### 4.8 会话内多文档模型(B-3)

`MainWindow` 以 `AudioDocument` dataclass 承载一个"文档":标题、音频样本、采样率、分析结果(times/f0/confidence)与频率轴范围(fmin/fmax)、文件路径(录音为空串)。`_docs` 列表保存会话内全部文档;文件列表控件项通过 `Qt.ItemDataRole.UserRole` 数据持有对应文档引用。

- 加载已存在的路径时不重复分析,直接切换(`_load_file` 去重);
- 录音停止后生成 `[录音 n]` 文档入列并激活,因此录音结果在会话内可随时切回;
- 切换文档(`_activate_document`)复用缓存分析结果、仅重绘视图,并复位缩放(1×)、选区与播放状态;
- 所有文档仅存在于内存,不持久化。

### 4.9 默认全屏与左右分栏布局(全屏 + 控制台并存)

- **默认全屏**:`main_window.main()` 调用 `win.showFullScreen()`(而非 `show()`),启动即全屏;`MainWindow.toggle_fullscreen(force: bool | None = None) -> bool` 统一处理切换/显式进入/退出,记录进入全屏前的最大化状态并在退出时恢复(`showMaximized()` 或 `showNormal()`)。`F11` 快捷键与 `fullscreen [on|off]` 命令都调用该方法。
- **左右分栏**:原 `central` 内容移入左侧容器 `_left_container`,与右侧 `ConsolePanel` 一起放进 `QSplitter(Qt.Horizontal)`(`_main_splitter`)作为中央部件的子部件;`setStretchFactor(0, 3)` / `setStretchFactor(1, 1)` 设定 3:1 拉伸权重,`_main_splitter.setChildrenCollapsible(False)` 配合右侧面板 `setMinimumWidth(280)` 防止拖窄消失。窗口显示后通过 `QTimer.singleShot(0, self._apply_initial_splitter_sizes)` 按实际宽度设置 `sizes = [75%, 25%]`(若右侧面板因 280px 最小宽度导致小窗口下比例略高,属正常保护)。
- **可恢复隐藏**:控制台可通过面板"隐藏"按钮、`console hide|show|toggle` 命令、工具栏可勾选按钮"控制台"或全局 `Ctrl+J` 快捷键切换。所有显隐入口(包括 `set_console_visible(bool)`)都同步工具栏按钮勾选态:隐藏前若焦点位于控制台内则把焦点交还给 `_pv`(焦点在工具栏按钮上时不抢焦点);显示时统一自动聚焦命令输入行。这样无论通过按钮、`Ctrl+J` 还是 `console show` 恢复,随后按 Space 都只会输入空格而不会误关控制台。

### 4.10 快捷键焦点隔离(双层防护)

主窗口的全局快捷键(`Space` 播放切换、`Left/Right` 选区微调、`L` 循环、`Escape` 清选区、`Up`/`Down` 升降调 ±1 st)若直接注册为默认上下文 `QShortcut`,在控制台输入框聚焦时可能抢占按键或误触发槽函数。本设计采用**两层防护**:

1. **槽函数焦点守卫**:`_setup_shortcuts` 把所有快捷键存入 `self._shortcuts` 并通过 `_bind_shortcut` 包装回调;非 `allow_in_console` 的快捷键在触发时先检查 `_console_has_focus()`(`QApplication.focusWidget()` 是否为 `input_edit` 或其祖先属于 `_console_panel`),若是则直接返回不执行。该层保证即使按键事件绕过 Qt 的 `ShortcutOverride` 过滤(如测试框架直接发送 `KeyPress`),也绝不会产生副作用。
2. **输入框 `ShortcutOverride` 放行与事件拦截**:`ConsolePanel.eventFilter` 对输入框收到的 `QEvent.ShortcutOverride` 中属于 `Space / Left / Right / L / Escape / Up / Down` 的按键调用 `event.accept()` 并返回 `True`,使 Qt 不再走全局快捷键派发,而是把普通 `KeyPress` 交给输入框(控件自身 `eventFilter` 再把 `Up`/`Down` 映射到 `_history_prev()`/`_history_next()` 并消费掉)——因此 `Left`/`Right` 正常移动光标、`Up`/`Down` 只翻历史命令、空格与 `L` 正常输入文本,`Escape` 不清选区,主窗口的 ±1 st 变调槽也不会触发。移开控制台焦点后,`Up`/`Down` 经 `_bind_shortcut` 绑定调用 `step_pitch(±1.0)` 调整变调。
3. **例外**:`F11`(全屏)与 `Ctrl+J`(控制台开关)设置 `allow_in_console=True`,在控制台聚焦时依然可用,避免用户"困在全屏/找不到控制台"。

### 4.11 控制台命令分发与 Windows 路径解析

- **纯逻辑与 UI 分离**:`ConsoleController` 不 import PySide6,`execute(line) -> str` 成功返回结果文本、失败抛出携带中文友好信息的 `ConsoleCommandError`。UI 层 `ConsolePanel.run_command` 捕获 `ConsoleCommandError` 与其他异常并写入对应颜色日志,不会把异常抛出到 Qt 事件循环导致崩溃。测试可直接用假上下文做无 Qt 单测,也可在 offscreen `QApplication` 下测真实窗口。
- **命令表驱动**:`CommandSpec(name, aliases, usage, summary, handler)` 集中声明规范名、别名、用法示例与处理函数;`help`、`?` 与 Tab 补全(`command_names()` / `completions(prefix)`)全部由同一张表生成,新增命令只需加一条 `CommandSpec` 和对应 `_cmd_*` 方法,不会遗漏帮助或补全。
- **Windows 路径分词**:POSIX 模式 `shlex.split` 会把未加引号路径中的 `\` 当转义符吞掉,且会把 `"D:\dir\"` 末尾反斜杠解析成转义引号。`parse_command_line` 先用状态机检查引号配对(忽略另一种引号内的字符、不把 `\` 当引号转义符),再用 `shlex.shlex(line, posix=False)` 配合 `whitespace_split=True`、`commenters=""`(文件名可含 `#`)分词并剥离成对的首尾引号,既拦截 token 中段混入的未闭合引号,又保留中文/空格路径与原始反斜杠。

### 4.12 pixi 下载加速:保留 channels URL + `[mirrors]` 重定向

- `pixi.lock` 中记录了包的完整 URL(`https://conda.anaconda.org/conda-forge/...`)。若把 `pixi.toml` 的 `channels` 改为镜像 URL,会使 lock 中 channel 来源失配并触发重新求解。
- pixi 支持在 **`config.toml`**(而非 `pixi.toml`)中配置 `[mirrors]`,在下载与仓库元数据请求阶段把 `https://conda.anaconda.org/conda-forge` 重定向到镜像列表(清华 → 中科大 → 官方源回退),同时保持 manifest 的 `channels` 和 `pixi.lock` 内容完全不变。
- 仓库提交模板 `config/pixi-mirror.toml`,本机复制为项目级 `.pixi/config.toml` 即生效(`.pixi/` 被 gitignore,不污染提交);已用 `pixi config list mirrors`、`pixi lock --dry-run`(`lock file would not change`)与 `pixi install --locked` 验证兼容。PyPI 加速继续由 `pixi.toml` 原有 `[pypi-options]` 提供。Git `origin` 保持官方 GitHub 地址不变。

### 4.13 无 CUDA 主机的 `__cuda` 约束规避

- `pixi.toml` 配置 `[activation] env = { CONDA_OVERRIDE_CUDA = "12.8" }`,为激活后的子进程统一注入 `CONDA_OVERRIDE_CUDA=12.8`(在 CUDA ≥12.8 开发机上同样兼容,分析/播放均用 CPU)。
- **关键机制限制**:pixi 0.87 的 `pixi run` 主机预检在激活环境之前执行,只读取父进程环境变量检测 `__cuda`;若本机驱动报告 `__cuda=12.0` 而 lock 中 ffmpeg 包记录含 `constrains: __cuda >=12.8`,预检会在 `[activation] env` 生效前直接报错。仅写 activation env 无法通过该预检。
- 因此 lock 中 ffmpeg 保持 `9.0.1` 版本不变,但构建从 CUDA 变体 `_900` 重锁为 CPU 构建 `gpl_h5b1f16c_101`(`constrains` 不含 `__cuda`)。CPU ffmpeg 的 `constrains` 预检不再触发,激活后子进程又能拿到 `12.8` 覆盖值;`pixi.lock` 包下载 URL 仍为官方 conda-forge,镜像继续通过 `.pixi/config.toml` 的 `[mirrors]` 透明重定向。

## 5. 状态与生命周期

- 应用生命周期:进程启动 → `main.py` 预加载 DLL → `MainWindow.__init__` 构建左右分栏与控制台、`singleShot(0)` 设定 75:25 初始宽度 → `main()` 调用 `win.showFullScreen()` → 事件循环。
- 会话状态:`_docs` 中的所有文档(音频 + 分析结果)仅在内存中,**不持久化**;关闭即丢弃(录音结果当前也无法导出,见 roadmap)。
- 一次性音频资源:`sd.OutputStream` 每次播放新建、播完由等待线程关闭;录音流每次录音新建、停止即关闭。

## 6. 错误处理约定

- 文件加载:异常在 `MainWindow._load_file` 捕获 → `QMessageBox.critical("加载失败")` + 状态栏提示。
- 录音启动:异常捕获 → `QMessageBox.critical("录音失败")`。
- 不支持的扩展名:`load_audio` 抛 `ValueError`,同上路径呈现。
- ffmpeg 失败(未安装/转码超时):`subprocess.CalledProcessError` / `TimeoutExpired` 沿用同一路径。
