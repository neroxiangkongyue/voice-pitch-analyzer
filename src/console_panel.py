"""右侧交互控制台面板 UI：只读日志区 + 命令输入行 + 历史与 Tab 补全。"""
from __future__ import annotations

import html

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget,
)

from src.console_commands import ConsoleCommandError, ConsoleController


# 日志级别对应的前景色（普通输出 / 成功 / 错误 / 命令回显 / 提示信息）
_LOG_COLORS = {
    "normal": "#2c3e50",
    "success": "#1e8449",
    "error": "#c0392b",
    "echo": "#2471a3",
    "info": "#7f8c8d",
}


class ConsolePanel(QWidget):
    """主窗口右侧的交互式控制台组件。

    上方为等宽字体只读日志（`QTextBrowser`），下方为命令输入行（`QLineEdit`）。
    支持 Up/Down 历史命令、Tab 命令名补全，并拦截输入框的快捷键抢占事件，
    使 Space / Left / Right / L / Escape 只作用于文本输入、Up/Down 只翻历史，
    均不触发主窗口快捷键（如 Space 播放、Up/Down 升降调）。
    """

    command_executed = Signal(str, bool)  # (command_line, ok)
    hidden = Signal()
    shown = Signal()

    def __init__(self, controller: ConsoleController, parent: QWidget | None = None):
        super().__init__(parent)
        self._controller = controller
        self._history: list[str] = []
        self._history_index: int = 0
        self._history_draft: str = ""

        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono.setPointSize(10)
        mono.setFamilies(["Consolas", "Cascadia Mono", "Microsoft YaHei UI", "monospace"])

        root = QVBoxLayout(self)
        root.setContentsMargins(4, 6, 4, 6)
        root.setSpacing(4)

        header = QHBoxLayout()
        title = QLabel("交互控制台")
        title_font = QFont(title.font())
        title_font.setBold(True)
        title.setFont(title_font)
        header.addWidget(title)
        header.addStretch()
        self._hide_btn = QPushButton("隐藏")
        self._hide_btn.setToolTip("隐藏控制台（命令 console show 可重新打开）")
        self._hide_btn.setFixedHeight(24)
        self._hide_btn.clicked.connect(self._on_hide_clicked)
        header.addWidget(self._hide_btn)
        root.addLayout(header)

        self._log_view = QTextBrowser()
        self._log_view.setReadOnly(True)
        self._log_view.setFont(mono)
        self._log_view.setStyleSheet(
            "QTextBrowser { background-color: #fafbfc; border: 1px solid #d5d8dc; }"
        )
        self._log_view.setOpenExternalLinks(False)
        root.addWidget(self._log_view, stretch=1)

        input_row = QHBoxLayout()
        input_row.setSpacing(4)
        self._prompt_label = QLabel(">")
        self._prompt_label.setFont(mono)
        self._prompt_label.setStyleSheet("color: #2471a3; font-weight: bold;")
        input_row.addWidget(self._prompt_label)

        self._input = QLineEdit()
        self._input.setFont(mono)
        self._input.setPlaceholderText("输入命令，help 查看帮助，F11 切换全屏...")
        self._input.returnPressed.connect(self._on_return_pressed)
        self._input.installEventFilter(self)
        input_row.addWidget(self._input, stretch=1)
        root.addLayout(input_row)

        self.append_message(
            "欢迎使用语音音高分析控制台！\n"
            "输入 help（或 ?）查看全部命令；Tab 补全命令名，Up/Down 浏览历史命令。\n"
            "提示：默认全屏运行，按 F11 或输入 fullscreen 切换/退出全屏；"
            "点击右上“隐藏”或输入 console hide 可收起本面板。",
            level="info",
        )

    # ── Public accessors & methods ────────────────────────────────

    @property
    def input_edit(self) -> QLineEdit:
        return self._input

    @property
    def log_view(self) -> QTextBrowser:
        return self._log_view

    def append_message(self, text: str, level: str = "normal"):
        """追加一段带颜色区分的日志文本（自动转义 HTML、保留换行并滚到底部）。"""
        if not text:
            return
        color = _LOG_COLORS.get(level, _LOG_COLORS["normal"])
        body = html.escape(text).replace("\n", "<br>")
        self._log_view.append(
            f'<div style="color:{color}; font-family:Consolas,monospace; '
            f'white-space:pre-wrap; margin:0 0 3px 0;">{body}</div>'
        )
        scrollbar = self._log_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def run_command(self, line: str) -> str:
        """回显并执行一条命令，把结果或友好错误写入日志，返回结果字符串。"""
        stripped = line.strip()
        if not stripped:
            return ""
        self._push_history(stripped)
        self.append_message(f"> {line}", level="echo")
        try:
            result = self._controller.execute(line)
        except ConsoleCommandError as exc:
            self.append_message(str(exc), level="error")
            self.command_executed.emit(stripped, False)
            return ""
        except Exception as exc:  # 兜底保护，绝不让控制台错误崩溃主程序
            self.append_message(f"执行出错 ({type(exc).__name__}): {exc}", level="error")
            self.command_executed.emit(stripped, False)
            return ""
        if result:
            level = "normal" if "\n" in result else "success"
            self.append_message(result, level=level)
        self.command_executed.emit(stripped, True)
        return result

    def focus_input(self):
        self._input.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.hidden.emit()

    def showEvent(self, event):
        super().showEvent(event)
        self.shown.emit()

    # ── Events: history, completion & shortcut shielding ──────────

    def eventFilter(self, obj, event):
        if obj is self._input:
            etype = event.type()
            if etype == QEvent.Type.ShortcutOverride:
                if event.key() in (
                    Qt.Key.Key_Space,
                    Qt.Key.Key_Left,
                    Qt.Key.Key_Right,
                    Qt.Key.Key_L,
                    Qt.Key.Key_Escape,
                    Qt.Key.Key_Up,
                    Qt.Key.Key_Down,
                ):
                    event.accept()
                    return True
            elif etype == QEvent.Type.KeyPress:
                key = event.key()
                if key == Qt.Key.Key_Up:
                    self._history_prev()
                    return True
                if key == Qt.Key.Key_Down:
                    self._history_next()
                    return True
                if key == Qt.Key.Key_Tab:
                    self._complete_command()
                    return True
        return super().eventFilter(obj, event)

    # ── Internals ─────────────────────────────────────────────────

    def _on_return_pressed(self):
        text = self._input.text()
        self._input.clear()
        self.run_command(text)

    def _on_hide_clicked(self):
        win = self.window()
        if hasattr(win, "set_console_visible"):
            win.set_console_visible(False)
        else:
            self.hide()

    def _push_history(self, command: str):
        if not self._history or self._history[-1] != command:
            self._history.append(command)
        self._history_index = len(self._history)
        self._history_draft = ""

    def _history_prev(self):
        if not self._history:
            return
        if self._history_index >= len(self._history):
            self._history_draft = self._input.text()
            self._history_index = len(self._history) - 1
        elif self._history_index > 0:
            self._history_index -= 1
        self._input.setText(self._history[self._history_index])
        self._input.end(False)

    def _history_next(self):
        if self._history_index >= len(self._history):
            return
        self._history_index += 1
        if self._history_index >= len(self._history):
            self._input.setText(self._history_draft)
        else:
            self._input.setText(self._history[self._history_index])
        self._input.end(False)

    def _complete_command(self):
        text = self._input.text()
        stripped_left = text.lstrip()
        if not stripped_left:
            return
        parts = stripped_left.split()
        if len(parts) > 1:
            return  # 仅补全首 token（命令名）
        prefix = parts[0]
        matches = self._controller.completions(prefix)
        if not matches:
            return
        lead_ws = text[: len(text) - len(stripped_left)]
        if len(matches) == 1:
            self._input.setText(f"{lead_ws}{matches[0]} ")
        else:
            common = matches[0]
            for m in matches[1:]:
                i = 0
                while i < len(common) and i < len(m) and common[i] == m[i]:
                    i += 1
                common = common[:i]
            if len(common) > len(prefix):
                self._input.setText(f"{lead_ws}{common}")
            self.append_message("候选命令: " + ", ".join(matches), level="info")
        self._input.end(False)
