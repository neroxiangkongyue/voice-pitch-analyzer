# 模块 API 参考(API Reference)

> 状态:v0.2.0。按模块列出公开(被跨模块使用)的函数与类。任何签名或行为变化须同步更新本文档与 [CHANGELOG.md](../CHANGELOG.md)。
> 以 `src/` 下实际代码为准,本文档描述其当前行为(包括已知怪癖,均以 ⚠ 标注)。

## audio_loader.py

### `load_audio(filepath: str) -> tuple[np.ndarray, float]`

加载音频文件,返回 `(samples, sample_rate)`。

| 参数 | 说明 |
| ---- | ---- |
| `filepath` | 音频文件路径 |

- 返回:`samples` 为 **float32 单声道** numpy 数组(多声道已平均混音);`sample_rate` 为采样率(Hz)。
- 扩展名分发(不区分大小写):
  - `.wav` / `.flac`:soundfile 直接读取,保留原始采样率;
  - `.mp3` / `.m4a` / `.aac`:调用系统 `ffmpeg` 转码为 16 kHz 单声道临时 wav(`<原路径>.tmp.wav`)后读取,超时 60 s,临时文件在 `finally` 中删除;
  - 其他扩展名:抛出 `ValueError("Unsupported audio format: <ext>")`。

## pitch_detector.py

### `extract_pitch(audio, sr, frame_length=1024, hop_length=None, fmin=50.0, fmax=1000.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]`

pYIN 基频提取,返回 `(times, f0, voiced_confidence)`。

| 参数 | 默认 | 说明 |
| ---- | ---- | ---- |
| `audio` | — | float32 单声道样本 |
| `sr` | — | 采样率 |
| `frame_length` | `ANALYSIS_FRAME`(1024) | pYIN 帧长(样本数) |
| `hop_length` | `ANALYSIS_HOP`(256,约 16 ms @16 kHz) | 帧移;为 None 时统一取该常量 |
| `fmin` | 50.0 | 基频搜索下限(Hz) |
| `fmax` | 1000.0 | 基频搜索上限(Hz),默认覆盖至 1000 Hz 避免女声/假声高音截断 |

- `times`:每帧中心时间(s);`f0`:每帧基频,未发声/未检出帧为 `NaN`;`voiced_confidence`:0–1 发声置信度。

### `extract_pitch_cached(filepath, audio, sr, fmin=50.0, fmax=1000.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]`

带磁盘缓存的 `extract_pitch`:前三个位置参数保持兼容,可选 `fmin`/`fmax` 透传给 `extract_pitch` 并纳入缓存 key。缓存文件名由 `_cache_file_for(filepath, sr, fmin=50.0, fmax=1000.0) -> str` 生成,哈希 key 包含绝对路径(小写)、mtime_ns、文件大小、`sr`、分析采样率/hop/frame、`fmin`/`fmax` 与版本串 `v3`;因此不同搜索范围生成不同缓存文件,也不会命中旧的 v2 缓存。

### `detect_frequency_range(f0, _audio_length) -> tuple[float, float]`

根据检测结果估计曲线显示的频率范围 `(low, high)`。

- 取有效 F0(非 NaN)的 5%/95% 分位数,加量程 10% 的边距,夹取在 [50, 2000] Hz。
- 无有效帧时返回 `(50.0, 500.0)`。
- ⚠ 第二个参数 `_audio_length` 当前未使用(保留占位)。

## audio_recorder.py

### `class AudioRecorder(sr: int = 16000)`

麦克风录音器。属性 `is_recording: bool` 只读。

| 方法 | 行为 |
| ---- | ---- |
| `start() -> None` | 清空缓冲,打开 `sd.InputStream`(单声道、`blocksize=4096`)并启动;已在录音时静默返回 |
| `stop() -> tuple[np.ndarray, int]` | 停止并关闭流,拼接缓冲、混为单声道 float32,返回 `(samples, sr)`;未录到数据返回 `(空数组, sr)` |
| `get_default_device() -> str` *(静态)* | 返回默认输入设备名;查不到返回 `"default"` |

## audio_player.py

### `class AudioPlayer`

非阻塞音频片段播放器:基于 `sd.OutputStream` 回调喂数据,后台线程等待播放结束并释放资源;界面层用定时器轮询状态,后台侧不触碰任何 Qt 对象。

| 成员 | 行为 |
| ---- | ---- |
| `play(audio, sr, start=0.0, end=None, loop=False) -> bool` | **立即返回**,播放 `audio[start*sr : end*sr]` 片段(end 为 None 时播到结尾;`loop=True` 循环该片段直到 `stop()`)。先停止旧播放;空片段返回 `False`;设备启动失败时抛出异常并复位状态;成功启动流返回 `True`。每块(512 帧,16 kHz 下约 32 ms)更新一次 `current_time` |
| `stop() -> None` | 置位停止标志(下一回调块抛 `CallbackStop`),并等待后台线程退出(至多 0.5 s);返回时资源已释放、`is_playing` 必为 False。无播放时幂等 |
| `is_playing: bool` | 是否正在播放(只读) |
| `current_time: float` | 当前播放位置,**音频时间轴上的绝对秒数**(`start + 已播放时长`;只读) |

## pitch_view.py

### `class PitchView(QGraphicsView)`

自绘音高曲线视图。

**信号**

| 信号 | 参数 | 触发时机 |
| ---- | ---- | -------- |
| `selection_changed` | `(start_time: float, end_time: float)` | 左键拖拽选区释放后,或调用 `set_selection` / `nudge_selection` / `clear_selection` 改变选区后 |

**公开方法**

| 方法 | 行为 |
| ---- | ---- |
| `set_data(times, f0, confidence, fmin, fmax)` | 设置分析结果与频率轴范围,全量重绘;**同时清空当前选区**(选区以秒存储,跨数据集无意义)。`times` 为空时以 `帧数 × 帧间隔` 推断时长 |
| `set_title(title: str)` | 设置视图左上角标题文本 |
| `set_zoom(zoom: float)` | 设置缩放倍率并重绘;显示时长 = 总时长 ÷ zoom |
| `set_playhead(time_val: float)` | 更新播放头位置;`time_val < 0` 隐藏播放头 |
| `set_selection(start: float, end: float \| None = None) -> None` | 编程式设置时间选区或单点标记(秒):`end=None` 或 `start==end` 表示单点标记;起止均夹取到 `[0, duration]`,若 `start > end` 则交换;重置句游标 `_sentence_cursor=-1`,调用 `_redraw()` 重绘选区并发出 `selection_changed(s, e)`。外部代码不应直接改 `_selection_start` 私有字段 |
| `clear_selection() -> None` | 清除选区/标记并重置为 `(-1, -1)`,发出 `selection_changed` |
| `set_zoom_to_range(t0: float, t1: float) -> None` | 将时间范围 `[t0, t1]` 缩放到绘图区,并通过 `parent._on_custom_zoom` 同步主窗口缩放标签/滑块 |
| `ensure_visible(t: float) -> bool` | 平移视图窗口使时间点 `t` 可见,返回是否发生了平移 |
| `setDragAccept(enabled: bool)` | 开关拖放接受 |
| `selection_start_time() -> float` / `selection_end_time() -> float` | 返回当前选区起止时间;无选区时为 `-1.0` |

**交互行为**

| 手势 | 行为 |
| ---- | ---- |
| 左键拖拽 | 框选时间区间(半透明蓝),释放后发 `selection_changed` |
| `Ctrl + 滚轮` | 缩放 +1 / −1 档,经 `parent._zoom_to_index()` 联动 |
| `Ctrl + 左键拖拽` | 水平拖拽手势缩放,吸附到最近档位 |
| 右键 | 存在选区时弹出"播放选区"菜单 |
| 拖放文件 | 转发给 `parent._load_file()` |

**模块级函数**

- `frame_dt(times) -> float`:返回相邻帧时间的中位间隔;少于 2 帧时返回 0.01。

⚠ 视图内部假定 `parent`(即 `MainWindow`)具有 `_zoom_to_index`、`_start_playback`、`_load_file` 等成员,存在双向耦合(见 [roadmap](roadmap.md) B-7)。

## console_commands.py

纯逻辑控制台命令解析与分发模块,**不 import PySide6 / Qt**,可在无 GUI 环境下直接单测。`window` 上下文可以是 `MainWindow`,也可以是具备相同接口的测试替身。

### `class ConsoleCommandError(Exception)`

携带面向用户的中文错误信息的异常。命令参数数量/格式错误、状态不满足(如未加载音频执行 `play`)、未知命令等均抛出此异常,而不是让底层异常直接冒泡到界面。

### `parse_command_line(line: str) -> list[str]`

把一行命令字符串解析为 token 列表。分词前先用引号配对状态机检查全行:双引号内的单引号、单引号内的双引号不切换外层引号状态,反斜杠不转义引号(因此 `"D:\folder\"` 末尾反斜杠不会吞掉闭合引号);存在未闭合的单/双引号(包括引号嵌在 token 中段的情况)立即抛出 `ConsoleCommandError`。随后使用 `shlex.shlex(posix=False)` + `whitespace_split=True` + `commenters=""` 分词,保留 Windows 路径中的反斜杠并支持 `#` 字符,最后剥除成对的首尾单/双引号。空白行返回 `[]`。

### `CommandSpec` (dataclass, frozen)

字段:`name: str`(规范名)、`aliases: tuple[str, ...]`(别名元组,可为空)、`usage: str`(用法示例)、`summary: str`(简短说明)、`handler: Callable[[list[str]], str]`(参数列表处理函数);属性 `all_names` 返回 `(name, *aliases)`。

### `class ConsoleController(window: Any)`

**方法**

| 方法 | 行为 |
| ---- | ---- |
| `execute(line: str) -> str` | 解析并执行一行命令(命令名不区分大小写);空行返回 `""`;成功返回结果文本;失败抛出 `ConsoleCommandError` |
| `command_names() -> list[str]` | 返回全部规范名与别名组成的排序列表(共 34 个名字,覆盖 24 个规范命令) |
| `completions(prefix: str) -> list[str]` | 返回以 `prefix`(不区分大小写)为前缀的命令名/别名候选,用于 Tab 补全 |
| `help_text(topic: str \| None = None) -> str` | 生成全部命令对齐帮助表,或指定命令(规范名/别名)的单条帮助;未知主题抛 `ConsoleCommandError` |

支持的全部命令:`help`(`?`)、`open`(`load`)、`files`(`ls`)、`use`、`play`(`p`)、`stop`、`sel`、`mark`、`clear`(`unsel`)、`prev`、`next`、`loop`、`zoom`、`pitch`、`rec`(`record`)、`play-take`(`ptake`)、`takes`、`clear-overlay`(`clean`)、`seek`、`focus`、`status`(`info`)、`fullscreen`、`console`、`quit`(`exit`)。具体参数与示例见 [usage §7.2](usage.md)。

命令边界行为约定:
- `prev` / `next` 依据 `window._step_sentence(delta) -> bool` 的成功标志判断;无可用句子时返回 `"没有可用的句子"`,不拿旧选区冒充新选区。
- `pitch <数值>` 设绝对半音;`pitch up [步长]` / `pitch down [步长]` 在 spinbox 当前值上 ±步长(默认 1.0,步长非数、非有限、≤0 或结果超出 `[-12, 12]` 抛 `ConsoleCommandError`);`pitch reset` / `pitch orig` 归 0。所有形式都在 `setValue` 后读取 `_pitch_spin.value()` 生成统一回报文本,避免银行家舍入误差。
- `play-take [序号]`(别名 `ptake`)序号从 1 起,省略或 `0` 表示最近一次;非整数串、负数或超出 `[1, len(_takes)]` 抛带现有叠加数量的 `ConsoleCommandError`;无叠加录音也抛 `ConsoleCommandError`。成功调用 `window._play_take(index)`(返回 `False` 时转为 `ConsoleCommandError`),返回 `已回听录音 #n（落点 x.xx s，时长 y.yy s）` 格式文本。`takes` 返回叠加录音序号/落点/时长列表,空列表时提示可用 `rec` 录音。
- `play [start [end]]` 以 `pv.set_selection` 后视图实际的选区起止时间与视图有效时长为准;起点夹取后到达/超出视图有效末尾、区间为空、或无参起点位于末尾时抛 `ConsoleCommandError`;若 `window._start_playback` 返回 `False` 也抛出 `ConsoleCommandError` 而不假报成功。
- `use` 的查询串先去空白,空串立即抛 `ConsoleCommandError`;带 `+`/`-` 号的整数按序号处理,越界(含负序号)提示有效序号范围。
- `console hide|show|toggle` 调用 `set_console_visible`:显示时聚焦命令输入框并同步工具栏勾选态,隐藏时不抢工具栏焦点。

## console_panel.py

### `class ConsolePanel(QWidget)`

右侧控制台 UI 面板。上方为只读 `QTextBrowser` 日志(等宽字体、浅灰白底),下方为 `>` 提示符与 `QLineEdit` 输入框,顶部标题栏右侧带"隐藏"按钮。

| 成员 | 说明 |
| ---- | ---- |
| `command_executed: Signal(str, bool)` | 一次非空命令执行结束后发出,参数为 `(command_line, ok)` |
| `hidden: Signal` / `shown: Signal` | 面板 `hideEvent` / `showEvent` 时发出,供主窗口同步工具栏勾选状态 |
| `input_edit -> QLineEdit` (只读属性) | 命令输入框控件 |
| `log_view -> QTextBrowser` (只读属性) | 只读日志控件 |
| `append_message(text: str, level: str = "normal") -> None` | 追加日志并按级别着色(`normal` / `success` / `error` / `echo` / `info`),HTML 自动转义、保留换行并滚动到底部 |
| `run_command(line: str) -> str` | 记录历史、蓝色回显 `> line` 并调用 `controller.execute`;成功追加结果日志并返回结果字符串,失败捕获 `ConsoleCommandError` 与兜底异常、以 `error` 颜色写入日志并返回 `""`,绝不向 Qt 事件循环抛异常 |
| `focus_input() -> None` | 将键盘焦点设置到输入框 |

**键盘与焦点行为**

- `Enter`(`returnPressed`):清空输入框并执行当前内容;
- `Up` / `Down`:在命令历史中后退/前进(相邻重复命令去重,回到最新位置时恢复未提交的草稿);
- `Tab`:对首个 token(命令名)做前缀补全,多个匹配时补公共前缀并打印候选列表;
- 对输入框的 `ShortcutOverride` 事件拦截 `Space / Left / Right / L / Escape / Up / Down` 并 `accept()`,配合 `MainWindow` 的槽函数焦点守卫,实现双层快捷键隔离。

## main_window.py

### `class MainWindow(QMainWindow)`

主窗口。会话状态由 `AudioDocument` 列表承载:`_docs` 保存所有已导入文档(音频 + 分析结果),`_doc` 为当前激活文档;切换文档复用缓存分析结果,不重新计算。叠加录音回听由 `_takes: list[RecordedTake]` 承载,与 `PitchView` 的 overlays 一一对应。

**`AudioDocument`(dataclass)**

字段:`title`(显示标题)、`audio`(float32 单声道)、`sr`、`times` / `f0` / `confidence`(分析结果)、`fmin` / `fmax`(频率轴范围)、`path`(文件路径;录音为空串)。

**`RecordedTake`(dataclass)**

字段:`audio: np.ndarray`(原始录音音频)、`sr: int`、`anchor: float`(叠加落点秒数)、`duration: float`(录音时长秒数)。回听播放从 `start=0.0` 播该音频,播放头加上 `_play_offset = anchor` 对齐黄线。

**对子视图回调暴露的成员**(被 `PitchView` 直接调用,构成耦合面):

- `_zoom_to_index(idx: int)`:统一缩放入口,更新滑块、倍率标签并转发 `PitchView.set_zoom`;
- `_start_playback(start, end=None) -> bool`:非阻塞播放当前文档的 `[start, end)` 区间(end ≤ 0 或 None 时播放全部),先把 `_play_offset` 设为 `0.0`;成功启动流后返回 `True` 并启动 30 ms 轮询定时器;无文档、空区间或设备启动失败时复位播放界面并返回 `False`;
- `_load_file(path: str)`:已加载过的路径直接切换文档;新路径执行 加载 → 分析 → 入列 → 激活;失败弹窗。

**其他槽/事件与方法**

| 成员 | 行为 |
| ---- | ---- |
| `_on_open_file()` | 文件对话框(多选),逐个 `_load_file` |
| `_add_document(doc)` | 追加文档到列表并激活;首次加载时移除列表占位项 |
| `_activate_document(doc)` | 停止播放、清空 `_takes`(因 `pv.set_data` 清空 overlays)、刷新视图与状态栏、缩放复位到 1×(选区由 `set_data` 重置) |
| `_on_file_selected(item)` | 点击文件列表项,切换到对应文档(复用缓存分析结果) |
| `_on_toggle_record()` | 录音开始/停止切换;停止后用默认 `fmin/fmax` 自动分析:有文档时 `times+anchor` 叠加黄线并追加 `RecordedTake` 到 `_takes`(编号 `len(_takes)`,状态栏提示可回听);无文档时仍以 `[录音 n]` 独立文档入列并激活 |
| `_on_clear_overlays()` | 清空视图 overlays 并无条件清空 `_takes`,清空后新叠加编号重新从 `#1` 开始 |
| `_play_take(index: int \| None = None) -> bool` | 回听第 `index` 条叠加录音(1 起始,`None` 为最近一条);越界/无录音在状态栏提示并返回 `False`(不弹窗)。播放调用 `_player.play(take.audio, take.sr, start=0.0, end=None, loop=self._loop_enabled)`,为原始音调不随变调;设 `_play_offset = take.anchor`,启动 30 ms `_play_timer` 并把播放按钮设为「停止」;播放未启动或异常时 `_reset_play_ui()`(异常另弹「播放失败」框)并返回 `False` |
| `_play_take_btn` | 工具栏「回听录音」按钮(位于「清空录音曲线」右侧),点击调用 `_play_take(None)` |
| `step_pitch(delta_st: float) -> None` / `reset_pitch() -> None` | 在 `_pitch_spin` 当前值基础上加 `delta_st`(夹在 `minimum() ~ maximum()`,即 −12 ~ 12)后 `setValue`;`reset_pitch` 设 `0.0`。复用 `_on_pitch_shift_changed` 同步设置、QSettings、比例标签与曲线 |
| `_pitch_down_btn` / `_pitch_reset_btn` / `_pitch_up_btn` | 控制栏变调 spinbox 旁的紧凑「降调」「原调」「升调」按钮(固定高 28、宽 50),分别触发 `step_pitch(-1.0)`、`reset_pitch()`、`step_pitch(1.0)` |
| `_on_toggle_play()` | 播放/停止切换;播放时播选区(无选区播全部)。回听中按播放/停止会先走 `_stop_playback()` 停止 |
| `_stop_playback()` / `_reset_play_ui()` | 停止播放并复位按钮、播放头与位置标签;`_reset_play_ui` 同时将 `_play_offset` 归零 |
| `_on_play_tick()` | 30 ms 定时轮询:用 `t = _player.current_time + _play_offset` 更新 `pv.set_playhead(t)`、`pv.ensure_visible(t)` 与 `_playback_pos` 文本;检测到播放结束后复位界面 |
| `toggle_fullscreen(force: bool \| None = None) -> bool` | `force=None` 时切换全屏,否则显式进入/退出全屏;退出时恢复进入前的最大化或普通窗口状态,返回最新 `isFullScreen()` |
| `set_console_visible(visible: bool) -> bool` | 显示或隐藏右侧控制台面板并同步工具栏"控制台"勾选按钮:显示时聚焦命令输入框;隐藏时仅在焦点位于控制台内才移到曲线视图(不抢工具栏按钮焦点);返回面板可见性。工具栏 `toggled` 与 `console show/hide` 命令均走此入口 |
| `is_console_visible() -> bool` | 返回右侧面板在主窗口中是否可见(`isVisibleTo(self)`) |
| `toggle_console() -> bool` | 切换控制台显隐;若变为可见则同时聚焦命令输入框;返回可见性 |
| `dragEnterEvent / dragMoveEvent / dropEvent` | 主窗口拖放导入 |

**控制台与布局相关成员**

- `console_controller: ConsoleController`:持有 `self` 作为窗口上下文的命令分发器;
- `_console_panel: ConsolePanel`:右侧控制台面板(`minimumWidth=280`),可通过 `win._console_panel` 访问(或直接用公开方法控制显隐);
- `_main_splitter: QSplitter` / `_left_container: QWidget`:水平分栏与左侧原界面容器,拉伸因子为 3 : 1,初始尺寸由 `QTimer.singleShot(0, self._apply_initial_splitter_sizes)` 设为约 75% : 25%。

**快捷键行为**

`Space`、`Escape`、`Left`、`Right`、`Up`、`Down`、`L` 均为 `WindowShortcut` 上下文且带焦点守卫:当 `QApplication.focusWidget()` 是 `_console_panel` 内部控件时不执行原动作。`Up` 调 `step_pitch(1.0)` 升 1 半音、`Down` 调 `step_pitch(-1.0)` 降 1 半音;控制台输入框聚焦时由 `ConsolePanel` 拦截用于历史命令导航,变调不变。`F11`(`toggle_fullscreen`)和 `Ctrl+J`(`toggle_console`)在控制台聚焦时依然生效。

### `main()`

获取已有或新建 `QApplication`、应用 Fusion 风格、实例化 `MainWindow` 并调用 **`win.showFullScreen()` 默认全屏显示**后进入事件循环。须经 `python -m src.main` 调用,以保证 DLL 预加载先生效(见 [design §4.1](design.md))。

## main.py

入口脚本,无公开 API。执行顺序:

1. 遍历 `sys.path` 找到 PySide6 包目录;
2. 用 `LoadLibraryExW`(标志 `0x8`)预加载 `Qt6Core.dll`、`Qt6Gui.dll`、`Qt6Widgets.dll`,并补充 `PATH` 与 `add_dll_directory`;
3. `from src.main_window import main` 并在 `__main__` 下执行。
