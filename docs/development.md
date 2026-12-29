# 开发指南(Development)

> 状态:v0.2.0。面向开发者:环境搭建、日常命令、代码约定与文档同步规则。

## 1. 环境搭建

### 前置要求

- Windows 10/11 x64
- [pixi](https://pixi.sh)(包与环境管理器,安装一次即可)

Python、ffmpeg 及全部 PyPI 依赖均由 pixi 按 `pixi.toml` / `pixi.lock` 安装,无需手工安装。

### 常用命令

```powershell
pixi install            # 创建/更新虚拟环境(.pixi/envs/default)
pixi run run            # 运行 tasks.run(python -m src.main),首次自动装环境
pixi run python -m src.main   # 等价方式
pixi shell              # 激活环境到当前 shell,之后可直接 python xxx.py
pixi list               # 查看已安装依赖
pixi add <pkg>          # 添加 conda 依赖(会更新 pixi.toml 与 pixi.lock)
pixi add --pypi <pkg>   # 添加 PyPI 依赖
```

> 必须**通过 pixi 运行**或 `pixi shell` 后再运行:ffmpeg 在 pixi 环境内;`src/main.py` 的 DLL 预加载也依赖正确的包布局。
> `pixi.toml` 中配置了清华/阿里/豆瓣 PyPI 镜像以加速国内网络;海外环境可按需移除 `[pypi-options]` 段。

### conda-forge 镜像加速(`[mirrors]`)

- `pixi.lock` 记录了官方 URL(`https://conda.anaconda.org/conda-forge/...`)的包地址,因此**不要**把 `pixi.toml` 的 `channels` 直接改成镜像 URL(会导致 lock 来源失配/重算)。
- 镜像加速写在 pixi 的 **`config.toml`** 中(键名为 `[mirrors]`,放在 `pixi.toml` 中不被识别)。项目已提供模板 `config/pixi-mirror.toml`,启用方式:

  ```powershell
  Copy-Item config/pixi-mirror.toml .pixi/config.toml
  pixi config list mirrors              # 验证已加载
  pixi lock --dry-run                   # 应输出 lock file would not change
  ```

- `.pixi/` 已被 `.gitignore` 忽略,故本机加速配置不会提交;如需全员共享可合并 `[mirrors]` 到用户级 `~/.pixi/config.toml`。
- **虚拟包 `__cuda` 自动处理(无需手动设环境变量)**:`pixi.toml` 已配置 `[activation] env = { CONDA_OVERRIDE_CUDA = "12.8" }`,进入环境/运行子进程时会自动带上 `CONDA_OVERRIDE_CUDA=12.8`,同时锁定 ffmpeg 已选定为 **CPU 构建** `ffmpeg 9.0.1 gpl_h5b1f16c_101`(不带 `constrains: __cuda >=12.8` 元数据)。因此即使本机驱动只报告 `__cuda=12.0` 或没有 CUDA,`pixi run` / `pixi shell` 也能直接运行,不再需要手动设置 `$env:CONDA_OVERRIDE_CUDA`。分析本身跑 CPU,另一台有 CUDA 12.8+ 驱动的开发机同样兼容。
  - **为什么锁定 CPU 构建仍是必要的**:实测 pixi 0.87.0 的 `pixi run` 会在**环境激活(执行 `[activation] env`)之前**先做主机虚拟包预检;若 lock 中 ffmpeg 仍是带 `constrains: __cuda >=12.8` 的 CUDA 构建,而本机报告 `__cuda=12.0`,预检直接失败,根本走不到 activation env 注入。改用无该约束的 CPU ffmpeg 构建后,预检通过,activation env 再为子进程注入 `CONDA_OVERRIDE_CUDA=12.8`(`pixi lock --check` 通过)。
  - 若将来执行完整重求解/升级后 lock 又选回带 `__cuda >=12.8` 约束的 `_9xx` 构建,可在清除会话覆盖变量后用临时约束恢复最小 lock 更新(不写进 manifest):`pixi lock --with-constraint "ffmpeg 9.0.1 gpl_h5b1f16c_101"`,并核对 `git diff pixi.lock` 与 `pixi lock --check`。
- Git 远端保持官方 `https://github.com/neroxiangkongyue/voice-pitch-analyzer.git`,不要替换为 ghproxy 等第三方镜像前缀。

## 2. 运行入口与启动方式

统一入口:`python -m src.main`。不要直接运行 `python src/main_window.py`——`src/main.py` 中的 Qt DLL 预加载必须先于 PySide6 导入执行(见 [design §4.1](design.md#41-windows-dll-预加载mainpy))。

## 3. 代码结构速览

详见 [design.md](design.md) 与 [api.md](api.md)。新增代码时:

- 算法(信号处理类)进 `pitch_detector.py` / `audio_*.py`,不写进 UI 层;
- 界面文案使用简体中文,代码标识符使用英文;
- 类型标注(`np.ndarray | None` 风格)与现有代码保持一致。

## 4. 文档驱动工作流(重要)

本仓库**文档与代码同权重**。合入任何改动的检查清单:

1. 需求变化 → 更新 [requirements.md](requirements.md);
2. 架构/技术选型/数据流变化 → 更新 [design.md](design.md);
3. 函数/类签名或行为变化 → 更新 [api.md](api.md);
4. 界面/交互/文案变化 → 更新 [usage.md](usage.md);
5. 已修复的已知问题 → 从 [roadmap.md](roadmap.md) 移除;新发现的限制/缺陷 → 记入 roadmap;
6. 一律追加 [CHANGELOG.md](CHANGELOG.md) 条目(遵循 Keep a Changelog 与语义化版本);
7. 文档中的"状态: vX.Y.Z"页眉随版本推进更新。

## 5. 提交规范

使用 Conventional Commits(与现有历史一致):

```
feat: 新功能
fix: 缺陷修复
docs: 仅文档
refactor: 重构(不改行为)
chore: 构建/杂项
```

## 6. 已知实现细节与陷阱

- **线程模型**:播放由 `AudioPlayer` 的 PortAudio 回调 + 后台等待线程驱动,UI 通过 `_on_play_tick`(30 ms `QTimer`)轮询;**不要在音频线程里触碰任何 Qt 对象**(见 [design §4.6](design.md));
- **分析仍为同步**:pYIN 分析在 UI 线程执行,长文件加载时界面短暂无响应属预期(改进见 [roadmap](roadmap.md));
- **时间与播放偏移语义**:`AudioPlayer.current_time` 是被播放 buffer 时间轴上的绝对秒数(`start + elapsed`)。普通文档播放 `start` 是文档时间轴秒数,故 `_play_offset=0`;回听录音从 `start=0` 播整个 take buffer,故 `_play_offset=take.anchor`,统一在 `_on_play_tick` 计算 `current_time + _play_offset` 并驱动 `set_playhead` / `ensure_visible` / 位置标签。新增播放路径必须在启动前正确设置 `_play_offset` 并复用 `_reset_play_ui` 归零;
- **录音 take 不变量**:有文档叠加录音必须同时维护 `pv.add_overlay` 与 `_takes.append`,任何清空 overlay 的路径(`_on_clear_overlays`、`_activate_document` 中 `pv.set_data`)都必须同步清空 `_takes`,take 编号一律用 `len(_takes)` 而非 `_recording_counter`;
- **缩放档位表重复**:`[0.25, 0.5, 1, 2, 4, 8, 16]` 在 `main_window` 与 `pitch_view` 中各有一份,改动需两处同步;
- **全局快捷键与控制台隔离**:修改 `_setup_shortcuts` 时保留 `_console_has_focus()` 焦点守卫与 `ConsolePanel` 的 `ShortcutOverride` 处理(含 `Up`/`Down`);新加主窗口快捷键(如升降调 `Up`/`Down`)必须走 `_bind_shortcut` 包装,并在控制台验证文本输入/历史导航优先;
- **控制台命令扩展**:只在 `ConsoleController._build_specs()` 追加 `CommandSpec` 并实现 `_cmd_*` 处理函数(成功返回 `str`,用户输入错误抛 `ConsoleCommandError`),不要在其中 import Qt 或弹出 `QMessageBox`;
- **启动方式**:`python -m src.main` 是唯一受支持的启动方式;
- **格式白名单不一致**:文件对话框过滤器含 `*.ogg`,而 `audio_loader` 不支持;
- **`.gitignore` 已忽略音频文件**(`*.mp3/*.wav/...`)与 `.pixi/`,测试音频请放在仓库外或自行处理。

## 7. 测试与打包(现状)

- 依赖环境未安装 pytest;测试使用标准库 `unittest`(新测试兼容 `pytest`,现有纯函数测试可直接用 `python -m` 跑其内置 runner)。全部测试在 offscreen 下运行,不访问真实音频设备:

  ```powershell
  # CONDA_OVERRIDE_CUDA 已由 pixi.toml [activation] env 自动注入,无需手动设置
  $env:QT_QPA_PLATFORM = "offscreen"
  pixi run python -m unittest discover -s tests -v   # test_console.py(27 项)+ test_features.py(12 项),共 39 项
  pixi run python -m tests.test_sentences            # 句子切分 7 项(裸函数 runner)
  pixi run python -m tests.test_pitch_shift          # 变调 3 项(裸函数 runner)
  ```

  注意:直接运行 `python tests/test_sentences.py` 会把 `tests/` 而非仓库根目录放进 `sys.path[0]` 导致 `import src` 失败,请用上面的 `python -m tests.xxx` 或在根目录设置 `PYTHONPATH=.`。若已安装 pytest,`pytest tests/` 可同时收集 `TestCase` 与裸函数测试。
- 手工冒烟路径:启动确认默认全屏并按 `F11` 切换 → 拖拽或 `open` 加载 2 个 wav/mp3 → 列表点击或 `use` 切换 → `zoom` 各档与按钮/滑块 → `sel`/`mark` 与 `play`/`stop` → 控制台输入空格/方向键确认不影响选区与播放 → 曲线聚焦按 `Up`/`Down` 验证升降调与夹取、「降调/原调/升调」按钮、`pitch up/down/reset` → `Ctrl+J` 隐藏/恢复控制台 → 录音 3 秒停止自动上黄线 → 「回听录音」/`play-take`/`takes` 试听确认播放头对齐落点且为原始音调 → 切换文档或清空曲线确认 take 列表同步清空 → `quit` 退出。打包发布流程尚未建立(见 [roadmap](roadmap.md))。
