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
- **虚拟包 `__cuda` 陷阱**:conda-forge 新版 ffmpeg 元数据含 `constrains: __cuda >=12.8`。若本机显卡驱动报告 `__cuda=12.0`,`pixi run` 会在平台检查阶段报 `Virtual package '__cuda >=12.8' does not match...`。此时在命令前临时设置 `$env:CONDA_OVERRIDE_CUDA="12.8"` 即可(仅覆写虚拟包版本声明,不会拉取 CUDA 包,也不改 `pixi.lock`)。
- Git 远端保持官方 `https://github.com/neroxiangkongyue/voice-pitch-analyzer.git`,不要替换为 ghproxy 等第三方镜像前缀。

## 2. 运行入口与启动方式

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
- **时间语义**:`AudioPlayer.current_time` 是音频时间轴上的绝对秒数(`start + elapsed`),UI 层直接使用,不要再叠加偏移;
- **缩放档位表重复**:`[0.25, 0.5, 1, 2, 4, 8, 16]` 在 `main_window` 与 `pitch_view` 中各有一份,改动需两处同步;
- **全局快捷键与控制台隔离**:修改 `_setup_shortcuts` 时保留 `_console_has_focus()` 焦点守卫与 `ConsolePanel` 的 `ShortcutOverride` 处理;新加主窗口快捷键若可能与文本输入冲突,同样走 `_bind_shortcut` 包装;
- **控制台命令扩展**:只在 `ConsoleController._build_specs()` 追加 `CommandSpec` 并实现 `_cmd_*` 处理函数(成功返回 `str`,用户输入错误抛 `ConsoleCommandError`),不要在其中 import Qt 或弹出 `QMessageBox`;
- **启动方式**:`python -m src.main` 是唯一受支持的启动方式;
- **格式白名单不一致**:文件对话框过滤器含 `*.ogg`,而 `audio_loader` 不支持;
- **`.gitignore` 已忽略音频文件**(`*.mp3/*.wav/...`)与 `.pixi/`,测试音频请放在仓库外或自行处理。

## 7. 测试与打包(现状)

- 依赖环境未安装 pytest;测试使用标准库 `unittest`(新测试兼容 `pytest`,现有纯函数测试可直接用 `python -m` 跑其内置 runner)。全部测试在 offscreen 下运行,不访问真实音频设备:

  ```powershell
  $env:QT_QPA_PLATFORM = "offscreen"
  # 如本机驱动 CUDA 版本低于锁定 ffmpeg 的 __cuda 约束,加:$env:CONDA_OVERRIDE_CUDA = "12.8"
  pixi run python -m unittest discover -s tests -v   # test_console.py 的 18 项解析/逻辑/GUI 测试
  pixi run python -m tests.test_sentences            # 句子切分 7 项(裸函数 runner)
  pixi run python -m tests.test_pitch_shift          # 变调 3 项(裸函数 runner)
  ```

  注意:直接运行 `python tests/test_sentences.py` 会把 `tests/` 而非仓库根目录放进 `sys.path[0]` 导致 `import src` 失败,请用上面的 `python -m tests.xxx` 或在根目录设置 `PYTHONPATH=.`。若已安装 pytest,`pytest tests/` 可同时收集 `TestCase` 与裸函数测试。
- 手工冒烟路径:启动确认默认全屏并按 `F11` 切换 → 拖拽或 `open` 加载 2 个 wav/mp3 → 列表点击或 `use` 切换 → `zoom` 各档与按钮/滑块 → `sel`/`mark` 与 `play`/`stop` → 控制台输入空格/方向键确认不影响选区与播放 → `Ctrl+J` 隐藏/恢复控制台 → 录音 3 秒停止分析 → `quit` 退出。打包发布流程尚未建立(见 [roadmap](roadmap.md))。
