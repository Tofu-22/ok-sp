import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

try:
    import pywintypes
    import win32api  # noqa: F401
    from src import estate_live
except ImportError as error:
    raise unittest.SkipTest(f'需要 Windows 和 OK 运行库：{error}')


class FocusReclaimTests(unittest.TestCase):
    def setUp(self):
        from src.daily_flow.window_retry import INTERRUPTIONS
        INTERRUPTIONS.clear()
        self.addCleanup(INTERRUPTIONS.clear)

    def _make_stub(self, target=100):
        obj = object.__new__(estate_live.LiveInput)
        obj.target = target
        obj.size = (1920, 1080)
        obj.point = None
        obj._click_tol = 4
        obj.capture = SimpleNamespace(capture_hwnd=target, get_abs_cords=lambda x, y: (x, y))
        obj.hwnd_window = SimpleNamespace(hwnd=target, top_hwnd=target, top_offset_x=0, top_offset_y=0)
        obj._check_binding = MagicMock()
        obj.move = MagicMock()
        return obj

    def test_default_disabled_preserves_upstream_blocked_behavior(self):
        obj = self._make_stub()
        with patch.object(estate_live, '_reclaim_enabled', return_value=False), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', return_value=999), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', return_value=0):
            with self.assertRaisesRegex(RuntimeError, '不在前台'):
                obj.check()

    def test_enabled_reclaims_transient_defocus_without_manual_keys(self):
        obj = self._make_stub()
        state = {'fg': 999}

        def set_fg(hwnd):
            state['fg'] = hwnd

        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', side_effect=lambda: state['fg']), \
                patch.object(estate_live.win32gui, 'BringWindowToTop'), \
                patch.object(estate_live.win32gui, 'SetForegroundWindow', side_effect=set_fg), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', return_value=0):
            obj.check()
        self.assertEqual(state['fg'], 100)

    def test_manual_key_reclaims_or_blocks_when_reclaim_enabled_and_f10_still_stops(self):
        obj = self._make_stub()
        state = {'fg': 999}

        def set_fg(hwnd):
            state['fg'] = hwnd

        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', side_effect=lambda: state['fg']), \
                patch.object(estate_live.win32gui, 'BringWindowToTop'), \
                patch.object(estate_live.win32gui, 'SetForegroundWindow', side_effect=set_fg), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', side_effect=lambda vk: 0x8000 if vk == 18 else 0):
            obj.check()
        self.assertEqual(state['fg'], 100)

        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', return_value=999), \
                patch.object(estate_live.win32gui, 'BringWindowToTop'), \
                patch.object(estate_live.win32gui, 'SetForegroundWindow'), \
                patch.object(estate_live.time, 'sleep'), \
                patch.object(estate_live.time, 'monotonic', side_effect=[0.0, 1.0]), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', side_effect=lambda vk: 0x8000 if vk == 18 else 0):
            with self.assertRaises(estate_live.blocked.__globals__['WindowTemporarilyBlocked']):
                obj.check()

        # F10 must still hard stop even when reclaim is enabled.
        obj._check_binding = estate_live.LiveInput._check_binding.__get__(obj, estate_live.LiveInput)
        obj.check_window = MagicMock()
        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', side_effect=lambda vk: 0x8000 if vk == 0x79 else 0):
            with self.assertRaisesRegex(RuntimeError, '按下 F10'):
                obj.check()

    def test_clickable_waits_for_held_input_and_blocks_on_persistent_drift(self):
        obj = self._make_stub()
        held = {'down': True, 'polls': 0}

        def key_state(vk):
            if vk == 1:
                held['polls'] += 1
                if held['polls'] >= 2:
                    held['down'] = False
                return 0x8000 if held['down'] else 0
            return 0

        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', return_value=100), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', side_effect=key_state), \
                patch.object(estate_live.time, 'sleep'):
            self.assertTrue(obj.clickable())
        self.assertGreaterEqual(held['polls'], 2)

        with patch.object(estate_live, '_reclaim_enabled', return_value=False), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', return_value=100), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', side_effect=lambda vk: 0x8000 if vk == 1 else 0):
            with self.assertRaisesRegex(RuntimeError, '检测到按键或鼠标按下'):
                obj.clickable()

        obj.point = (500, 500)
        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', return_value=100), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', return_value=0), \
                patch.object(estate_live.win32gui, 'ClientToScreen', side_effect=lambda _h, pt: pt), \
                patch.object(estate_live.win32gui, 'GetCursorPos', return_value=(900, 900)), \
                patch.object(estate_live.time, 'sleep'):
            with self.assertRaises(estate_live.blocked.__globals__['WindowTemporarilyBlocked']):
                obj.clickable()
        self.assertEqual(obj.move.call_count, 5)

    def test_settle_cursor_blocks_instead_of_hard_stop_when_reclaim_enabled(self):
        obj = self._make_stub()
        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', return_value=100), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', return_value=0), \
                patch.object(estate_live.win32gui, 'ClientToScreen', side_effect=lambda _h, pt: pt), \
                patch.object(estate_live.win32gui, 'WindowFromPoint', return_value=100), \
                patch.object(estate_live.win32gui, 'GetCursorPos', return_value=(900, 900)), \
                patch.object(estate_live.time, 'sleep'):
            with self.assertRaises(estate_live.blocked.__globals__['WindowTemporarilyBlocked']):
                obj._settle_cursor((100, 100), 0.0, max_attempts=2)
        self.assertGreaterEqual(obj.move.call_count, 2)

    def test_target_screen_reclaims_when_occluded(self):
        obj = self._make_stub()
        state = {'owner': 999}

        def reclaim(force_top=False):
            if force_top:
                state['owner'] = 100
            return True

        obj._reclaim_foreground = MagicMock(side_effect=reclaim)
        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32gui, 'ClientToScreen', side_effect=lambda _h, pt: pt), \
                patch.object(estate_live.win32gui, 'WindowFromPoint', side_effect=lambda _pt: state['owner']):
            self.assertEqual(obj._target_screen((200, 200)), (200, 200))
        obj._reclaim_foreground.assert_called_once_with(force_top=True)

    def test_guarded_activity_keys_waits_for_release_when_reclaim_enabled(self):
        obj = self._make_stub()
        polls = {'n': 0}

        def key_state(vk):
            if vk == 87:
                polls['n'] += 1
                return 0x8000 if polls['n'] < 3 else 0
            return 0

        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', return_value=100), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', side_effect=key_state), \
                patch.object(estate_live.time, 'sleep'), \
                patch('src.daily_flow.key_runtime.hold_keys') as mock_hold:
            obj._guarded_activity_keys(('w',), .06, lambda: None, None)
        self.assertGreaterEqual(polls['n'], 3)
        mock_hold.assert_called_once()

    def test_combat_check_manual_skills_waits_when_reclaim_enabled(self):
        from src.daily_flow.modules import combat
        polls = {'n': 0}

        def key_state(vk):
            if vk in (69, 81):
                polls['n'] += 1
                return 0x8000 if polls['n'] < 3 else 0
            return 0

        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', side_effect=key_state), \
                patch('time.sleep'):
            combat._check_manual_skills(lambda: None)
        self.assertGreaterEqual(polls['n'], 3)

    def test_reclaim_enabled_reads_new_and_legacy_switch_and_defaults_false_without_og(self):
        self.assertFalse(estate_live._reclaim_enabled())
        with patch.dict('sys.modules', {'ok': SimpleNamespace(
            og=SimpleNamespace(global_config=SimpleNamespace(get_config=lambda _k: {
                estate_live.RECLAIM_FOCUS_SWITCH: True,
                estate_live._LEGACY_RECLAIM_SWITCH: False,
            }))
        )}):
            self.assertTrue(estate_live._reclaim_enabled())
        with patch.dict('sys.modules', {'ok': SimpleNamespace(
            og=SimpleNamespace(global_config=SimpleNamespace(get_config=lambda _k: {
                estate_live.RECLAIM_FOCUS_SWITCH: False,
                estate_live._LEGACY_RECLAIM_SWITCH: True,
            }))
        )}):
            self.assertFalse(estate_live._reclaim_enabled())
        with patch.dict('sys.modules', {'ok': SimpleNamespace(
            og=SimpleNamespace(global_config=SimpleNamespace(get_config=lambda _k: {
                estate_live._LEGACY_RECLAIM_SWITCH: True,
            }))
        )}):
            self.assertTrue(estate_live._reclaim_enabled())

    def test_clickable_rehomes_cursor_only_when_reclaim_enabled(self):
        obj = self._make_stub()
        obj.point = (500, 500)
        cursor = {'pos': (520, 520)}

        def move_fn(x, y):
            cursor['pos'] = (x, y)

        obj.move = MagicMock(side_effect=move_fn)
        with patch.object(estate_live, '_reclaim_enabled', return_value=False), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', return_value=100), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', return_value=0), \
                patch.object(estate_live.win32gui, 'ClientToScreen', side_effect=lambda _h, pt: pt), \
                patch.object(estate_live.win32gui, 'GetCursorPos', side_effect=lambda: cursor['pos']):
            with self.assertRaisesRegex(RuntimeError, '光标偏移'):
                obj.clickable()

        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', return_value=100), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', return_value=0), \
                patch.object(estate_live.win32gui, 'ClientToScreen', side_effect=lambda _h, pt: pt), \
                patch.object(estate_live.win32gui, 'GetCursorPos', side_effect=lambda: cursor['pos']), \
                patch.object(estate_live.win32gui, 'WindowFromPoint', return_value=100):
            self.assertTrue(obj.clickable())
        obj.move.assert_called_once_with(500, 500)

    def test_wait_initial_foreground_falls_back_on_pywintypes_error(self):
        obj = self._make_stub()
        state = {'fg': 999, 'calls': 0}

        def set_fg(hwnd):
            state['calls'] += 1
            if state['calls'] == 1:
                raise pywintypes.error(0, 'SetForegroundWindow', 'denied')
            state['fg'] = hwnd

        fake_user32 = SimpleNamespace(AttachThreadInput=lambda *_a: True)
        fake_kernel32 = SimpleNamespace(GetCurrentThreadId=lambda: 1)
        fake_windll = SimpleNamespace(user32=fake_user32, kernel32=fake_kernel32)
        with patch.object(estate_live.win32gui, 'GetForegroundWindow', side_effect=lambda: state['fg']), \
                patch.object(estate_live.win32gui, 'BringWindowToTop'), \
                patch.object(estate_live.win32gui, 'SetForegroundWindow', side_effect=set_fg), \
                patch.object(estate_live.win32process, 'GetWindowThreadProcessId', return_value=(2, 123)), \
                patch('ctypes.windll', fake_windll):
            obj._wait_initial_foreground()
        self.assertEqual(state['fg'], 100)
        self.assertGreaterEqual(state['calls'], 2)

    def test_background_mode_skips_reclaim_even_when_f10_only_enabled(self):
        obj = self._make_stub()
        obj.is_background = True
        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', return_value=999), \
                patch.object(estate_live.win32api, 'GetAsyncKeyState', return_value=0), \
                patch('src.game_start.focus_window') as focus:
            obj.check()
            self.assertTrue(obj.clickable())
        focus.assert_not_called()

    def test_main_defaults_both_fork_switches_on(self):
        import ast
        from pathlib import Path
        tree = ast.parse(Path('main.py').read_text(encoding='utf8'))
        defaults = None
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'ConfigOption':
                for kw in node.keywords:
                    if kw.arg == 'default':
                        defaults = ast.literal_eval(kw.value)
        self.assertIsInstance(defaults, dict)
        self.assertIs(defaults.get('仅 F10 停止（自动抢焦点和鼠标）'), True)
        self.assertIs(defaults.get('F10 快捷开关常驻战斗'), False)
        self.assertIs(defaults.get('游戏关闭后关闭启动器'), False)
        self.assertIs(defaults.get('前台点击使用 PostMessage（实验）'), False)
        self.assertIn('仅 F10 停止（自动抢焦点和鼠标）', Path('src/look/advanced.py').read_text(encoding='utf8'))

    def test_view_turn_preserves_down_and_waits_for_held_input(self):
        obj = self._make_stub()
        obj.size = (1920, 1080)
        obj.capture = SimpleNamespace(get_abs_cords=lambda x, y: (x, y))
        held_calls = {'n': 0}

        def fake_held(_ours=None):
            held_calls['n'] += 1
            return 'Shift' if held_calls['n'] == 1 else ''

        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(obj, 'check'), \
                patch.object(obj, '_any_input_held', side_effect=fake_held), \
                patch.object(estate_live.time, 'sleep'), \
                patch.object(estate_live.win32gui, 'ClientToScreen', side_effect=lambda _h, pt: pt), \
                patch.object(estate_live.win32gui, 'WindowFromPoint', return_value=100), \
                patch.object(estate_live.win32api, 'SetCursorPos') as set_cursor, \
                patch.object(estate_live.win32api, 'mouse_event') as mouse_event:
            obj.view_turn(120, lambda: None, down=-40)
        mouse_event.assert_called_once_with(estate_live.win32con.MOUSEEVENTF_MOVE, 120, -40, 0, 0)
        set_cursor.assert_called_once_with((960, 540))

    def test_check_fallback_attaches_deferred_reclaim_for_window_retry(self):
        from src.daily_flow.window_retry import INTERRUPTIONS, WindowRetry, WindowTemporarilyBlocked
        INTERRUPTIONS.clear()
        obj = self._make_stub()
        events = []
        now = [0.]
        fake_task = SimpleNamespace(
            info_set=lambda k, v: events.append(('info', k)),
            sleep=lambda s: (events.append(('sleep', s)), now.__setitem__(0, now[0] + s)),
        )
        with patch.object(estate_live, '_reclaim_enabled', return_value=True), \
                patch.object(estate_live.win32gui, 'GetForegroundWindow', return_value=999), \
                patch.object(obj, '_reclaim_foreground', side_effect=lambda: events.append(('reclaim', True)) or False), \
                patch.object(obj, '_resume_probe', side_effect=lambda: None if ('reclaim', True) in events else '等待前台'):
            with self.assertRaises(WindowTemporarilyBlocked) as ctx:
                obj.check()
            self.assertEqual(events, [('reclaim', True)])
            events.clear()
            WindowRetry(fake_task, clock=lambda: now[0]).pause(ctx.exception)
        self.assertEqual(events[0], ('info', '窗口遮挡复核'))
        self.assertIn(('reclaim', True), events)
        self.assertTrue(any(e[0] == 'sleep' for e in events))
        self.assertIsNone(INTERRUPTIONS.reclaim)
        INTERRUPTIONS.clear()
