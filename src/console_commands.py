"""纯逻辑控制台命令解析与分发模块（不依赖 Qt / GUI，便于无头测试）。

`ConsoleController` 接收一个窗口上下文（通常是 `MainWindow`，测试时可传入假上下文），
`execute(line)` 解析一行命令并执行，返回结果字符串；参数或状态错误抛出 `ConsoleCommandError`。
"""
from __future__ import annotations

import math
import os
import shlex
from dataclasses import dataclass
from typing import Any, Callable


class ConsoleCommandError(Exception):
    """用户可读的控制台命令错误（友好中文提示，不弹窗、不崩溃）。"""


def parse_command_line(line: str) -> list[str]:
    """把命令行拆分为 token，保留 Windows 反斜杠路径并剥离成对引号。

    使用 `posix=False` 避免 Windows 路径中的 `\\` 被当作转义符吞掉；
    支持双引号 / 单引号包裹的含空格或中文路径。引号不配对时抛出 `ConsoleCommandError`。
    """
    if not line or not line.strip():
        return []
    # posix=False 下 shlex 不会把 token 中段的引号视为分组边界，遇到未闭合
    # 引号也可能静默拆分。分词前先按引号状态机检查配对：双引号内的单引号
    # （及反之）只是普通字符；反斜杠不转义引号，兼容 "D:\\folder\\" 结尾路径。
    open_quote: str | None = None
    for ch in line:
        if open_quote is None:
            if ch in ('"', "'"):
                open_quote = ch
        elif ch == open_quote:
            open_quote = None
    if open_quote is not None:
        raise ConsoleCommandError("命令解析失败（请检查引号是否成对）: 存在未闭合的引号")

    lexer = shlex.shlex(line, posix=False)
    lexer.whitespace_split = True
    lexer.commenters = ""  # 文件名中允许出现 '#'，不视为注释
    tokens: list[str] = []
    try:
        raw_tokens = list(lexer)
    except ValueError as exc:
        raise ConsoleCommandError(f"命令解析失败（请检查引号是否成对）: {exc}") from exc
    for tok in raw_tokens:
        if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ('"', "'"):
            tok = tok[1:-1]
        tokens.append(tok)
    return tokens


@dataclass(frozen=True)
class CommandSpec:
    """单条命令的定义：规范名与别名、用法示例、简介和处理函数。"""

    name: str
    aliases: tuple[str, ...]
    usage: str
    summary: str
    handler: Callable[[list[str]], str]

    @property
    def all_names(self) -> tuple[str, ...]:
        return (self.name, *self.aliases)


_TRUE_WORDS = {"on", "true", "1", "yes", "开"}
_FALSE_WORDS = {"off", "false", "0", "no", "关"}


class ConsoleController:
    """解析并执行控制台命令；所有方法同步在调用线程（UI 线程）执行。"""

    def __init__(self, window: Any):
        self._win = window
        self._specs: list[CommandSpec] = self._build_specs()
        self._by_name: dict[str, CommandSpec] = {}
        for spec in self._specs:
            for name in spec.all_names:
                self._by_name[name.lower()] = spec

    # ── Public API ────────────────────────────────────────────────

    def execute(self, line: str) -> str:
        """执行一行命令，返回供日志显示的结果文本；失败抛出 `ConsoleCommandError`。"""
        tokens = parse_command_line(line)
        if not tokens:
            return ""
        cmd = tokens[0].lower()
        spec = self._by_name.get(cmd)
        if spec is None:
            raise ConsoleCommandError(f"未知命令: {tokens[0]}（输入 help 查看全部命令）")
        return spec.handler(tokens[1:])

    def command_names(self) -> list[str]:
        """返回全部可补全的命令名与别名（已排序去重，用于 Tab 补全）。"""
        return sorted(self._by_name.keys())

    def completions(self, prefix: str) -> list[str]:
        """返回以 `prefix` 为前缀的命令名/别名候选。"""
        p = prefix.lower()
        return [n for n in self.command_names() if n.startswith(p)]

    def help_text(self, topic: str | None = None) -> str:
        """生成总帮助或指定命令的详细帮助文本。"""
        if topic:
            spec = self._by_name.get(topic.lower())
            if spec is None:
                raise ConsoleCommandError(f"未知命令: {topic}（输入 help 查看全部命令）")
            alias_txt = f"，别名: {', '.join(spec.aliases)}" if spec.aliases else ""
            return f"{spec.usage}\n  {spec.summary}{alias_txt}"
        lines = [
            "可用命令（Tab 补全命令名，Up/Down 切换历史，help <命令名> 查看单条详情）：",
        ]
        width = max(len(s.usage) for s in self._specs)
        for spec in self._specs:
            lines.append(f"  {spec.usage.ljust(width)}  {spec.summary}")
        return "\n".join(lines)

    # ── Command table ─────────────────────────────────────────────

    def _build_specs(self) -> list[CommandSpec]:
        return [
            CommandSpec(
                "help", ("?",), "help [命令名]", "列出全部命令及用法示例",
                self._cmd_help,
            ),
            CommandSpec(
                "open", ("load",), "open <路径> [路径2 ...]", "加载音频文件（路径含空格用引号包裹）",
                self._cmd_open,
            ),
            CommandSpec(
                "files", ("ls",), "files", "列出已加载文档（序号、标题、时长、当前激活）",
                self._cmd_files,
            ),
            CommandSpec(
                "use", (), "use <序号|文件名子串>", "按 1 起始序号或标题子串切换当前文档",
                self._cmd_use,
            ),
            CommandSpec(
                "play", ("p",), "play [start [end]]", "按当前选区播放，或定位选区后播放指定时间区间(s)",
                self._cmd_play,
            ),
            CommandSpec(
                "stop", (), "stop", "停止播放",
                self._cmd_stop,
            ),
            CommandSpec(
                "sel", (), "sel <t0> [t1]", "设置时间选区 [t0,t1](s)；仅一个参数时设单点标记",
                self._cmd_sel,
            ),
            CommandSpec(
                "mark", (), "mark <t>", "在 t 秒设置单点标记并滚动到可见位置",
                self._cmd_mark,
            ),
            CommandSpec(
                "clear", ("unsel",), "clear", "清除当前选区 / 单点标记",
                self._cmd_clear,
            ),
            CommandSpec(
                "prev", (), "prev", "选中上一句",
                self._cmd_prev,
            ),
            CommandSpec(
                "next", (), "next", "选中下一句",
                self._cmd_next,
            ),
            CommandSpec(
                "loop", (), "loop [on|off]", "查看或设置循环播放（on 开启 / off 关闭）",
                self._cmd_loop,
            ),
            CommandSpec(
                "zoom", (), "zoom <in|out|0-6|倍率>", "缩放：in/out 逐级缩放；整数0-6选档位；如 2x / 2.5 指定倍率",
                self._cmd_zoom,
            ),
            CommandSpec(
                "pitch", (), "pitch <半音|up [步长]|down [步长]|reset>",
                "设置变调半音（-12 ~ 12）、按步长升/降调（默认 1 st）或 reset/orig 归原调",
                self._cmd_pitch,
            ),
            CommandSpec(
                "rec", ("record",), "rec", "开始 / 停止录音（切换）",
                self._cmd_rec,
            ),
            CommandSpec(
                "play-take", ("ptake",), "play-take [序号]",
                "回听叠加录音原始声音（序号 1 起；省略或 0 表示最近一次）",
                self._cmd_play_take,
            ),
            CommandSpec(
                "takes", (), "takes", "列出当前叠加录音（序号、落点、时长）",
                self._cmd_takes,
            ),
            CommandSpec(
                "clear-overlay", ("clean",), "clear-overlay", "清空黄色录音叠加曲线及回听列表",
                self._cmd_clear_overlay,
            ),
            CommandSpec(
                "seek", (), "seek <t>", "滚动视图使时间点 t(s) 可见",
                self._cmd_seek,
            ),
            CommandSpec(
                "focus", (), "focus <t0> <t1>", "将视图缩放定位到时间范围 [t0,t1](s)",
                self._cmd_focus,
            ),
            CommandSpec(
                "status", ("info",), "status", "显示文档、时长、采样率、选区、缩放、变调、循环、播放与全屏状态",
                self._cmd_status,
            ),
            CommandSpec(
                "fullscreen", (), "fullscreen [on|off]", "切换全屏（无参切换；on 进入；off 退出，也可按 F11）",
                self._cmd_fullscreen,
            ),
            CommandSpec(
                "console", (), "console <hide|show|toggle>", "隐藏 / 显示 / 切换右侧控制台面板",
                self._cmd_console,
            ),
            CommandSpec(
                "quit", ("exit",), "quit", "退出程序",
                self._cmd_quit,
            ),
        ]

    # ── Helpers ───────────────────────────────────────────────────

    @property
    def _pv(self) -> Any:
        return self._win._pv

    def _require_doc(self) -> Any:
        doc = getattr(self._win, "_doc", None)
        if doc is None:
            raise ConsoleCommandError("尚未加载音频，请先使用 open <路径> 加载文件")
        return doc

    def _duration(self) -> float:
        doc = self._require_doc()
        return float(len(doc.audio) / doc.sr) if doc.sr else 0.0

    def _view_duration(self) -> float:
        """Duration used by PitchView when clamping selections (usually times[-1])."""
        pv = self._pv
        dur = getattr(pv, "_duration", None)
        if dur is None:
            dur = getattr(pv, "duration", None)
        if dur is None:
            dur = self._duration()
        return max(0.0, float(dur))

    @staticmethod
    def _float_arg(raw: str, label: str) -> float:
        try:
            value = float(raw)
        except ValueError as exc:
            raise ConsoleCommandError(f"{label} 不是有效数字: {raw}") from exc
        if not math.isfinite(value):
            raise ConsoleCommandError(f"{label} 必须是有限数字: {raw}")
        return value

    @staticmethod
    def _expect_count(args: list[str], lo: int, hi: int, usage: str):
        if not (lo <= len(args) <= hi):
            raise ConsoleCommandError(f"参数数量不正确，用法: {usage}")

    @staticmethod
    def _parse_on_off(args: list[str], usage: str) -> bool | None:
        if len(args) == 0:
            return None
        ConsoleController._expect_count(args, 1, 1, usage)
        word = args[0].strip().lower()
        if word in _TRUE_WORDS:
            return True
        if word in _FALSE_WORDS:
            return False
        raise ConsoleCommandError(f"参数需为 on 或 off，用法: {usage}")

    def _activate_doc(self, doc: Any) -> None:
        self._win._activate_document(doc)
        file_list = getattr(self._win, "_file_list", None)
        docs = getattr(self._win, "_docs", [])
        if file_list is not None and doc in docs:
            row = docs.index(doc)
            if row < file_list.count():
                file_list.blockSignals(True)
                file_list.setCurrentRow(row)
                file_list.blockSignals(False)

    # ── Command handlers ──────────────────────────────────────────

    def _cmd_help(self, args: list[str]) -> str:
        self._expect_count(args, 0, 1, "help [命令名]")
        return self.help_text(args[0] if args else None)

    def _cmd_open(self, args: list[str]) -> str:
        self._expect_count(args, 1, 9999, 'open <路径> [路径2 ...]（含空格请用 "..." 包裹）')
        paths = [os.path.expanduser(p) for p in args]
        self._win._load_files(paths)
        return f"已提交加载 {len(paths)} 个文件（后台分析中）:\n  " + "\n  ".join(paths)

    def _cmd_files(self, args: list[str]) -> str:
        self._expect_count(args, 0, 0, "files")
        docs = getattr(self._win, "_docs", [])
        if not docs:
            return "当前尚未加载任何音频文档。"
        current = getattr(self._win, "_doc", None)
        lines = [f"已加载 {len(docs)} 个文档:"]
        for i, d in enumerate(docs, start=1):
            dur = len(d.audio) / d.sr if d.sr else 0.0
            active = "  <-- 当前" if d is current else ""
            lines.append(f"  [{i}] {d.title}  ({dur:.2f}s){active}")
        return "\n".join(lines)

    def _cmd_use(self, args: list[str]) -> str:
        self._expect_count(args, 1, 1, "use <序号|文件名子串>")
        query = args[0].strip()
        if not query:
            raise ConsoleCommandError("use 参数不能为空，请提供文档序号或标题子串")
        docs = getattr(self._win, "_docs", [])
        if not docs:
            raise ConsoleCommandError("当前尚未加载任何音频文档")
        target = None
        ambiguous = False
        if query.lstrip("+-").isdigit():
            idx = int(query)
            if not (1 <= idx <= len(docs)):
                raise ConsoleCommandError(f"文档序号超出范围: {idx}（有效范围 1~{len(docs)}）")
            target = docs[idx - 1]
        else:
            q = query.lower()
            matches = [
                d for d in docs
                if q in str(getattr(d, "title", "")).lower()
                or q in str(getattr(d, "path", "")).lower()
            ]
            if not matches:
                raise ConsoleCommandError(f"未找到标题包含 '{query}' 的文档")
            target = matches[0]
            ambiguous = len(matches) > 1
        self._activate_doc(target)
        suffix = "（匹配多个，已选第一个；可用序号精确指定）" if ambiguous else ""
        return f"已切换到文档: {target.title}{suffix}"

    def _start_checked_playback(self, start: float, end: float | None) -> None:
        if self._win._start_playback(start, end) is False:
            raise ConsoleCommandError("播放未能启动（所选区间为空或音频设备不可用）")

    def _cmd_play(self, args: list[str]) -> str:
        self._expect_count(args, 0, 2, "play [start [end]]")
        self._require_doc()
        pv = self._pv
        view_dur = self._view_duration()
        if view_dur <= 0.0:
            raise ConsoleCommandError("音频时长为空，无法播放")

        if len(args) == 0:
            start = max(0.0, float(pv.selection_start_time()))
            if start >= view_dur:
                raise ConsoleCommandError("开始时间已到达或超出音频末尾")
            end = float(pv.selection_end_time())
            play_end = end if end > start else None
            self._start_checked_playback(start, play_end)
            if play_end is not None:
                return f"开始播放选区: {start:.3f}s – {play_end:.3f}s"
            return f"开始播放（从 {start:.3f}s 到结尾）"

        req_start = self._float_arg(args[0], "start")
        req_end = self._float_arg(args[1], "end") if len(args) == 2 else None
        if req_end is not None and req_end <= req_start:
            raise ConsoleCommandError(
                f"结束时间 ({req_end:.3f}s) 必须大于开始时间 ({req_start:.3f}s)"
            )

        if req_end is not None:
            pv.set_selection(req_start, req_end)
            start = float(pv.selection_start_time())
            end = float(pv.selection_end_time())
            if start >= view_dur:
                raise ConsoleCommandError("开始时间已到达或超出音频末尾")
            if end <= start:
                raise ConsoleCommandError(f"结束时间 ({end:.3f}s) 必须大于开始时间 ({start:.3f}s)")
            pv.ensure_visible(start)
            self._start_checked_playback(start, end)
            return f"已定位选区并开始播放: {start:.3f}s – {end:.3f}s"

        pv.set_selection(req_start)
        start = float(pv.selection_start_time())
        if start >= view_dur:
            raise ConsoleCommandError("开始时间已到达或超出音频末尾")
        pv.ensure_visible(start)
        self._start_checked_playback(start, None)
        return f"已从 {start:.3f}s 开始播放"

    def _cmd_stop(self, args: list[str]) -> str:
        self._expect_count(args, 0, 0, "stop")
        self._win._stop_playback()
        return "已停止播放"

    def _cmd_sel(self, args: list[str]) -> str:
        self._expect_count(args, 1, 2, "sel <t0> [t1]")
        self._require_doc()
        t0 = self._float_arg(args[0], "t0")
        pv = self._pv
        if len(args) == 1:
            pv.set_selection(t0)
            pv.ensure_visible(pv.selection_start_time())
            t = pv.selection_start_time()
            return f"已设置单点标记: {t:.3f}s"
        t1 = self._float_arg(args[1], "t1")
        pv.set_selection(t0, t1)
        s, e = pv.selection_start_time(), pv.selection_end_time()
        pv.ensure_visible(s)
        return f"已设置选区: {s:.3f}s – {e:.3f}s（时长 {e - s:.3f}s）"

    def _cmd_mark(self, args: list[str]) -> str:
        self._expect_count(args, 1, 1, "mark <t>")
        self._require_doc()
        t = self._float_arg(args[0], "t")
        pv = self._pv
        pv.set_selection(t)
        pv.ensure_visible(pv.selection_start_time())
        return f"已设置单点标记: {pv.selection_start_time():.3f}s"

    def _cmd_clear(self, args: list[str]) -> str:
        self._expect_count(args, 0, 0, "clear")
        self._pv.clear_selection()
        return "已清除选区"

    def _step(self, delta: int) -> str:
        self._require_doc()
        if self._win._step_sentence(delta) is False:
            return "没有可用的句子"
        s = self._pv.selection_start_time()
        e = self._pv.selection_end_time()
        if s is None or s < 0:
            return "没有可用的句子"
        label = "上一句" if delta < 0 else "下一句"
        return f"{label}，当前选区: {s:.3f}s – {e:.3f}s"

    def _cmd_prev(self, args: list[str]) -> str:
        self._expect_count(args, 0, 0, "prev")
        return self._step(-1)

    def _cmd_next(self, args: list[str]) -> str:
        self._expect_count(args, 0, 0, "next")
        return self._step(1)

    def _cmd_loop(self, args: list[str]) -> str:
        state = self._parse_on_off(args, "loop [on|off]")
        if state is None:
            return f"循环播放: {'开' if self._win._loop_enabled else '关'}"
        self._win._toggle_loop(state)
        return f"循环播放已{'开启' if self._win._loop_enabled else '关闭'}"

    def _cmd_zoom(self, args: list[str]) -> str:
        self._expect_count(args, 1, 1, "zoom <in|out|档位0-6|倍率如2x>")
        win = self._win
        raw = args[0].strip().lower()
        steps = list(win._zoom_steps)
        if raw in ("in", "+"):
            win._zoom_in()
        elif raw in ("out", "-"):
            win._zoom_out()
        elif raw.endswith("x"):
            factor = self._float_arg(raw[:-1], "倍率")
            self._set_custom_zoom(win, factor, steps)
        else:
            is_int_literal = raw.lstrip("+-").isdigit()
            val = self._float_arg(raw, "缩放参数")
            if is_int_literal and 0 <= int(val) < len(steps):
                win._zoom_to_index(int(val))
            else:
                self._set_custom_zoom(win, val, steps)
        return f"当前缩放: {win._pv.zoom_factor():.2f}x（标签 {win._zoom_label.text()}）"

    @staticmethod
    def _set_custom_zoom(win: Any, factor: float, steps: list[float]):
        if factor <= 0:
            raise ConsoleCommandError(f"缩放倍率必须为正数: {factor}")
        for idx, step in enumerate(steps):
            if abs(step - factor) < 1e-9:
                win._zoom_to_index(idx)
                return
        win._pv.set_zoom(factor)
        win._on_custom_zoom(factor)

    def _cmd_pitch(self, args: list[str]) -> str:
        usage = "pitch <半音|up [步长]|down [步长]|reset>"
        self._expect_count(args, 1, 2, usage)
        action = args[0].strip().lower()
        if action in ("up", "down"):
            self._expect_count(args, 1, 2, f"pitch {action} [步长]")
            step = 1.0 if len(args) == 1 else self._float_arg(args[1], "变调步长")
            if step <= 0.0:
                raise ConsoleCommandError(f"变调步长必须为大于 0 的数字: {step}")
            spin = self._win._pitch_spin
            lo = float(spin.minimum()) if hasattr(spin, "minimum") else -12.0
            hi = float(spin.maximum()) if hasattr(spin, "maximum") else 12.0
            current = float(spin.value())
            value = current + step if action == "up" else current - step
            if not (lo <= value <= hi):
                raise ConsoleCommandError(
                    f"变调半音需在 {lo:g} ~ {hi:g} 之间: 当前 {current:+.1f}，目标 {value:+.1f}"
                )
        elif action in ("reset", "orig"):
            self._expect_count(args, 1, 1, "pitch reset")
            value = 0.0
            spin = self._win._pitch_spin
        else:
            self._expect_count(args, 1, 1, "pitch <半音>")
            value = self._float_arg(args[0], "变调半音")
            spin = self._win._pitch_spin
            lo = float(spin.minimum()) if hasattr(spin, "minimum") else -12.0
            hi = float(spin.maximum()) if hasattr(spin, "maximum") else 12.0
            if not (lo <= value <= hi):
                raise ConsoleCommandError(f"变调半音需在 {lo:g} ~ {hi:g} 之间: {value}")
        spin.setValue(value)
        actual = float(spin.value())
        return f"变调已设为 {actual:+.1f} 半音（{self._win._pitch_ratio_label.text()}）"

    def _cmd_rec(self, args: list[str]) -> str:
        self._expect_count(args, 0, 0, "rec")
        self._win._on_toggle_record()
        recording = bool(getattr(self._win._recorder, "is_recording", False))
        return "录音已开始" if recording else "录音已停止 / 未处于录音状态"

    def _cmd_play_take(self, args: list[str]) -> str:
        self._expect_count(args, 0, 1, "play-take [序号]")
        takes = list(getattr(self._win, "_takes", []))
        count = len(takes)
        index: int | None = None
        if args:
            raw = args[0].strip()
            try:
                if not (raw.isascii() and raw.isdigit()):
                    raise ValueError(raw)
                idx = int(raw)
            except ValueError as exc:
                raise ConsoleCommandError(
                    f"录音序号需为非负整数（当前有 {count} 条叠加录音）: {args[0]}"
                ) from exc
            if idx != 0:
                index = idx
        if count == 0:
            raise ConsoleCommandError(
                "当前没有叠加录音（共 0 条），可先加载音频后用 rec 录音生成叠加录音"
            )
        if index is not None and not (1 <= index <= count):
            raise ConsoleCommandError(
                f"录音序号超出范围: {index}（当前有 {count} 条叠加录音，"
                f"有效序号 1~{count}，0 表示最近一次）"
            )
        if self._win._play_take(index) is False:
            raise ConsoleCommandError("录音回听未能启动，请检查音频设备或稍后重试")
        take_index = count if index is None else index
        take = takes[take_index - 1]
        return f"已回听录音 #{take_index}（落点 {take.anchor:.2f}s，时长 {take.duration:.2f}s）"

    def _cmd_takes(self, args: list[str]) -> str:
        self._expect_count(args, 0, 0, "takes")
        takes = list(getattr(self._win, "_takes", []))
        if not takes:
            return "当前没有叠加录音，可先加载音频后用 rec 录音生成黄色叠加曲线。"
        lines = [f"当前叠加录音共 {len(takes)} 条（回听用 play-take [序号]）："]
        for i, take in enumerate(takes, start=1):
            lines.append(f"  [{i}] 落点 {take.anchor:.2f}s，时长 {take.duration:.2f}s")
        return "\n".join(lines)

    def _cmd_clear_overlay(self, args: list[str]) -> str:
        self._expect_count(args, 0, 0, "clear-overlay")
        before = self._pv.overlay_count()
        self._win._on_clear_overlays()
        after = self._pv.overlay_count()
        if before > 0 and after < before:
            return f"已清空 {before - after} 条录音叠加曲线"
        return "没有可清除的录音曲线" if after == 0 else "录音曲线未变化"

    def _cmd_seek(self, args: list[str]) -> str:
        self._expect_count(args, 1, 1, "seek <t>")
        self._require_doc()
        t = self._float_arg(args[0], "时间点")
        pv = self._pv
        dur = self._duration()
        t_clamped = max(0.0, min(t, dur))
        pv.ensure_visible(t_clamped)
        return f"视图已定位到 {t_clamped:.3f}s"

    def _cmd_focus(self, args: list[str]) -> str:
        self._expect_count(args, 2, 2, "focus <t0> <t1>")
        self._require_doc()
        t0 = self._float_arg(args[0], "t0")
        t1 = self._float_arg(args[1], "t1")
        if abs(t1 - t0) < 1e-6:
            raise ConsoleCommandError("focus 时间范围过窄，请提供两个不同的时间点（或改用 mark + seek）")
        self._pv.set_zoom_to_range(t0, t1)
        return f"视图已聚焦到 [{min(t0, t1):.3f}s, {max(t0, t1):.3f}s]，缩放 {self._pv.zoom_factor():.2f}x"

    def _cmd_status(self, args: list[str]) -> str:
        self._expect_count(args, 0, 0, "status")
        win = self._win
        doc = getattr(win, "_doc", None)
        pv = self._pv
        lines = []
        if doc is not None:
            dur = len(doc.audio) / doc.sr if doc.sr else 0.0
            lines.append(f"当前文档: {doc.title}（共 {len(win._docs)} 个已加载）")
            lines.append(f"时长 / 采样率: {dur:.3f}s / {doc.sr} Hz")
        else:
            lines.append("当前文档: 无（尚未加载音频）")
        s, e = pv.selection_start_time(), pv.selection_end_time()
        if s is None or s < 0:
            sel_txt = "无"
        elif e > s:
            sel_txt = f"{s:.3f}s – {e:.3f}s（{e - s:.3f}s）"
        else:
            sel_txt = f"单点标记 @ {s:.3f}s"
        lines.append(f"选区: {sel_txt}")
        lines.append(f"缩放: {pv.zoom_factor():.2f}x（标签 {win._zoom_label.text()}）")
        lines.append(f"变调: {win._pitch_shift_semitones:+.1f} st | 循环: {'开' if win._loop_enabled else '关'}")
        playing = bool(win._player.is_playing)
        play_txt = f"播放中 @ {win._player.current_time:.3f}s" if playing else "未播放"
        recording = bool(getattr(win._recorder, "is_recording", False))
        lines.append(f"播放状态: {play_txt} | 录音: {'录音中' if recording else '空闲'}")
        lines.append(f"全屏状态: {'是' if win.isFullScreen() else '否'}")
        return "\n".join(lines)

    def _cmd_fullscreen(self, args: list[str]) -> str:
        state = self._parse_on_off(args, "fullscreen [on|off]")
        is_fs = self._win.toggle_fullscreen(state)
        return f"全屏: {'开' if is_fs else '关'}"

    def _cmd_console(self, args: list[str]) -> str:
        self._expect_count(args, 1, 1, "console <hide|show|toggle>")
        action = args[0].strip().lower()
        win = self._win
        currently_visible = (
            win.is_console_visible()
            if hasattr(win, "is_console_visible")
            else win.console_visible
        )
        if action in ("hide", "off", "隐藏"):
            target = False
        elif action in ("show", "on", "显示"):
            target = True
        elif action in ("toggle", "切换"):
            target = not currently_visible
        else:
            raise ConsoleCommandError("console 参数需为 hide / show / toggle")
        if hasattr(win, "set_console_visible"):
            win.set_console_visible(target)
        else:
            win.console_visible = target
        return f"控制台面板已{'显示' if target else '隐藏'}（显示可执行 console show）"

    def _cmd_quit(self, args: list[str]) -> str:
        self._expect_count(args, 0, 0, "quit")
        self._win.close()
        return "正在退出程序..."
