"""Regression tests for resilient LiveInput, any_combat detection, and AutoCombatTriggerTask."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.daily_flow.actions import LeaseBusy
from src.daily_flow.modules import combat
from src.daily_flow.window_retry import INTERRUPTIONS, WindowTemporarilyBlocked
from src import estate_live as live


class FakeTaskDisabled(Exception):
    pass


class FakeFinished(Exception):
    pass


class FakeTriggerTask:
    def __init__(self):
        self.default_config = {'_enabled': False}
        self.config_type = {}
        self.config_description = {}
        self.config = {'_enabled': True}
        self.enabled = True
        self.executor = SimpleNamespace(
            frame=None,
            feature_set=SimpleNamespace(check_size=lambda frame: True, feature_exists=lambda k: False, feature_dict={}),
            method=SimpleNamespace(hwnd_window=SimpleNamespace(hwnd=100, visible_monitors=[])),
            interaction=Mock(),
        )
        self.log_warning = Mock()
        self.info_set = Mock()

    def disable(self):
        self.enabled = False
        self.config['_enabled'] = False


def load_trigger_task():
    source = Path(__file__).resolve().parents[1] / 'src' / 'tasks' / 'AutoCombatTriggerTask.py'
    spec = importlib.util.spec_from_file_location('auto_combat_trigger_under_test', source)
    module = importlib.util.module_from_spec(spec)
    doubles = {
        'ok': SimpleNamespace(TriggerTask=FakeTriggerTask),
        'ok.ui.qt.kit': SimpleNamespace(icon=lambda name: name),
        'ok.task.exceptions': SimpleNamespace(
            FinishedException=FakeFinished,
            TaskDisabledException=FakeTaskDisabled,
        ),
    }
    with patch.dict(sys.modules, doubles):
        spec.loader.exec_module(module)
    return module


class AnyCombatDetectionTests(unittest.TestCase):
    def _step(self, hits, *, any_combat=True, parry=True, dodge=True):
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        player = combat.Player(any_combat=any_combat)
        task = SimpleNamespace(config={combat.OPTIONAL['parry']: parry, combat.OPTIONAL['dodge']: dodge})

        def hit(name, x, y, r, b, threshold=.9, scale=1.0):
            pt = hits.get(name) if scale == 1.0 else None
            return pt if pt and x <= pt[0] < r and y <= pt[1] < b else None

        hit.scaled = True
        return player.step(frame, task, hit)

    def test_any_combat_rejects_overworld_and_shift_only(self):
        # No E key -> unknown
        self.assertEqual(self._step({'combat_shift': (1820, 630)})['page'], 'unknown')
        # E key + shift alone (overworld sprint HUD) -> unknown
        self.assertEqual(
            self._step({'combat_e_key': (1768, 897), 'combat_shift': (1820, 630)})['page'],
            'unknown',
        )

    def test_any_combat_accepts_combat_exclusive_indicators(self):
        for indicator in ('combat_guard_hint', 'combat_lock_hint'):
            pos = (1820, 590) if indicator == 'combat_guard_hint' else (1820, 550)
            st = self._step({'combat_e_key': (1768, 897), indicator: pos})
            self.assertEqual(st['page'], 'combat')
            self.assertEqual(st['label'], '自由战斗')
            self.assertFalse(st['timed'])

        # Central parry prompt + E key anchor
        st = self._step({
            'combat_e_key': (1768, 897),
            'combat_parry_icon': (960, 705),
            'combat_parry_text': (960, 737),
        })
        self.assertEqual(st['page'], 'combat')
        self.assertTrue(st['parry'])
        self.assertFalse(st['dodge'])

    def test_any_combat_off_still_requires_clock_or_single(self):
        st = self._step(
            {'combat_e_key': (1768, 897), 'combat_guard_hint': (1820, 590)},
            any_combat=False,
        )
        self.assertEqual(st['page'], 'unknown')


class AutoCombatTriggerTaskTests(unittest.TestCase):
    def setUp(self):
        self.module = load_trigger_task()
        self.task = self.module.AutoCombatTriggerTask()
        self.task.config = dict(self.task.default_config, _enabled=True)
        self.task.executor.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

    def test_defaults_and_settings_layout(self):
        self.assertIs(self.task.default_config[combat.ATTACK], True)
        self.assertIs(self.task.default_config[combat.OPTIONAL['parry']], True)
        self.assertIs(self.task.default_config[combat.OPTIONAL['dodge']], True)
        self.assertIs(self.task.default_config[self.module.ANY_COMBAT], True)
        self.assertIs(self.task.default_config[self.module.BG_INPUT], True)
        self.assertEqual(self.task.default_config['大招 Q'], False)
        self.assertEqual(self.task.default_config['技能 E'], False)

    def test_stays_enabled_when_not_in_combat_or_unfocused_or_busy(self):
        player = SimpleNamespace(step=Mock(return_value={'page': 'unknown'}))
        with patch.object(self.module, '_f10_pressed', return_value=False), \
             patch.object(self.task, '_get_player', return_value=player):
            self.assertFalse(self.task.run())
        self.assertTrue(self.task.enabled)

        # In combat but unfocused -> waits without disabling
        player.step.return_value = {'page': 'combat'}
        with patch.object(self.module, '_f10_pressed', return_value=False), \
             patch.object(self.task, '_get_player', return_value=player), \
             patch.object(self.task, '_is_game_foreground', return_value=False):
            self.assertFalse(self.task.run())
        self.assertTrue(self.task.enabled)

        # In combat, focused, idle, but lease busy -> returns False, stays enabled
        self.task._last_manual = 0.0
        with patch.object(self.module, '_f10_pressed', return_value=False), \
             patch.object(self.task, '_get_player', return_value=player), \
             patch.object(self.task, '_is_game_foreground', return_value=True), \
             patch.object(self.module, '_manual_override_active', return_value=False), \
             patch.object(self.module, 'acquire_window_lease', side_effect=LeaseBusy('busy')):
            self.assertFalse(self.task.run())
        self.assertTrue(self.task.enabled)

    def test_yields_during_manual_keys_and_takes_over_after_idle_delay(self):
        player = SimpleNamespace(step=Mock(return_value={'page': 'combat'}))
        clock = [10.0]
        lease = Mock()
        native = SimpleNamespace(on_destroy=Mock())
        self.task.executor.interaction.foreground_input.return_value = native
        with patch.object(self.module, 'monotonic', side_effect=lambda: clock[0]), \
             patch.object(self.module, '_f10_pressed', return_value=False), \
             patch.object(self.task, '_get_player', return_value=player), \
             patch.object(self.task, '_is_game_foreground', return_value=True), \
             patch.object(self.module, 'acquire_window_lease', return_value=lease), \
             patch.object(self.module, 'run_combat', return_value='done') as run_combat_mock:
            # User holding movement key -> yield
            with patch.object(self.module, '_manual_override_active', return_value=True):
                self.assertFalse(self.task.run())
            run_combat_mock.assert_not_called()

            # Just released (0.1s < 0.35s) -> still waiting
            clock[0] = 10.1
            with patch.object(self.module, '_manual_override_active', return_value=False):
                self.assertFalse(self.task.run())
            run_combat_mock.assert_not_called()

            # Idle >= 0.35s -> takes over
            clock[0] = 10.4
            with patch.object(self.module, '_manual_override_active', return_value=False):
                self.assertTrue(self.task.run())
            run_combat_mock.assert_called_once()
            self.task.executor.interaction.foreground_input.assert_called_once_with(
                allow_pending=True, no_steal_focus=True, background=True, refresh=True,
            )
            native.on_destroy.assert_called_once()
            lease.release.assert_called_once()
            self.assertTrue(self.task.enabled)

    def test_transient_exception_does_not_disable_trigger(self):
        player = SimpleNamespace(step=Mock(return_value={'page': 'combat'}))
        lease = Mock()
        self.task.executor.interaction.foreground_input.side_effect = RuntimeError('boom')
        with patch.object(self.module, '_f10_pressed', return_value=False), \
             patch.object(self.task, '_get_player', return_value=player), \
             patch.object(self.task, '_is_game_foreground', return_value=True), \
             patch.object(self.module, '_manual_override_active', return_value=False), \
             patch.object(self.module, 'acquire_window_lease', return_value=lease):
            self.assertFalse(self.task.run())
        self.assertTrue(self.task.enabled)
        lease.release.assert_called_once()

    def test_f10_disables_and_stops(self):
        with patch.object(self.module, '_f10_pressed', return_value=True):
            with self.assertRaises(FakeTaskDisabled):
                self.task.run()
        self.assertFalse(self.task.enabled)

    def test_f10_grace_window_prevents_instant_self_disable(self):
        import time
        self.task._hotkey_grace_until = time.monotonic() + 1.0
        player = SimpleNamespace(step=Mock(return_value={'page': 'unknown'}))
        with patch.object(self.module, '_f10_pressed', return_value=True), \
             patch.object(self.task, '_get_player', return_value=player):
            self.assertFalse(self.task.run())
        self.assertTrue(self.task.enabled)

    def test_handle_f10_toggle_on_off_and_stop_onetime(self):
        from src import hotkey

        class _FakeAutoCombatTriggerTask:
            def __init__(self):
                self.enabled = False
                self._hotkey_grace_until = 0.0
                self.statuses = []

            def enable(self):
                self.enabled = True

            def disable(self):
                self.enabled = False

            def _set_status(self, text):
                self.statuses.append(text)

        trigger = _FakeAutoCombatTriggerTask()
        trigger.__class__.__name__ = 'AutoCombatTriggerTask'
        executor = SimpleNamespace(trigger_tasks=[trigger], current_task=None, paused=True, start=Mock())

        with patch.object(hotkey, '_last_toggle', 0.0), \
             patch.object(hotkey, '_emit_notice'), \
             patch.object(hotkey, '_update_task_ui'):
            # First press enables and unpauses executor
            self.assertEqual(hotkey.handle_f10_toggle(executor, now=10.0), 'enabled')
            self.assertTrue(trigger.enabled)
            self.assertGreater(trigger._hotkey_grace_until, 0.0)
            executor.start.assert_called_once()

            # Immediate repeat within debounce window is ignored
            self.assertEqual(hotkey.handle_f10_toggle(executor, now=10.1), 'debounced')
            self.assertTrue(trigger.enabled)

            # Second press disables
            self.assertEqual(hotkey.handle_f10_toggle(executor, now=11.0), 'disabled')
            self.assertFalse(trigger.enabled)

            # If a one-time task is running, F10 stops it instead of enabling trigger
            onetime = SimpleNamespace(name='一键日常', disable=Mock())
            executor.current_task = onetime
            self.assertEqual(hotkey.handle_f10_toggle(executor, now=12.0), 'stopped_onetime')
            onetime.disable.assert_called_once()
            self.assertFalse(trigger.enabled)

            # Stopping a running one-time task while trigger is enabled sets grace window
            trigger.enabled = True
            trigger._hotkey_grace_until = 0.0
            executor.current_task = onetime
            onetime.disable.reset_mock()
            self.assertEqual(hotkey.handle_f10_toggle(executor, now=13.0), 'stopped_onetime')
            onetime.disable.assert_called_once()
            self.assertTrue(trigger.enabled)
            self.assertGreater(trigger._hotkey_grace_until, 0.0)

            # Stopping while game launcher is waiting cancels start without toggling trigger
            executor.current_task = None
            executor.start_controller = SimpleNamespace(starting=True, cancel_start=Mock())
            self.assertEqual(hotkey.handle_f10_toggle(executor, now=14.0), 'stopped_onetime')
            executor.start_controller.cancel_start.assert_called_once()
            self.assertTrue(trigger.enabled)

            # Stopping while a one-time task is queued disables it without toggling trigger
            executor.start_controller.starting = False
            queued = SimpleNamespace(name='咖啡工坊', enabled=True, disable=Mock())
            executor.onetime_task_queue = [queued]
            self.assertEqual(hotkey.handle_f10_toggle(executor, now=15.0), 'stopped_onetime')
            queued.disable.assert_called_once()
            self.assertTrue(trigger.enabled)

    def test_enable_and_on_create_wake_paused_executor(self):
        self.task.executor.paused = True
        self.task.executor.thread = None
        self.task.executor.exit_event = SimpleNamespace(is_set=lambda: False)
        self.task.executor.start = Mock()
        self.task.enabled = False
        self.task.enable()
        self.assertTrue(self.task.enabled)
        self.task.executor.start.assert_called_once()

        self.task.executor.start.reset_mock()
        self.task.on_create()
        self.task.executor.start.assert_called_once()

    def test_frame_none_schedules_auto_connect_and_in_combat_flag_tracks_fight(self):
        import src.windows as win_mod
        self.task.executor.frame = None
        self.task._last_reconnect_try = 0.0
        with patch.object(self.module, '_f10_pressed', return_value=False), \
             patch.object(win_mod, '_schedule_auto_connect') as sched:
            self.assertFalse(self.task.run())
        sched.assert_called_once()
        self.assertFalse(self.task._in_combat)

        self.task.executor.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        player = SimpleNamespace(step=Mock(return_value={'page': 'combat'}))
        lease = Mock()
        native = SimpleNamespace(on_destroy=Mock())
        self.task.executor.interaction.foreground_input.return_value = native
        seen_in_combat = []

        def fake_fight(*args, **kwargs):
            seen_in_combat.append(self.task._in_combat)
            return 'done'

        with patch.object(self.module, '_f10_pressed', return_value=False), \
             patch.object(self.task, '_get_player', return_value=player), \
             patch.object(self.task, '_is_game_foreground', return_value=False), \
             patch.object(self.module, 'acquire_window_lease', return_value=lease), \
             patch.object(self.module, 'run_combat', side_effect=fake_fight):
            self.assertTrue(self.task.run())
        self.assertEqual(seen_in_combat, [True])
        self.assertFalse(self.task._in_combat)

    def test_post_device_release_reactivates_and_bg_click_skips_occluded_setcursor(self):
        driver, ident, win, fake_post = ResilientLiveInputTests()._make_driver(background=True, allow_pending=True)
        dev, code = driver._key_controller('left')
        dev.press(code)
        dev.release(code)
        self.assertEqual(fake_post.try_activate.call_count, 2)
        with patch.object(live.Window, 'identify', return_value=ident), \
             patch.object(live.win32api, 'GetAsyncKeyState', return_value=0), \
             patch.object(live.win32gui, 'ClientToScreen', return_value=(100, 100)), \
             patch.object(live.win32gui, 'WindowFromPoint', return_value=999), \
             patch.object(live.win32api, 'SetCursorPos') as set_cursor:
            driver.click(100, 100)
        set_cursor.assert_not_called()
        fake_post.click.assert_called_once()


class ResilientLiveInputTests(unittest.TestCase):
    def _make_driver(self, *, background=False, allow_pending=False, no_steal_focus=False):
        from ok.device.capture_methods.windows_graphics import WindowsGraphicsCaptureMethod
        ident = live.Window(20, 100, 1.0, r'C:\game\SilverPalaceClient-Win64-Shipping.exe',
                            'SilverPalace  ', 'UnrealWindow', (1920, 1080))
        win = SimpleNamespace(hwnd=20, top_hwnd=20, top_offset_x=0, top_offset_y=0, visible_monitors=[])
        capture = SimpleNamespace(hwnd_window=win, capture_hwnd=20, get_abs_cords=lambda x, y: (x, y))
        fake_post = Mock()
        fake_post.hwnd_window = win
        with patch.object(live, '_selected', ident), \
             patch.object(live, 'isinstance', side_effect=lambda obj, cls: (
                 obj is capture if cls is WindowsGraphicsCaptureMethod else isinstance(obj, cls))), \
             patch.object(live.Window, 'identify', return_value=ident), \
             patch.object(live, 'integrity', return_value=0x2000), \
             patch.object(live.win32api, 'GetAsyncKeyState', return_value=0), \
             patch.object(live.win32gui, 'GetForegroundWindow', return_value=99 if background else 20), \
             patch.object(live, 'LOCK', SimpleNamespace(exists=lambda: True)), \
             patch('ok.device.interaction_methods.post_message.PostMessageInteraction', return_value=fake_post):
            driver = live.LiveInput(
                capture,
                allow_pending=allow_pending,
                no_steal_focus=no_steal_focus,
                background=background,
            )
        return driver, ident, win, fake_post

    def test_allow_pending_bypasses_lock_and_background_routes_postmessage(self):
        driver, ident, win, fake_post = self._make_driver(background=True, allow_pending=True)
        with patch.object(live.Window, 'identify', return_value=ident), \
             patch.object(live.win32api, 'GetAsyncKeyState', return_value=0), \
             patch.object(live.win32gui, 'GetForegroundWindow', return_value=999):
            # Does NOT require foreground in background mode
            driver.check()
            self.assertTrue(driver.clickable())
            driver.send_key('shift', down_time=0.02)
            fake_post.send_key.assert_called_once_with('shift', down_time=0.02)
            dev, code = driver._key_controller('left')
            dev.press(code)
            dev.release(code)
            fake_post.mouse_down.assert_called_once()
            fake_post.mouse_up.assert_called_once()
        driver.on_destroy()
        self.assertNotIn(driver, win.visible_monitors)

    def test_unfocused_with_manual_keys_is_blocked_not_hard_stop(self):
        driver, ident, _, _ = self._make_driver(allow_pending=True, no_steal_focus=True)
        INTERRUPTIONS.clear()
        with patch.object(live.Window, 'identify', return_value=ident), \
             patch.object(live.win32gui, 'GetForegroundWindow', return_value=999), \
             patch.object(live.win32api, 'GetAsyncKeyState', side_effect=lambda k: 0x8000 if k == 18 else 0):
            with self.assertRaises(WindowTemporarilyBlocked):
                driver.check()
        self.assertIsNone(INTERRUPTIONS.hard_stop)
        self.assertTrue(INTERRUPTIONS.resumable())
        INTERRUPTIONS.clear()

    def test_f10_still_hard_stops(self):
        driver, ident, _, _ = self._make_driver(background=True, allow_pending=True)
        INTERRUPTIONS.clear()
        with patch.object(live.Window, 'identify', return_value=ident), \
             patch.object(live.win32api, 'GetAsyncKeyState', side_effect=lambda k: 0x8000 if k == 0x79 else 0):
            with self.assertRaisesRegex(RuntimeError, 'F10'):
                driver.check()
        self.assertIsNotNone(INTERRUPTIONS.hard_stop)
        INTERRUPTIONS.clear()

    def test_manual_task_reclaims_foreground_and_covered_target(self):
        driver, ident, _, _ = self._make_driver(allow_pending=True, no_steal_focus=False)
        fg = [999]
        under = [999]
        calls = []

        def set_fg(hwnd):
            calls.append(hwnd)
            fg[0] = hwnd
            under[0] = hwnd

        with patch.object(live.Window, 'identify', return_value=ident), \
             patch.object(live.win32api, 'GetAsyncKeyState', return_value=0), \
             patch.object(live.win32gui, 'GetForegroundWindow', side_effect=lambda: fg[0]), \
             patch.object(live.win32gui, 'SetForegroundWindow', side_effect=set_fg), \
             patch.object(live.win32gui, 'BringWindowToTop', return_value=None), \
             patch.object(live.win32gui, 'ClientToScreen', side_effect=lambda h, pt: pt), \
             patch.object(live.win32gui, 'WindowFromPoint', side_effect=lambda pt: under[0]):
            driver.check()
            self.assertEqual(calls, [20])
            under[0] = 999
            fg[0] = 999
            self.assertEqual(driver._target_screen((100, 100)), (100, 100))
            self.assertEqual(calls, [20, 20])

    def test_no_steal_focus_never_calls_set_foreground_window(self):
        driver, ident, _, _ = self._make_driver(allow_pending=True, no_steal_focus=True)
        with patch.object(live.Window, 'identify', return_value=ident), \
             patch.object(live.win32api, 'GetAsyncKeyState', return_value=0), \
             patch.object(live.win32gui, 'GetForegroundWindow', return_value=999), \
             patch.object(live.win32gui, 'SetForegroundWindow') as set_fg:
            with self.assertRaises(WindowTemporarilyBlocked):
                driver.check()
        set_fg.assert_not_called()

    def test_f10_hard_stops_even_when_unfocused(self):
        driver, ident, _, _ = self._make_driver(allow_pending=True, no_steal_focus=False)
        INTERRUPTIONS.clear()
        with patch.object(live.Window, 'identify', return_value=ident), \
             patch.object(live.win32gui, 'GetForegroundWindow', return_value=999), \
             patch.object(live.win32gui, 'SetForegroundWindow') as set_fg, \
             patch.object(live.win32api, 'GetAsyncKeyState', side_effect=lambda k: 0x8000 if k == 0x79 else 0):
            with self.assertRaisesRegex(RuntimeError, 'F10'):
                driver.check()
        set_fg.assert_not_called()
        self.assertIsNotNone(INTERRUPTIONS.hard_stop)
        INTERRUPTIONS.clear()

    def test_background_manual_override_only_checks_keys_when_game_foreground(self):
        native = SimpleNamespace(is_background=True, is_child_session=False, target=20)
        with patch('win32gui.GetForegroundWindow', return_value=999), \
             patch('win32api.GetAsyncKeyState', return_value=0x8000):
            self.assertFalse(combat._manual_override_active(native))
        with patch('win32gui.GetForegroundWindow', return_value=20), \
             patch('win32api.GetAsyncKeyState', side_effect=lambda k: 0x8000 if k == 87 else 0):
            self.assertTrue(combat._manual_override_active(native))

    def test_hotel_task_passes_non_none_journal_to_run_flow(self):
        source = Path(__file__).resolve().parents[1] / 'src' / 'tasks' / 'CombatTask.py'
        spec = importlib.util.spec_from_file_location('combat_task_journal_under_test', source)
        combat_mod = importlib.util.module_from_spec(spec)

        class _FakeBaseTask:
            def __init__(self):
                self.default_config = {}
                self.config_type = {}
                self.config = {}
                self.executor = SimpleNamespace(exit_after_task=False, interaction=Mock())
                self.exit_after_task = False
                self.log_warning = Mock()
                self.info_set = Mock()

        doubles = {
            'ok': SimpleNamespace(BaseTask=_FakeBaseTask),
            'ok.ui.qt.kit': SimpleNamespace(icon=lambda name: name),
            'ok.task.exceptions': SimpleNamespace(TaskDisabledException=FakeTaskDisabled),
        }
        with patch.dict(sys.modules, doubles):
            spec.loader.exec_module(combat_mod)

        class _FakeHotelTask(combat_mod.CombatTask):
            def run_flow(self, native, lease, journal):
                self.seen_journal = journal
                journal.assert_clear()
                return 'hotel ok'

        task = _FakeHotelTask()
        native = SimpleNamespace(hwnd_window=SimpleNamespace(visible_monitors=[]))
        native.hwnd_window.visible_monitors.append(native)
        task.executor.interaction.foreground_input.return_value = native
        lease = Mock()
        lease.__enter__ = Mock(return_value=lease)
        lease.__exit__ = Mock(return_value=False)
        with patch.object(combat_mod, 'acquire_window_lease', return_value=lease), \
             patch.object(combat_mod.ActionJournal, 'assert_clear') as assert_clear:
            task.run()
        self.assertIsNotNone(task.seen_journal)
        self.assertGreaterEqual(assert_clear.call_count, 2)

    def test_foreground_input_refresh_rebinds_when_selected_is_none(self):
        from src import windows as win_mod
        interaction = object.__new__(win_mod.地产前台键鼠)
        interaction.capture = Mock()
        interaction._new_input = Mock(return_value='native')
        interaction.foreground_input(allow_pending=True, no_steal_focus=True, background=True, refresh=True)
        interaction._new_input.assert_called_once_with(
            live.LiveInput,
            force_refresh=True,
            allow_pending=True,
            no_steal_focus=True,
            background=True,
        )


if __name__ == '__main__':
    unittest.main()
