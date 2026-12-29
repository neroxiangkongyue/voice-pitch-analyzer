"""控制台命令逻辑与 GUI 集成测试（兼容 unittest 与 pytest）。

无头运行方式（在项目根目录）：
    pixi run python -m unittest discover -s tests -v
或运行本模块：
    pixi run python -m unittest tests.test_console -v
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.console_commands import (
    ConsoleCommandError,
    ConsoleController,
    parse_command_line,
)
from src.main_window import AudioDocument, MainWindow, main as app_main


class _FakePV:
    """轻量级选区/视图状态假对象（纯 Python，无需 GUI）。"""

    def __init__(self, duration=20.0):
        self.duration = duration
        self.sel_s = -1.0
        self.sel_e = -1.0
        self.zoom = 1.0
        self.visible_times = []
        self.focus_ranges = []

    def selection_start_time(self):
        return self.sel_s

    def selection_end_time(self):
        return self.sel_e

    def set_selection(self, start, end=None):
        s = max(0.0, min(float(start), self.duration))
        e = s if end is None else max(0.0, min(float(end), self.duration))
        if e < s:
            s, e = e, s
        self.sel_s, self.sel_e = s, e

    def clear_selection(self):
        self.sel_s = self.sel_e = -1.0

    def ensure_visible(self, t):
        self.visible_times.append(t)
        return True

    def set_zoom_to_range(self, t0, t1):
        self.focus_ranges.append((t0, t1))
        self.zoom = self.duration / max(abs(t1 - t0), 0.05)
        return None

    def set_zoom(self, z):
        self.zoom = z

    def zoom_factor(self):
        return self.zoom

    def overlay_count(self):
        return 0


class _FakeWindow:
    """不依赖 Qt 的假 MainWindow，用于纯逻辑命令分发单测。"""

    def __init__(self):
        sr = 1000
        audio = np.zeros(20 * sr, dtype=np.float32)
        self._docs = [
            SimpleNamespace(title=r"D:\music\alpha.wav", path=r"D:\music\alpha.wav", audio=audio, sr=sr),
            SimpleNamespace(title="[录音 1]", path="", audio=audio, sr=sr),
        ]
        self._doc = self._docs[0]
        self._pv = _FakePV(duration=20.0)
        self._zoom_steps = [0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0]
        self._loop_enabled = False
        self._pitch_shift_semitones = 0.0
        self._zoom_label = SimpleNamespace(text=lambda: f"{self._pv.zoom:g}x")
        self._player = SimpleNamespace(is_playing=False, current_time=0.0)
        self._recorder = SimpleNamespace(is_recording=False)
        self.loaded_paths = []
        self.activated = []
        self.play_calls = []
        self.playback_result = True
        self.step_result = True
        self.stop_calls = 0
        self.fullscreen = False
        self.closed = 0
        self.console_visible = True

    def isFullScreen(self):
        return self.fullscreen

    def is_console_visible(self):
        return self.console_visible

    def set_console_visible(self, visible):
        self.console_visible = bool(visible)
        return self.console_visible

    def _load_files(self, paths):
        self.loaded_paths.append(list(paths))

    def _activate_document(self, doc):
        self._doc = doc
        self.activated.append(doc.title)

    def _start_playback(self, start, end=None):
        self.play_calls.append((start, end))
        return self.playback_result

    def _stop_playback(self):
        self.stop_calls += 1

    def _step_sentence(self, delta):
        if not self.step_result:
            return False
        self._pv.set_selection(1.0, 2.0)
        return True

    def _toggle_loop(self, checked=None):
        self._loop_enabled = (not self._loop_enabled) if checked is None else bool(checked)

    def _zoom_to_index(self, idx):
        idx = max(0, min(idx, len(self._zoom_steps) - 1))
        self._pv.zoom = self._zoom_steps[idx]

    def _zoom_in(self):
        cur = self._pv.zoom
        nxt = next((z for z in self._zoom_steps if z > cur + 1e-9), self._zoom_steps[-1])
        self._pv.zoom = nxt

    def _zoom_out(self):
        cur = self._pv.zoom
        prv = [z for z in self._zoom_steps if z < cur - 1e-9]
        self._pv.zoom = prv[-1] if prv else self._zoom_steps[0]

    def _on_custom_zoom(self, z):
        self._pv.zoom = z

    def _on_toggle_record(self):
        raise AssertionError("fake window should not toggle real recording")

    def _on_clear_overlays(self):
        pass

    def toggle_fullscreen(self, force=None):
        self.fullscreen = (not self.fullscreen) if force is None else bool(force)
        return self.fullscreen

    def close(self):
        self.closed += 1
        return True


class CommandParsingTests(unittest.TestCase):
    """命令行解析（Windows 反斜杠路径、引号、中文、空格）。"""

    def test_quoted_paths_keep_backslashes_and_spaces(self):
        line = 'open "D:\\我的音频 目录\\test clip.wav" \'E:\\other path\\b.mp3\''
        tokens = parse_command_line(line)
        self.assertEqual(tokens, ["open", "D:\\我的音频 目录\\test clip.wav", "E:\\other path\\b.mp3"])

    def test_unquoted_windows_path_keeps_backslashes(self):
        tokens = parse_command_line(r"open D:\plain\dir\sample.wav")
        self.assertEqual(tokens, ["open", r"D:\plain\dir\sample.wav"])

    def test_trailing_backslash_inside_quotes(self):
        tokens = parse_command_line(r'open "D:\dir with space\"')
        self.assertEqual(tokens, ["open", "D:\\dir with space\\"])

    def test_hash_in_filename_is_not_comment(self):
        tokens = parse_command_line('open "D:\\take #1.wav"')
        self.assertEqual(tokens, ["open", "D:\\take #1.wav"])

    def test_empty_and_unbalanced_quotes(self):
        self.assertEqual(parse_command_line("   "), [])
        with self.assertRaises(ConsoleCommandError):
            parse_command_line('open "unclosed')

    def test_unclosed_quote_embedded_in_token_raises(self):
        for line in (
            r'open D:\dir"with space\file.wav',
            'open "a"b"c',
            r"open 'D:\dir\file.wav",
        ):
            with self.subTest(line=line):
                with self.assertRaises(ConsoleCommandError):
                    parse_command_line(line)

    def test_opposite_quotes_inside_quotes_and_trailing_backslash_are_valid(self):
        self.assertEqual(
            parse_command_line(r'open "D:\folder\"'),
            ["open", "D:\\folder\\"],
        )
        self.assertEqual(parse_command_line('open "a\'b"'), ["open", "a'b"])
        self.assertEqual(parse_command_line("open 'a\"b'"), ["open", 'a"b'])
        self.assertEqual(parse_command_line('use ""'), ["use", ""])


class ConsoleLogicTests(unittest.TestCase):
    """纯逻辑命令分发测试（无需 Qt 事件循环，不涉及音频硬件）。"""

    def setUp(self):
        self.win = _FakeWindow()
        self.ctrl = ConsoleController(self.win)

    def test_help_and_question_mark_alias(self):
        text = self.ctrl.execute("help")
        self.assertIn("open", text)
        self.assertIn("fullscreen", text)
        self.assertIn("zoom", text)
        self.assertEqual(text, self.ctrl.execute("?"))
        detail = self.ctrl.execute("help play")
        self.assertIn("play [start [end]]", detail)
        self.assertIn("别名: p", detail)
        self.assertTrue(self.ctrl.completions("fu"), ["fullscreen"])
        self.assertIn("fullscreen", self.ctrl.completions("full"))

    def test_unknown_command_and_bad_args_raise_friendly_error(self):
        for bad in ("nope 1", "sel", "sel a b", "pitch abc", "use 99", "use missing"):
            with self.subTest(bad=bad):
                with self.assertRaises(ConsoleCommandError):
                    self.ctrl.execute(bad)

    def test_open_load_alias_and_files_use(self):
        out = self.ctrl.execute('load "D:\\my songs\\a b.wav" C:\\c.wav')
        self.assertIn("2 个文件", out)
        self.assertEqual(self.win.loaded_paths, [["D:\\my songs\\a b.wav", "C:\\c.wav"]])

        empty_win = _FakeWindow()
        empty_win._docs = []
        empty_win._doc = None
        self.assertIn("尚未加载", ConsoleController(empty_win).execute("files"))

        listing = self.ctrl.execute("ls")
        self.assertIn("[1]", listing)
        self.assertIn("alpha.wav", listing)
        self.assertIn("<-- 当前", listing)
        self.assertIn("[录音 1]", listing)

        self.ctrl.execute("use 2")
        self.assertEqual(self.win._doc.title, "[录音 1]")
        self.ctrl.execute("use alpha")
        self.assertEqual(self.win._doc.title, r"D:\music\alpha.wav")

    def test_selection_mark_clear_and_step(self):
        self.ctrl.execute("sel 2.5 8")
        self.assertEqual((self.win._pv.sel_s, self.win._pv.sel_e), (2.5, 8.0))
        self.ctrl.execute("sel -5 999")  # clamped to duration
        self.assertEqual((self.win._pv.sel_s, self.win._pv.sel_e), (0.0, 20.0))
        self.ctrl.execute("mark 4")
        self.assertEqual((self.win._pv.sel_s, self.win._pv.sel_e), (4.0, 4.0))
        self.assertTrue(self.win._pv.visible_times)
        self.ctrl.execute("sel 3")  # sel 单参数也作为单点标记
        self.assertEqual((self.win._pv.sel_s, self.win._pv.sel_e), (3.0, 3.0))
        self.ctrl.execute("unsel")
        self.assertEqual(self.win._pv.sel_s, -1.0)
        self.ctrl.execute("prev")
        self.assertEqual((self.win._pv.sel_s, self.win._pv.sel_e), (1.0, 2.0))
        self.ctrl.execute("next")
        self.assertEqual((self.win._pv.sel_s, self.win._pv.sel_e), (1.0, 2.0))

    def test_play_variants_and_stop(self):
        self.win._pv.set_selection(2.0, 5.0)
        out = self.ctrl.execute("play")
        self.assertIn("2.000s", out)
        self.assertEqual(self.win.play_calls[-1], (2.0, 5.0))

        self.ctrl.execute("p 1.0 3.5")
        self.assertEqual(self.win.play_calls[-1], (1.0, 3.5))
        self.assertEqual((self.win._pv.sel_s, self.win._pv.sel_e), (1.0, 3.5))

        self.ctrl.execute("play 7")
        self.assertEqual(self.win.play_calls[-1], (7.0, None))

        with self.assertRaises(ConsoleCommandError):
            self.ctrl.execute("play 5 2")
        self.ctrl.execute("stop")
        self.assertEqual(self.win.stop_calls, 1)

        empty_win = _FakeWindow()
        empty_win._doc = None
        with self.assertRaises(ConsoleCommandError):
            ConsoleController(empty_win).execute("play")

    def test_step_failure_returns_no_sentences_without_fake_success(self):
        self.win._pv.set_selection(2.0, 4.0)
        self.win.step_result = False
        for cmd in ("next", "prev"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.ctrl.execute(cmd), "没有可用的句子")
                self.assertEqual(
                    (self.win._pv.selection_start_time(), self.win._pv.selection_end_time()),
                    (2.0, 4.0),
                )

    def test_use_rejects_blank_query_and_reports_negative_index(self):
        for cmd in ('use ""', 'use "   "'):
            with self.subTest(cmd=cmd):
                with self.assertRaises(ConsoleCommandError) as ctx:
                    self.ctrl.execute(cmd)
                self.assertIn("不能为空", str(ctx.exception))
                self.assertEqual(self.win.activated, [])

        with self.assertRaises(ConsoleCommandError) as ctx:
            self.ctrl.execute("use -1")
        self.assertIn("超出范围", str(ctx.exception))
        self.assertIn("-1", str(ctx.exception))
        self.assertEqual(self.win.activated, [])
        self.ctrl.execute("use 2")
        self.assertEqual(self.win._doc.title, "[录音 1]")

    def test_play_uses_view_clamped_bounds_and_rejects_eof_or_failed_start(self):
        self.win._pv.duration = 19.99  # times[-1] 小于音频样本总长 20.0s
        with self.assertRaises(ConsoleCommandError) as ctx:
            self.ctrl.execute("play 999")
        self.assertIn("末尾", str(ctx.exception))
        self.assertEqual(self.win.play_calls, [])

        out = self.ctrl.execute("play -5 100")
        self.assertIn("0.000s – 19.990s", out)
        self.assertEqual(
            (self.win._pv.selection_start_time(), self.win._pv.selection_end_time()),
            (0.0, 19.99),
        )
        self.assertEqual(self.win.play_calls[-1], (0.0, 19.99))

        with self.assertRaises(ConsoleCommandError):
            self.ctrl.execute("play 19.99")
        self.assertEqual(len(self.win.play_calls), 1)

        self.win.playback_result = False
        with self.assertRaises(ConsoleCommandError):
            self.ctrl.execute("play 1 3")

    def test_loop_zoom_pitch_status_fullscreen_console_quit(self):
        self.assertIn("关", self.ctrl.execute("loop"))
        self.assertIn("开启", self.ctrl.execute("loop on"))
        self.assertTrue(self.win._loop_enabled)
        self.ctrl.execute("loop off")
        self.assertFalse(self.win._loop_enabled)

        self.ctrl.execute("zoom in")
        self.assertEqual(self.win._pv.zoom, 2.0)
        self.ctrl.execute("zoom out")
        self.assertEqual(self.win._pv.zoom, 1.0)
        self.ctrl.execute("zoom 4")  # index 4 -> 4x
        self.assertEqual(self.win._pv.zoom, 4.0)
        self.ctrl.execute("zoom 2x")  # multiplier 2.0
        self.assertEqual(self.win._pv.zoom, 2.0)

        st = self.ctrl.execute("info")
        self.assertIn("当前文档", st)
        self.assertIn("全屏状态: 否", st)
        self.assertIn("采样率", st)

        self.assertIn("开", self.ctrl.execute("fullscreen on"))
        self.assertTrue(self.win.fullscreen)
        self.assertIn("关", self.ctrl.execute("fullscreen"))
        self.assertFalse(self.win.fullscreen)

        self.ctrl.execute("console hide")
        self.assertFalse(self.win.console_visible)
        self.ctrl.execute("console show")
        self.assertTrue(self.win.console_visible)

        self.ctrl.execute("exit")
        self.assertEqual(self.win.closed, 1)


class ConsoleGuiTests(unittest.TestCase):
    """基于 offscreen QApplication 的真实 MainWindow + ConsolePanel 集成测试。"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self.win = MainWindow()
        self.win._pitch_engine_warm = True  # 跳过后台 JIT 预热线程，加快测试
        sr = 16000
        dur = 12.0
        t = np.arange(0.0, dur, 1.0 / sr)
        audio = (0.05 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        f0 = np.full_like(t, 220.0, dtype=np.float64)
        conf = np.full_like(t, 0.9, dtype=np.float64)
        self.doc = AudioDocument(
            title="测试音频.wav", path=r"D:\测试音频.wav", audio=audio, sr=sr,
            times=t, f0=f0, confidence=conf, fmin=100.0, fmax=400.0,
        )
        self.win._add_document(self.doc)
        self.win._pitch_spin.setValue(0.0)
        self.win._toggle_loop(False)
        self.panel = self.win._console_panel
        self.ctrl = self.win.console_controller
        self.playback_mock = mock.patch.object(self.win, "_start_playback").start()
        self.addCleanup(mock.patch.stopall)

    def tearDown(self):
        self.win._pitch_spin.setValue(0.0)
        self.win._toggle_loop(False)
        self.win._stop_playback()
        self.win.close()
        self.win.deleteLater()
        self.app.processEvents()

    def test_splitter_layout_and_initial_ratio(self):
        splitter = self.win._main_splitter
        self.assertIs(splitter.widget(0), self.win._left_container)
        self.assertIs(splitter.widget(1), self.panel)
        self.assertGreaterEqual(self.panel.minimumWidth(), 280)

        # 非全屏下把窗口调到 1600 宽，验证右侧约 25%
        self.win.toggle_fullscreen(False)
        self.win.resize(1600, 900)
        self.win.showNormal()
        self.win.resize(1600, 900)
        self.app.processEvents()
        self.win._apply_initial_splitter_sizes()
        self.app.processEvents()
        sizes = splitter.sizes()
        total = sum(sizes)
        self.assertGreater(total, 1000)
        self.assertAlmostEqual(sizes[1] / total, 0.25, delta=0.04)
        self.assertGreaterEqual(self.panel.width(), 280)

        # 面板隐藏 / 恢复
        self.win.set_console_visible(False)
        self.assertFalse(self.panel.isVisibleTo(self.win))
        self.win.set_console_visible(True)
        self.assertTrue(self.panel.isVisibleTo(self.win))

        self.ctrl.execute("console hide")
        self.assertFalse(self.win.is_console_visible())
        self.assertFalse(self.win._console_btn.isChecked())
        # 隐藏后可通过工具栏按钮或 Ctrl+J 恢复
        self.win._console_btn.click()
        self.assertTrue(self.win.is_console_visible())
        self.assertTrue(self.win._console_btn.isChecked())

        inp = self.panel.input_edit
        inp.setFocus()
        self.app.processEvents()
        QTest.keyClick(self.win, Qt.Key.Key_J, Qt.KeyboardModifier.ControlModifier)
        self.app.processEvents()
        self.assertFalse(self.win.is_console_visible())
        QTest.keyClick(self.win, Qt.Key.Key_J, Qt.KeyboardModifier.ControlModifier)
        self.app.processEvents()
        self.assertTrue(self.win.is_console_visible())
        self.assertTrue(self.win._console_btn.isChecked())

    def test_default_fullscreen_in_main_and_f11_toggle(self):
        captured = []

        def factory():
            w = MainWindow()
            w._pitch_engine_warm = True
            captured.append(w)
            return w

        with mock.patch("src.main_window.MainWindow", side_effect=factory):
            with mock.patch("src.main_window.QApplication.exec", return_value=0):
                with mock.patch("src.main_window.sys.exit"):
                    app_main()
        self.assertEqual(len(captured), 1)
        w = captured[0]
        self.assertTrue(w.isFullScreen())
        self.assertTrue(bool(w.windowState() & Qt.WindowState.WindowFullScreen))
        w.toggle_fullscreen(False)
        self.assertFalse(w.isFullScreen())
        w.close()
        w.deleteLater()
        self.app.processEvents()

        # F11 快捷键切换全屏（控制台输入框聚焦时同样生效）
        self.win.toggle_fullscreen(False)
        self.app.processEvents()
        self.assertFalse(self.win.isFullScreen())
        self.panel.input_edit.setFocus()
        self.app.processEvents()
        QTest.keyClick(self.panel.input_edit, Qt.Key.Key_F11)
        self.app.processEvents()
        self.assertTrue(self.win.isFullScreen())
        QTest.keyClick(self.panel.input_edit, Qt.Key.Key_F11)
        self.app.processEvents()
        self.assertFalse(self.win.isFullScreen())
        self.ctrl.execute("fullscreen on")
        self.assertTrue(self.win.isFullScreen())
        self.ctrl.execute("fullscreen off")
        self.assertFalse(self.win.isFullScreen())

    def test_console_focus_shields_space_arrows_l_escape(self):
        self.win._pv.set_selection(2.0, 4.0)
        self.win.set_console_visible(True)
        self.win.show()
        self.app.processEvents()

        inp = self.panel.input_edit
        inp.setFocus()
        self.app.processEvents()
        self.assertIs(QApplication.focusWidget(), inp)

        for key in (Qt.Key.Key_Space, Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_L, Qt.Key.Key_Escape):
            QTest.keyClick(inp, key)
        self.app.processEvents()

        # 选区未移动、未清空；循环未切换；播放未触发
        self.assertEqual(self.win._pv.selection_start_time(), 2.0)
        self.assertEqual(self.win._pv.selection_end_time(), 4.0)
        self.assertFalse(self.win._loop_enabled)
        self.assertFalse(self.win._player.is_playing)
        self.playback_mock.assert_not_called()

        # 方向键确实作用于文本光标移动
        inp.setText("abcd")
        inp.end(False)
        QTest.keyClick(inp, Qt.Key.Key_Left)
        self.assertEqual(inp.cursorPosition(), 3)

        # 移开焦点后 Space / Left 恢复全局快捷键行为
        inp.clearFocus()
        self.win._pv.setFocus()
        self.app.processEvents()
        QTest.keyClick(self.win, Qt.Key.Key_Left)
        self.assertLess(self.win._pv.selection_start_time(), 2.0)

    def test_history_up_down_and_tab_completion(self):
        inp = self.panel.input_edit
        inp.setFocus()
        inp.setText("status")
        QTest.keyClick(inp, Qt.Key.Key_Return)
        inp.setText("pitch 2")
        QTest.keyClick(inp, Qt.Key.Key_Return)
        self.assertEqual(inp.text(), "")

        QTest.keyClick(inp, Qt.Key.Key_Up)
        self.assertEqual(inp.text(), "pitch 2")
        QTest.keyClick(inp, Qt.Key.Key_Up)
        self.assertEqual(inp.text(), "status")
        QTest.keyClick(inp, Qt.Key.Key_Down)
        self.assertEqual(inp.text(), "pitch 2")

        inp.setText("fullsc")
        QTest.keyClick(inp, Qt.Key.Key_Tab)
        self.assertEqual(inp.text(), "fullscreen ")

    def test_playback_and_selection_commands_gui_mocked(self):
        res = self.ctrl.execute("play 1.5 4.0")
        self.assertIn("播放", res)
        self.playback_mock.assert_called_with(1.5, 4.0)
        self.assertEqual(self.win._pv.selection_start_time(), 1.5)
        self.assertEqual(self.win._pv.selection_end_time(), 4.0)

        self.ctrl.execute("stop")  # 真实 _stop_playback 对未播放状态幂等
        self.ctrl.execute("sel 2 6")
        self.assertEqual(self.win._pv.selection_start_time(), 2.0)
        self.ctrl.execute("mark 3.2")
        self.assertAlmostEqual(self.win._pv.selection_start_time(), 3.2)
        self.assertAlmostEqual(self.win._pv.selection_end_time(), 3.2)
        self.ctrl.execute("clear")
        self.assertEqual(self.win._pv.selection_start_time(), -1.0)

        # 通过面板运行错误命令不会抛异常，而是在日志里记录红色错误文本
        out = self.panel.run_command("pitch 99")
        self.assertEqual(out, "")
        self.assertIn("-12 ~ 12", self.panel.log_view.toPlainText())
        self.panel.run_command("mark 2")
        self.assertIn("单点标记", self.panel.log_view.toPlainText())

    def test_pitch_zoom_focus_seek_status_and_file_switch(self):
        self.ctrl.execute("pitch 3.5")
        self.assertAlmostEqual(self.win._pitch_spin.value(), 3.5)
        self.assertAlmostEqual(self.win._pitch_shift_semitones, 3.5)
        self.assertTrue(self.win._pitch_ratio_label.text().startswith("×"))

        self.ctrl.execute("zoom 0")
        self.assertEqual(self.win._zoom_slider.value(), 0)
        self.assertEqual(self.win._zoom_label.text(), "0.25x")
        self.ctrl.execute("zoom 2x")
        self.assertAlmostEqual(self.win._pv.zoom_factor(), 2.0)
        self.assertIn("2", self.win._zoom_label.text())

        self.ctrl.execute("focus 1 3")
        self.assertIn("x", self.win._zoom_label.text())
        self.ctrl.execute("seek 2.5")
        st = self.ctrl.execute("status")
        self.assertIn("12.000s", st)
        self.assertIn("16000 Hz", st)
        self.assertIn("变调:", st)

        # 纯视图缩放命令也应同步视图倍率
        self.ctrl.execute("zoom 3")  # 档位 3 = 2x
        self.assertAlmostEqual(self.win._pv.zoom_factor(), 2.0)

    def test_pitch_reply_matches_rounded_spinbox_value(self):
        out = self.ctrl.execute("pitch 2.25")
        actual = self.win._pitch_spin.value()
        self.assertAlmostEqual(actual, 2.3)
        self.assertAlmostEqual(self.win._pitch_shift_semitones, actual)
        self.assertIn(f"{actual:+.1f}", out)
        self.assertIn(self.win._pitch_ratio_label.text(), out)

    def test_next_prev_on_silent_document_preserve_manual_selection(self):
        silent_f0 = np.full_like(self.doc.f0, np.nan)
        self.win._pv.set_data(
            self.doc.times, silent_f0, self.doc.confidence,
            self.doc.fmin, self.doc.fmax,
        )
        self.assertEqual(self.win._pv.sentences(), [])
        self.win._pv.set_selection(2.0, 4.0)

        for cmd in ("next", "prev"):
            with self.subTest(cmd=cmd):
                out = self.ctrl.execute(cmd)
                self.assertEqual(out, "没有可用的句子")
                self.assertAlmostEqual(self.win._pv.selection_start_time(), 2.0)
                self.assertAlmostEqual(self.win._pv.selection_end_time(), 4.0)
                self.assertEqual(self.win.statusBar().currentMessage(), "没有可用的句子")
        self.playback_mock.assert_not_called()

    def test_play_bounds_match_view_selection_and_failed_start_raises(self):
        times = np.linspace(0.0, 11.99, len(self.doc.times))
        self.win._pv.set_data(
            times, self.doc.f0, self.doc.confidence, self.doc.fmin, self.doc.fmax,
        )
        with self.assertRaises(ConsoleCommandError):
            self.ctrl.execute("play 999")
        with self.assertRaises(ConsoleCommandError):
            self.ctrl.execute("play 11.99")
        self.playback_mock.assert_not_called()

        out = self.ctrl.execute("play -5 100")
        s = self.win._pv.selection_start_time()
        e = self.win._pv.selection_end_time()
        self.assertAlmostEqual(s, 0.0)
        self.assertAlmostEqual(e, 11.99)
        self.assertIn("0.000s – 11.990s", out)
        self.playback_mock.assert_called_once_with(s, e)

        self.playback_mock.return_value = False
        with self.assertRaises(ConsoleCommandError):
            self.ctrl.execute("play 1.0 2.0")

    def test_console_restore_focuses_input_across_toolbar_and_commands(self):
        self.win.toggle_fullscreen(False)
        self.win.show()
        self.win.activateWindow()
        self.app.processEvents()
        btn = self.win._console_btn
        inp = self.panel.input_edit

        # 工具栏按钮隐藏再恢复:勾选态同步,恢复后焦点落在输入框,Space 不再关掉面板
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertFalse(self.win.is_console_visible())
        self.assertFalse(btn.isChecked())
        self.assertIsNot(QApplication.focusWidget(), inp)

        QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertTrue(self.win.is_console_visible())
        self.assertTrue(btn.isChecked())
        self.assertIs(QApplication.focusWidget(), inp)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Space)
        self.app.processEvents()
        self.assertTrue(self.win.is_console_visible())
        self.assertIn(" ", inp.text())
        self.playback_mock.assert_not_called()

        # console 命令与 set_console_visible 路径行为一致
        self.ctrl.execute("console hide")
        self.app.processEvents()
        self.assertFalse(btn.isChecked())
        self.ctrl.execute("console show")
        self.app.processEvents()
        self.assertTrue(btn.isChecked())
        self.assertIs(QApplication.focusWidget(), inp)

        self.win.set_console_visible(False)
        self.win.set_console_visible(True)
        self.app.processEvents()
        self.assertTrue(btn.isChecked())
        self.assertIs(QApplication.focusWidget(), inp)

    def test_rec_and_open_are_mockable(self):
        with mock.patch.object(self.win, "_on_toggle_record") as rec_mock:
            self.panel.run_command("rec")
            rec_mock.assert_called_once_with()

        with mock.patch.object(self.win, "_load_files") as load_mock:
            self.panel.run_command('open "D:\\中文 路径\\file one.wav" D:\\two.wav')
            load_mock.assert_called_once_with(["D:\\中文 路径\\file one.wav", "D:\\two.wav"])

        with mock.patch.object(self.win, "_on_clear_overlays") as clean_mock:
            self.ctrl.execute("clean")
            clean_mock.assert_called_once_with()

        with mock.patch.object(self.win, "close", return_value=True) as close_mock:
            self.ctrl.execute("quit")
            close_mock.assert_called_once_with()


if __name__ == "__main__":
    unittest.main(verbosity=2)
