"""新增实用扩展测试：基频默认范围/缓存、录音回听、升降调快捷操作与快捷键隔离。

运行方式（项目根目录，无需手动设置 CONDA_OVERRIDE_CUDA）：
    pixi run python -m unittest tests.test_features -v
    pixi run python -m unittest discover -s tests -v
"""
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from src.console_commands import ConsoleCommandError
from src.main_window import AudioDocument, MainWindow
from src.pitch_detector import _cache_file_for, extract_pitch, extract_pitch_cached


class _FakeRecorder:
    """内存录音器替身，避免访问真实麦克风。"""

    def __init__(self, audio: np.ndarray, sr: int):
        self._audio = audio
        self._sr = sr
        self.is_recording = False

    def get_default_device(self) -> str:
        return "mock-mic"

    def start(self) -> None:
        self.is_recording = True

    def stop(self) -> tuple[np.ndarray, int]:
        self.is_recording = False
        return self._audio, self._sr


def _make_doc(title: str, sr: int = 16000, duration: float = 6.0, freq: float = 220.0) -> AudioDocument:
    audio = np.zeros(int(sr * duration), dtype=np.float32)
    times = np.linspace(0.0, duration - 0.01, 120)
    f0 = np.full_like(times, freq)
    conf = np.full_like(times, 0.9)
    return AudioDocument(
        title=title, path="", audio=audio, sr=sr,
        times=times, f0=f0, confidence=conf,
        fmin=100.0, fmax=800.0,
    )


class PitchRangeAndCacheTests(unittest.TestCase):
    """默认 fmax 扩到 1000 Hz，缓存键包含 fmin/fmax 并升级 v3。"""

    def test_extract_pitch_default_fmax_is_1000(self):
        captured = {}

        def fake_pyin(y, **kwargs):
            captured.update(kwargs)
            return np.array([220.0, 225.0]), np.array([0.9, 0.8])

        with mock.patch("src.pitch_detector.librosa.pyin", side_effect=fake_pyin):
            times, f0, conf = extract_pitch(np.zeros(16000, dtype=np.float32), 16000)
        self.assertEqual(captured["fmin"], 50.0)
        self.assertEqual(captured["fmax"], 1000.0)
        self.assertEqual(len(times), len(f0))
        self.assertEqual(len(conf), 2)

    def test_cache_key_includes_fmin_fmax_and_v3(self):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(b"fake audio header")
            path = tmp.name
        try:
            default_a = _cache_file_for(path, 16000)
            default_b = _cache_file_for(path, 16000, 50.0, 1000.0)
            old_range = _cache_file_for(path, 16000, 50.0, 500.0)
            other_fmin = _cache_file_for(path, 16000, 60.0, 1000.0)
            self.assertEqual(default_a, default_b)
            self.assertEqual(len({default_a, old_range, other_fmin}), 3)

            with mock.patch(
                "src.pitch_detector.hashlib.sha1", wraps=hashlib.sha1
            ) as sha1_mock:
                _cache_file_for(path, 16000, 50.0, 1000.0)
            key_text = sha1_mock.call_args[0][0].decode("utf-8")
            self.assertIn("|v3", key_text)
            self.assertIn("fmin50.0", key_text)
            self.assertIn("fmax1000.0", key_text)
            self.assertNotIn("|v2", key_text)
        finally:
            os.unlink(path)

    def test_extract_pitch_cached_passes_bounds_and_separates_cache(self):
        audio = np.zeros(16000, dtype=np.float32)
        expected = (
            np.array([0.0, 0.016]),
            np.array([220.0, 220.0]),
            np.array([0.9, 0.9]),
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "sample.wav")
            with open(path, "wb") as f:
                f.write(b"header")
            with (
                mock.patch.dict(os.environ, {"LOCALAPPDATA": tmpdir}),
                mock.patch("src.pitch_detector.extract_pitch", return_value=expected) as ex_mock,
            ):
                r1 = extract_pitch_cached(path, audio, 16000, fmin=60.0, fmax=800.0)
                self.assertIs(r1[0], expected[0])
                self.assertEqual(ex_mock.call_args.kwargs, {"fmin": 60.0, "fmax": 800.0})

                # Same bounds hit cache; different fmax must miss and recompute.
                extract_pitch_cached(path, audio, 16000, fmin=60.0, fmax=800.0)
                self.assertEqual(ex_mock.call_count, 1)
                extract_pitch_cached(path, audio, 16000, fmin=60.0, fmax=1000.0)
                self.assertEqual(ex_mock.call_count, 2)


class FeatureGuiTests(unittest.TestCase):
    """基于 offscreen QApplication 的真实 MainWindow 集成测试（硬件全部 mock）。"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self.win = self._new_window()
        self.addCleanup(self._cleanup_window, self.win)

    def _new_window(self) -> MainWindow:
        win = MainWindow()
        win._pitch_engine_warm = True  # 跳过后台 JIT 预热
        win._pitch_spin.setValue(0.0)
        win._toggle_loop(False)
        return win

    def _cleanup_window(self, win: MainWindow):
        win._pitch_spin.setValue(0.0)
        win._toggle_loop(False)
        win._stop_playback()
        win.close()
        win.deleteLater()
        self.app.processEvents()

    def _install_recorder(
        self, win: MainWindow, duration: float = 2.0, sr: int = 16000, freq: float = 440.0
    ):
        n = int(sr * duration)
        audio = (0.1 * np.sin(2 * np.pi * freq * np.arange(n) / sr)).astype(np.float32)
        rec = _FakeRecorder(audio, sr)
        win._recorder = rec
        t_rel = np.linspace(0.0, duration - 0.02, 40)
        f0 = np.full_like(t_rel, freq)
        conf = np.full_like(t_rel, 0.85)
        return rec, (t_rel, f0, conf)

    def _record_overlay_once(self, win: MainWindow, anchor: float, duration: float = 2.0) -> None:
        _, pitch_res = self._install_recorder(win, duration=duration)
        win._pv.set_selection(anchor)
        with mock.patch("src.main_window.extract_pitch", return_value=pitch_res):
            win._on_toggle_record()
            self.assertTrue(win._recorder.is_recording)
            win._on_toggle_record()
        self.assertFalse(win._recorder.is_recording)

    # ── Recording overlay + playback ─────────────────────────────

    def test_record_overlay_saves_take_and_numbering(self):
        self.win._add_document(_make_doc("参考.wav"))
        self._record_overlay_once(self.win, anchor=2.0, duration=2.0)
        self.assertEqual(len(self.win._takes), self.win._pv.overlay_count())
        self.assertEqual(len(self.win._takes), 1)
        take1 = self.win._takes[0]
        self.assertAlmostEqual(take1.anchor, 2.0)
        self.assertAlmostEqual(take1.duration, 2.0)
        self.assertEqual(take1.sr, 16000)
        self.assertIn("回听录音", self.win.statusBar().currentMessage())
        self.assertIn("play-take", self.win.statusBar().currentMessage())

        self._record_overlay_once(self.win, anchor=4.5, duration=1.5)
        self.assertEqual(len(self.win._takes), self.win._pv.overlay_count())
        self.assertEqual(len(self.win._takes), 2)
        self.assertAlmostEqual(self.win._takes[1].anchor, 4.5)
        self.assertAlmostEqual(self.win._takes[1].duration, 1.5)
        self.assertIn("#2", self.win.statusBar().currentMessage())
        # Yellow overlay times are placed on the absolute timeline at anchor.
        self.assertAlmostEqual(float(self.win._pv._overlays[0]["times"][0]), 2.0, places=5)

    def test_play_take_offsets_playhead_and_reuses_stop_ui(self):
        self.win._add_document(_make_doc("参考.wav"))
        self._record_overlay_once(self.win, anchor=2.0, duration=3.0)
        self._record_overlay_once(self.win, anchor=5.0, duration=2.0)
        take1, take2 = self.win._takes

        fake_player = SimpleNamespace(
            play=mock.Mock(return_value=True), stop=mock.Mock(),
            is_playing=True, current_time=0.5,
        )
        self.win._player = fake_player
        self.win._loop_enabled = True

        self.assertTrue(self.win._play_take(1))
        self.assertEqual(fake_player.play.call_count, 1)
        args, kwargs = fake_player.play.call_args
        self.assertIs(args[0], take1.audio)
        self.assertEqual(args[1], take1.sr)
        self.assertEqual(kwargs, {"start": 0.0, "end": None, "loop": True})
        self.assertAlmostEqual(self.win._play_offset, 2.0)
        self.assertEqual(self.win._play_btn.text(), "停止")
        self.assertTrue(self.win._play_timer.isActive())

        # current_time is relative to take start (0.0); timeline playhead = + anchor.
        fake_player.current_time = 1.25
        self.win._on_play_tick()
        self.assertAlmostEqual(self.win._pv._playhead_time, 3.25)
        self.assertEqual(self.win._playback_pos.text(), "3.250s")

        # None replays the most recent take.
        self.assertTrue(self.win._play_take(None))
        self.assertAlmostEqual(self.win._play_offset, take2.anchor)
        # Out-of-range indices return False without calling player.play.
        before_calls = fake_player.play.call_count
        self.assertFalse(self.win._play_take(0))
        self.assertFalse(self.win._play_take(-1))
        self.assertFalse(self.win._play_take(3))
        self.assertEqual(fake_player.play.call_count, before_calls)

        # Normal playback resets offset to 0; stop resets play UI and offset.
        self.win._playback_audio = mock.Mock(return_value=(take1.audio, take1.sr))
        self.assertTrue(self.win._start_playback(0.0, 1.0))
        self.assertAlmostEqual(self.win._play_offset, 0.0)
        self.win._stop_playback()
        self.assertAlmostEqual(self.win._play_offset, 0.0)
        self.assertEqual(self.win._play_btn.text(), "播放")
        self.assertFalse(self.win._play_timer.isActive())

    def test_play_take_empty_failure_and_exception_paths(self):
        self.assertFalse(self.win._play_take(None))
        self.assertFalse(self.win._play_take(1))
        self.win._add_document(_make_doc("参考.wav"))
        self._record_overlay_once(self.win, anchor=1.0)

        fake_player = SimpleNamespace(
            play=mock.Mock(side_effect=RuntimeError("device missing")),
            stop=mock.Mock(), is_playing=False, current_time=0.0,
        )
        self.win._player = fake_player
        with mock.patch.object(QMessageBox, "critical") as crit_mock:
            self.assertFalse(self.win._play_take(1))
            self.assertTrue(crit_mock.called)
        self.assertEqual(self.win._play_offset, 0.0)
        self.assertEqual(self.win._play_btn.text(), "播放")

        fake_player.play.side_effect = None
        fake_player.play.return_value = False
        self.assertFalse(self.win._play_take(1))
        self.assertEqual(self.win._play_offset, 0.0)

    def test_takes_cleared_on_clear_and_document_switch(self):
        doc1 = _make_doc("文档1.wav")
        doc2 = _make_doc("文档2.wav", freq=330.0)
        self.win._add_document(doc1)
        self._record_overlay_once(self.win, anchor=1.0)
        self.assertEqual(len(self.win._takes), 1)

        self.win._on_clear_overlays()
        self.assertEqual(self.win._takes, [])
        self.assertEqual(self.win._pv.overlay_count(), 0)
        self.assertFalse(self.win._play_take(None))

        # After clear, new take numbering restarts from #1.
        self._record_overlay_once(self.win, anchor=1.5)
        self.assertEqual(len(self.win._takes), 1)
        self.assertIn("#1", self.win.statusBar().currentMessage())

        # Switching document clears overlays and takes together.
        self.win._add_document(doc2)
        self.assertIs(self.win._doc, doc2)
        self.assertEqual(self.win._takes, [])
        self.assertEqual(self.win._pv.overlay_count(), 0)

        # Direct _activate_document call maintains the invariant too.
        self.win._activate_document(doc1)
        self._record_overlay_once(self.win, anchor=0.5)
        self.assertEqual(len(self.win._takes), 1)
        self.win._activate_document(doc2)
        self.assertEqual(self.win._takes, [])

    def test_standalone_recording_without_doc_keeps_document_branch(self):
        # Fresh window has _doc is None.
        self.assertIsNone(self.win._doc)
        for expected_idx in (1, 2):
            self.win._doc = None  # 保持无激活文档场景
            _, pitch_res = self._install_recorder(self.win, duration=1.0)
            with mock.patch("src.main_window.extract_pitch", return_value=pitch_res):
                self.win._on_toggle_record()
                self.win._on_toggle_record()
            self.assertEqual(len(self.win._docs), expected_idx)
            self.assertEqual(self.win._doc.title, f"[录音 {expected_idx}]")
            self.assertEqual(self.win._takes, [])
            self.assertEqual(self.win._pv.overlay_count(), 0)

    def test_play_take_button_and_console_commands(self):
        self.win._add_document(_make_doc("参考.wav"))
        self._record_overlay_once(self.win, anchor=2.0, duration=3.2)
        self._record_overlay_once(self.win, anchor=4.5, duration=1.5)
        take1, take2 = self.win._takes

        fake_player = SimpleNamespace(
            play=mock.Mock(return_value=True), stop=mock.Mock(),
            is_playing=False, current_time=0.0,
        )
        self.win._player = fake_player

        # Toolbar button replays latest take.
        self.win._play_take_btn.click()
        self.assertAlmostEqual(self.win._play_offset, take2.anchor)

        listing = self.win.console_controller.execute("takes")
        self.assertIn("[1]", listing)
        self.assertIn("[2]", listing)
        self.assertIn("落点 2.00s", listing)
        self.assertIn("时长 3.20s", listing)

        out_last = self.win.console_controller.execute("play-take")
        self.assertIn("已回听录音 #2", out_last)
        self.assertIn("落点 4.50s", out_last)
        self.assertIn("时长 1.50s", out_last)

        out_first = self.win.console_controller.execute("play-take 1")
        self.assertIn("已回听录音 #1", out_first)
        self.assertAlmostEqual(self.win._play_offset, take1.anchor)

        self.win.console_controller.execute("ptake 0")
        self.assertAlmostEqual(self.win._play_offset, take2.anchor)
        self.assertIn("ptake", self.win.console_controller.execute("help play-take"))
        self.assertIn("ptake", self.win.console_controller.completions("pt"))
        self.assertIn("play-take", self.win.console_controller.completions("play-t"))

        for bad in (
            "play-take -1", "play-take 3", "play-take abc", "play-take 1.5",
            "play-take 1 2", "play-take +-1", "play-take ++1", "play-take ²",
            "play-take +1", "play-take +0", "play-take -0",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ConsoleCommandError) as ctx:
                    self.win.console_controller.execute(bad)
                if bad != "play-take 1 2":
                    self.assertIn("2", str(ctx.exception))

        # Playback failure from window surfaces as friendly command error.
        with mock.patch.object(self.win, "_play_take", return_value=False):
            with self.assertRaises(ConsoleCommandError):
                self.win.console_controller.execute("play-take 1")

        # Clearing makes takes / play-take report empty state cleanly.
        self.win._on_clear_overlays()
        empty_listing = self.win.console_controller.execute("takes")
        self.assertIn("没有叠加录音", empty_listing)
        self.assertIn("rec", empty_listing)
        with self.assertRaises(ConsoleCommandError) as ctx:
            self.win.console_controller.execute("play-take")
        self.assertIn("rec", str(ctx.exception))

    # ── Pitch buttons / commands / shortcuts ──────────────────────

    def test_pitch_buttons_step_reset_and_clamp(self):
        self.win._pitch_spin.setValue(0.0)
        self.win._pitch_down_btn.click()
        self.assertAlmostEqual(self.win._pitch_spin.value(), -1.0)
        self.win._pitch_up_btn.click()
        self.assertAlmostEqual(self.win._pitch_spin.value(), 0.0)
        self.win._pitch_up_btn.click()
        self.assertAlmostEqual(self.win._pitch_spin.value(), 1.0)
        self.win._pitch_reset_btn.click()
        self.assertAlmostEqual(self.win._pitch_spin.value(), 0.0)

        self.win._pitch_spin.setValue(11.5)
        self.win._pitch_up_btn.click()
        self.assertAlmostEqual(self.win._pitch_spin.value(), 12.0)
        self.win._pitch_up_btn.click()
        self.assertAlmostEqual(self.win._pitch_spin.value(), 12.0)
        self.win._pitch_spin.setValue(-12.0)
        self.win._pitch_down_btn.click()
        self.assertAlmostEqual(self.win._pitch_spin.value(), -12.0)
        self.assertEqual(
            self.win._pitch_ratio_label.text(), self.win._ratio_text(-12.0)
        )

        # step_pitch is based on actual current spinbox value and clamps.
        self.win._pitch_spin.setValue(3.2)
        self.win.step_pitch(0.5)
        self.assertAlmostEqual(self.win._pitch_spin.value(), 3.7, places=5)
        self.win.reset_pitch()
        self.assertAlmostEqual(self.win._pitch_spin.value(), 0.0)

    def test_pitch_command_variants_and_errors(self):
        ctrl = self.win.console_controller
        self.assertIn("+2.3", ctrl.execute("pitch 2.25"))
        self.assertIn("+3.3", ctrl.execute("pitch up"))
        self.assertAlmostEqual(self.win._pitch_spin.value(), 3.3)
        ctrl.execute("pitch down 1.5")
        self.assertAlmostEqual(self.win._pitch_spin.value(), 1.8)
        self.assertAlmostEqual(self.win._pitch_shift_semitones, 1.8)
        self.assertIn("0.0", ctrl.execute("pitch reset"))
        self.assertAlmostEqual(self.win._pitch_spin.value(), 0.0)

        ctrl.execute("pitch 4")
        ctrl.execute("pitch orig")
        self.assertAlmostEqual(self.win._pitch_spin.value(), 0.0)
        ctrl.execute("pitch up 2.5")
        self.assertAlmostEqual(self.win._pitch_spin.value(), 2.5)

        self.win._pitch_spin.setValue(12.0)
        for bad in ("pitch up", "pitch up 0.5"):
            with self.assertRaises(ConsoleCommandError):
                ctrl.execute(bad)
        self.assertAlmostEqual(self.win._pitch_spin.value(), 12.0)

        self.win._pitch_spin.setValue(-12.0)
        with self.assertRaises(ConsoleCommandError):
            ctrl.execute("pitch down")

        self.win._pitch_spin.setValue(0.0)
        for bad in (
            "pitch", "pitch abc", "pitch 99", "pitch up 0", "pitch down 0",
            "pitch up -1", "pitch down -0.5", "pitch up abc", "pitch up nan",
            "pitch up inf", "pitch up 1 2", "pitch reset 1",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ConsoleCommandError):
                    ctrl.execute(bad)
        self.assertAlmostEqual(self.win._pitch_spin.value(), 0.0)

    def test_up_down_shortcut_console_history_vs_main_pitch(self):
        self.win.toggle_fullscreen(False)
        self.win.show()
        self.win.activateWindow()
        self.win.set_console_visible(True)
        self.app.processEvents()

        panel = self.win._console_panel
        inp = panel.input_edit
        inp.setFocus()
        inp.setText("pitch 2")
        QTest.keyClick(inp, Qt.Key.Key_Return)
        self.app.processEvents()
        self.assertAlmostEqual(self.win._pitch_spin.value(), 2.0)

        # Reset spin to 0; history is [..., "pitch 2"].
        self.win._pitch_spin.setValue(0.0)
        inp.setFocus()
        self.app.processEvents()
        self.assertIs(QApplication.focusWidget(), inp)
        QTest.keyClick(inp, Qt.Key.Key_Up)
        self.app.processEvents()
        self.assertEqual(inp.text(), "pitch 2")
        self.assertAlmostEqual(self.win._pitch_spin.value(), 0.0)

        QTest.keyClick(inp, Qt.Key.Key_Down)
        self.app.processEvents()
        self.assertAlmostEqual(self.win._pitch_spin.value(), 0.0)

        # Curve view / main window focus: Up +1 st, Down -1 st, clamped.
        inp.clearFocus()
        self.win._pv.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.win.activateWindow()
        self.app.processEvents()
        self.assertFalse(self.win._console_has_focus())
        focus_w = QApplication.focusWidget() or self.win

        QTest.keyClick(focus_w, Qt.Key.Key_Up)
        self.app.processEvents()
        self.assertAlmostEqual(self.win._pitch_spin.value(), 1.0)
        QTest.keyClick(focus_w, Qt.Key.Key_Down)
        self.app.processEvents()
        self.assertAlmostEqual(self.win._pitch_spin.value(), 0.0)

        self.win._pitch_spin.setValue(12.0)
        QTest.keyClick(focus_w, Qt.Key.Key_Up)
        self.app.processEvents()
        self.assertAlmostEqual(self.win._pitch_spin.value(), 12.0)
        self.win._pitch_spin.setValue(-12.0)
        QTest.keyClick(focus_w, Qt.Key.Key_Down)
        self.app.processEvents()
        self.assertAlmostEqual(self.win._pitch_spin.value(), -12.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
