import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.daily_flow import journal


class AutoClearPendingTests(unittest.TestCase):
    def test_clear_stale_pending_removes_locks_and_preserves_other_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            locks = (
                'daily-pending.json',
                'daily-pending-vine-shop.json',
                'daily-pending-coffee.json',
                'daily-pending-blocked-123.json',
                'daily-pending-archiving-456.json',
                'estate-pending.txt',
            )
            for name in locks:
                (root / name).write_text('{}', encoding='utf8')
            (root / 'HotelTask.json').write_text('{}', encoding='utf8')
            archive = root / 'pending-archive'
            archive.mkdir()
            kept = archive / 'daily-pending-old.json'
            kept.write_text('{}', encoding='utf8')

            removed = journal.clear_stale_pending(root)
            self.assertEqual(removed, len(locks))
            for name in locks:
                self.assertFalse((root / name).exists())
            self.assertTrue((root / 'HotelTask.json').exists())
            self.assertTrue(kept.exists())

    def test_auto_clear_switch_reads_global_config_and_defaults_false_without_og(self):
        self.assertFalse(journal.auto_clear_pending_enabled())
        fake_og = SimpleNamespace(
            global_config=SimpleNamespace(get_config=lambda _k: {journal.AUTO_CLEAR_SWITCH: True})
        )
        with patch.dict('sys.modules', {'ok': SimpleNamespace(og=fake_og)}):
            self.assertTrue(journal.auto_clear_pending_enabled())
        fake_off = SimpleNamespace(
            global_config=SimpleNamespace(get_config=lambda _k: {journal.AUTO_CLEAR_SWITCH: False})
        )
        with patch.dict('sys.modules', {'ok': SimpleNamespace(og=fake_off)}):
            self.assertFalse(journal.auto_clear_pending_enabled())

    def test_pending_watch_skips_popup_when_auto_clear_enabled(self):
        try:
            from src import overview
        except ImportError as error:
            self.skipTest(f'需要 PySide6 运行环境：{error}')
        watch = SimpleNamespace(
            close_notice=MagicMock(),
            lease_busy=MagicMock(side_effect=AssertionError('should not poll when auto-clear enabled')),
        )
        with patch.object(journal, 'auto_clear_pending_enabled', return_value=True):
            self.assertIsNone(overview.PendingWatch.check(watch))
        watch.close_notice.assert_called_once()

    def test_journal_bypasses_disk_locks_in_auto_clear_mode(self):
        from src.daily_flow.contracts import ActionPlan

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            aj = journal.ActionJournal(root / 'daily-pending.json', root / 'estate-pending.txt')
            # Pre-existing lock file should also be ignored by queries in auto-clear mode.
            aj.path.write_text('{"module_id":"vine"}', encoding='utf8')
            plan = ActionPlan('signin', 'signin-1', 'signin', 'signin_claim', '签到领取', mutating=True)
            with patch.object(journal, 'auto_clear_pending_enabled', return_value=True):
                self.assertFalse(aj.has_pending())
                self.assertEqual(aj.pending_message(), '')
                self.assertEqual(aj.blocker_paths(), [])
                self.assertEqual(aj.scoped_records(), {})
                self.assertIsNone(aj.assert_clear())
                self.assertEqual(journal.list_pending_records(aj), [])
                self.assertIsNone(aj.vine_shop().vine_shop_record_id())
                self.assertFalse(aj.vine_shop().archive_vine_shop_after_new_game('0' * 64))

                # begin -> overlay_close one-shot enforcement -> confirm
                token = aj.begin(plan)
                self.assertTrue(token)
                aj.check_overlay_close(token, 'signin')
                aj.reserve_overlay_close(token, 'signin')
                with self.assertRaises(journal.PendingOperationError):
                    aj.check_overlay_close(token, 'signin')
                aj.confirm(token, 'verified')

                # mark_uncertain leaves no file and keeps journal clear
                aj.path.unlink()
                token2 = aj.begin(plan)
                self.assertFalse(aj.path.exists())
                aj.mark_uncertain(token2, 'test uncertain')
                self.assertFalse(aj.path.exists())
                self.assertFalse(aj.has_pending())
                self.assertEqual(journal.list_pending_records(aj), [])

                # withdraw_unsent returns True for non-empty token
                token3 = aj.begin(plan)
                self.assertTrue(aj.withdraw_unsent(token3))
                self.assertFalse(aj.withdraw_unsent(''))
                self.assertFalse(aj.path.exists())

    def test_vine_shop_4k_thresholds(self):
        from unittest.mock import Mock
        from src.daily_flow.modules import vine_shop

        calls = []

        def fake_hit(name, x, y, r, b, threshold=.90):
            calls.append((name, threshold))
            if name in ('vine_shop', 'vine_refresh', 'vine_next', 'vine_shop_ledger'):
                return (1, 1)
            if name == 'vine_shop_empty':
                return (700, 400)
            return None

        frame = SimpleNamespace(shape=(1080, 1920, 3))
        self.assertTrue(vine_shop._shop(frame, fake_hit))
        self.assertIn(('vine_shop', .90), calls)

        calls.clear()
        offer = vine_shop.Offer('同族', (15, 3), 10, (0, 0), (894, 475), name='同心拉格')
        task = SimpleNamespace(config={vine_shop.OPTION: True}, sleep=Mock(), ocr=Mock(return_value=[]))
        native = Mock()
        lease = SimpleNamespace(assert_valid=Mock())
        aj = MagicMock()
        aj.begin.return_value = 'tok'
        with patch.object(vine_shop, '_read', return_value=('7',)):
            bought, _ = vine_shop._buy_one(task, native, lease, aj, lambda: (frame, fake_hit), lambda: None, offer, set())
        self.assertTrue(bought)
        self.assertIn(('vine_shop_empty', .78), calls)

    def test_stop_reports_silence_pending_warnings_in_auto_clear_mode(self):
        from src.daily_flow import failure, stop_outcome
        from src.daily_flow.modules import vine_shop

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            aj = journal.ActionJournal(root / 'daily-pending.json', root / 'estate-pending.txt')
            run = stop_outcome.Run(aj, (), True, frozenset())
            try:
                raise vine_shop.VineShopUncertain('红藤升级结果不明，已停止并保留记录，不重试') from RuntimeError(
                    '窗口失焦时检测到手动按键或鼠标，停止输入'
                )
            except vine_shop.VineShopUncertain as err:
                vine_err = err
            try:
                raise RuntimeError(failure.COFFEE_KEPT) from RuntimeError('窗口失焦时检测到手动按键或鼠标，停止输入')
            except RuntimeError as err:
                coffee_err = err

            with patch.object(journal, 'auto_clear_pending_enabled', return_value=True):
                v_out = stop_outcome.vine_result('红藤秘弈', vine_err, {'当前操作': '弃牌'}, run)
                c_out = failure.coffee_result(coffee_err, {'当前操作': '领取奖励'}, kept=True)
                for res in (v_out, c_out):
                    text = res.headline() + '\n' + res.report()
                    self.assertIn('窗口失焦时检测到手动按键或鼠标', text)
                    for banned in ('待核验记录', '另需先核对', '重复领取不受保护', '归档'):
                        self.assertNotIn(banned, text)

    def test_activities_catches_vine_shop_uncertain_in_auto_clear_mode(self):
        import numpy as np
        from src.daily_flow import activities
        from src.daily_flow.modules import vine_shop

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            aj = journal.ActionJournal(root / 'daily-pending.json', root / 'estate-pending.txt')
            frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
            shop_state = {'page': 'shop', 'click': (1195, 965), 'label': '下一回合'}
            steps = iter([shop_state, shop_state, shop_state])

            class FakePlayer:
                strategy = SimpleNamespace(levels={})
                levels = {}
                receipts = 0

                def step(self, _frame, _task, _hit):
                    return next(steps, shop_state)

            task = SimpleNamespace(
                config={
                    '总超时（秒）': 60,
                    '末关额外次数': 0,
                    '当前关为末关': False,
                    '通关后进入下一关': False,
                    '领取次数': 0,
                    vine_shop.OPTION: True,
                },
                config_type={'总超时（秒）': {'max': 7200}},
                vine_retry={},
                next_frame=lambda: frame,
                sleep=lambda _s: None,
                ocr=lambda **_kw: [],
                info_set=MagicMock(),
                executor=SimpleNamespace(
                    feature_set=SimpleNamespace(check_size=lambda _f: True, feature_exists=lambda _k: True),
                    method=SimpleNamespace(hwnd_window=SimpleNamespace(hwnd=1)),
                    exit_event=None,
                    check_enabled=lambda: None,
                ),
            )
            native = SimpleNamespace(
                size=(1920, 1080),
                hwnd_window=task.executor.method.hwnd_window,
                target=1,
                point=None,
                check=lambda: None,
                click_client=MagicMock(side_effect=RuntimeError('stop_after_shop')),
            )
            lease = SimpleNamespace(assert_valid=lambda: None)

            with patch.object(journal, 'auto_clear_pending_enabled', return_value=True), \
                    patch.object(activities.FrameGate, 'accept', lambda _self, raw, *_a, **_kw: raw), \
                    patch.object(activities, 'supported_size', return_value=True), \
                    patch.object(activities, 'unique_hit', return_value=None), \
                    patch.object(vine_shop, 'handle_shop',
                                 side_effect=vine_shop.VineShopUncertain('uncertain')) as mock_shop:
                with self.assertRaisesRegex(RuntimeError, 'stop_after_shop'):
                    activities._play(task, native, lease, aj, 'vine', FakePlayer, [], MagicMock())
            mock_shop.assert_called_once()
            task.info_set.assert_any_call('红藤商店', '本笔购买结果未确认，跳过本轮购物，继续牌局')
