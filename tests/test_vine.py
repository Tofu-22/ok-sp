import unittest
from unittest.mock import patch
from src.daily_flow.modules import vine
from tests.test_vine_recog import _frame, _hit


class VineTests(unittest.TestCase):
    def test_gray_card_keeps_its_slot_but_ordinary_unreadable_card_blocks_play(self):
        import numpy as np
        cards = ('aB','tB','9Y','8B','6B',vine.MASKED,'4R','4G')
        frame = _frame(cards)
        slot = frame[814:968,1086:1169]
        y,x = np.indices(slot.shape[:2])
        pattern = (102 + 40*np.sin(x*.35 + 1.5*np.sin(y*.14)))[:, :, None]
        def read():
            return vine.read_hand(frame, _hit(cards))
        slot[:] = pattern
        self.assertEqual(read(), (('aB','tB','9Y','8B','6B',vine.MASKED,'4R','4G'), ()))
        for fill in (0, 105, 235, (150,95,45)):
            slot[:] = fill
            self.assertIsNone(read())
        slot[:] = pattern
        slot[:60] = 255
        self.assertIsNone(read())

    def test_tutorial_ignores_illustration_but_requires_frame_title_and_confirm(self):
        import numpy as np
        frame = np.zeros((1080, 1920, 3), np.uint8)
        gold = (105, 192, 226)
        frame[202:207, 522:1401] = frame[702:707, 522:1401] = gold
        frame[206:705, 520:525] = frame[206:705, 1395:1400] = gold
        frame[985:1035, 810:1110] = gold
        task = type('Task', (), {'ocr': None})()
        def read(title='红藤秘弈-内幕交换', button='确定', notice=False):
            def text(frame, task, box):
                return {537:title, 896:button}.get(box[0], '')
            with patch.object(vine, '_text', side_effect=text):
                return vine.Player().step(frame, task, lambda key,*a,**kw: notice and key == 'vine_notice')
        for color in (0, 255):
            frame[214:696, 534:1388] = color
            self.assertEqual(read()['click'], (960,1010))
        for state in (read('其他活动'), read(button='购买'), read(notice=True)):
            self.assertNotIn('click', state)
        frame[202:207] = 0
        with patch.object(vine, '_text', return_value=''):
            self.assertFalse(vine.tutorial_title(frame, task))

    def test_final_choice_requires_victory_and_both_recorded_buttons(self):
        frame = type('Frame', (), {'shape': (1080,1920,3)})()
        seen = {'vine_win_banner', 'vine_win_clue'}
        def read(left, right):
            with patch.object(vine, '_text', side_effect=[left, right]):
                return vine.Player().step(frame, None, lambda key,*a,**kw: key in seen)
        self.assertEqual(read('结算', '红藤尽头')['click'], (700,970))
        self.assertNotIn('click', read('结算', '继续游戏'))
        self.assertNotIn('click', read('退出', '红藤尽头'))
        seen.remove('vine_win_clue')
        self.assertNotIn('click', read('结算', '红藤尽头'))

    def test_success_with_multiple_rewards_never_uses_default_quantity(self):
        with patch.object(vine, '_text', side_effect=['竞秘成功','15/15','领取奖励']):
            state = vine._result(None, None, lambda *a,**kw: None)
        self.assertEqual(state['page'], 'stuck')
        self.assertIn('15 份', state['label'])
        self.assertNotIn('click', state)

    def test_ninth_card_can_complete_best_hand_without_selecting_more_than_five(self):
        cards = 'aR kR qR jR tG 8B 6Y 4B tR'.split()
        action, chosen, kind, points = vine.choose(cards, 0, 1)
        self.assertEqual((action, chosen, kind), ('play', (0,1,2,3,8), '族中秘闻'))
        self.assertEqual(points, 1510)
        for size in (7, 10):
            with self.assertRaises(ValueError):
                vine.choose((cards+['2B'])[:size], 1, 1)
        action, chosen, _, _ = vine.choose(cards, 3, 4, 5000)
        self.assertLessEqual(len(chosen), 5)
        self.assertTrue(all(0 <= i < 9 for i in chosen))

    def test_nine_hand_layout_uses_recorded_spacing_and_requires_complete_hand(self):
        expected = tuple(n+'G' for n in 'akqjt9876')
        frame = _frame(expected)
        regions = []
        def hit(name, *region, threshold):
            point = _hit(expected)(name, *region, threshold)
            if point:
                regions.append(region)
            return point
        cards, raised = vine.read_hand(frame, hit, 9)
        self.assertEqual(cards, tuple(n+'G' for n in 'akqjt9876'))
        self.assertEqual(raised, ())
        self.assertEqual([box[0]+33 for box in regions], [534+98*i for i in range(9)])
        self.assertIsNone(vine.read_hand(frame, hit, 10))
        self.assertIsNone(vine.read_hand(frame, _hit(expected[:-1]+('??',)), 9))

    def test_nine_card_player_requires_visible_count_and_maps_selection(self):
        import numpy as np
        frame = np.zeros((1080,1920,3), np.uint8)
        cards = tuple('aR kR qR jR tG 8B 6Y 4B tR'.split())
        visible = {'order','discard','play_off','p4','d3'}
        def hit(name, *args, **kwargs):
            return (1,1) if name.removeprefix('vine_') in visible else None
        with patch.object(vine, '_text', return_value='9/9'), \
             patch.object(vine, 'read_hand', return_value=(cards, ())) as read:
            view = vine.Player().step(frame, None, hit)
            self.assertEqual(view['click'], (569,965))
            self.assertEqual(view['hand_size'], 9)
            self.assertEqual(read.call_args.args[2], 9)
        with patch.object(vine, '_text', return_value='10/10'), patch.object(vine, 'read_hand') as read:
            self.assertNotIn('click', vine.Player().step(frame,None,hit))
            read.assert_not_called()

    def test_failed_summary_requires_both_stat_labels_and_blank_prompt(self):
        player = vine.Player()
        frame = type('F', (), {'shape': (1080,1920,3)})()
        seen = {'vine_failed','vine_summary_score','vine_summary_type','vine_summary_blank'}
        def step():
            return player.step(frame,None,lambda key,*a,**k: (960,1000) if key in seen else None)
        self.assertEqual(step()['click'], (960,1000))
        for key in tuple(seen):
            seen.remove(key)
            self.assertNotIn('click', step())
            seen.add(key)
        seen.add('vine_cost')
        self.assertNotIn('click',step())

    def test_last_play_clear_one_never_overrides_other_counts(self):
        markers = {'size', 'order', 'discard', 'play_off', 'd0', 'p1_clear'}
        cards = tuple('aB qR qB 8Y 8B 6Y 5Y 2Y'.split())
        frame = type('Frame', (), {'shape': (1080, 1920, 3)})()

        def hit(name, *region, **kw):
            if name == 'vine_p1_clear':
                self.assertEqual(region, (1235, 673, 1265, 710))
                self.assertGreaterEqual(kw['threshold'], .94)
            return (1, 1) if name.removeprefix('vine_') in markers else None

        def read(raised=()):
            with patch.object(vine, 'read_hand', return_value=(cards, raised)):
                return vine.Player().step(frame, None, hit)

        state = read()
        self.assertEqual((state['page'],state['discards'],state['plays'],state['action']),
                         ('hand',0,1,'play'))
        markers.add('p1')
        self.assertEqual(read()['plays'], 1)
        markers.remove('p1')
        markers.add('p2')
        self.assertEqual(read(), {'page': 'unknown', 'reason': '出牌或弃牌剩余次数未读全'})
        markers.remove('p2')
        markers.remove('d0')
        self.assertNotIn('click', read())
        markers.update(('d0','play'))
        self.assertNotIn('click', read((1,)))
        markers.remove('p1_clear')
        self.assertNotIn('click', read())

    def test_last_play_clear_one_relaxes_on_reread_pass_only(self):
        markers = {'size', 'order', 'discard', 'play_off', 'd0'}
        cards = tuple('aB qR qB 8Y 8B 6Y 5Y 2Y'.split())
        frame = type('Frame', (), {'shape': (1080, 1920, 3)})()

        def hit(name, *region, **kw):
            key = name.removeprefix('vine_')
            if key == 'p1_clear':
                return (1, 1) if kw['threshold'] <= .83 else None
            return (1, 1) if key in markers else None

        def read(read_pass):
            player = vine.Player()
            player.read_pass = read_pass
            with patch.object(vine, 'read_hand', return_value=(cards, ())):
                return player.step(frame, None, hit)

        self.assertEqual(read(0), {'page': 'unknown', 'reason': '出牌或弃牌剩余次数未读全'})
        state = read(1)
        self.assertEqual((state['page'], state['discards'], state['plays'], state['action']),
                         ('hand', 0, 1, 'play'))
        markers.add('p2')
        self.assertEqual(read(1), {'page': 'unknown', 'reason': '出牌或弃牌剩余次数未读全'})

    def test_challenge_rejects_moving_and_pressed_states(self):
        import numpy as np
        frame = np.zeros((1080,1920,3), np.uint8)
        markers = {'vine_title':(158,65), 'vine_rose':(375,391), 'vine_challenge':(1681,940)}
        def read():
            return vine.Player().step(frame,None,lambda key,*a,**kw:markers.get(key))
        self.assertNotIn('click',read())
        frame[916:965,1521:1828] = 210
        self.assertEqual(read()['click'],(1681,940))
        markers['vine_challenge']=(1681,942)
        self.assertNotIn('click',read())

    def test_stage_actions_require_distinct_layouts(self):
        class Frame:
            shape = (1080, 1920, 3)
            light = 230
            def __getitem__(self, region):
                return self
            def mean(self):
                return self.light
        frame = Frame()
        player = vine.Player()
        markers = {'vine_stage_title': (160, 69), 'vine_stage_rose': (585, 870),
                   'vine_stage_rules': (1512, 194)}
        def read():
            return player.step(frame, None, lambda name,*a,**kw: markers.get(name))
        markers['vine_stage_begin'] = (1668, 988)
        self.assertEqual(read(), {'page': 'stage', 'click': (1668, 988), 'label': '开始竞秘'})
        markers.update(vine_stage_progress=(1645,920), vine_stage_finish=(1557,988),
                       vine_stage_resume=(1777,988))
        self.assertNotIn('click', read())
        del markers['vine_stage_begin']
        self.assertEqual(read(), {'page': 'stage', 'click': (1777, 988), 'label': '继续游戏'})
        for name in tuple(markers):
            value = markers.pop(name)
            self.assertNotIn('click', read())
            markers[name] = value
        markers['vine_notice'] = (960, 411)
        self.assertEqual(read()['page'], 'stuck')
        self.assertNotIn('click', read())
        del markers['vine_notice']
        frame.light = 76
        self.assertNotIn('click', read())
        frame.light = 230
        markers['vine_stage_resume'] = (1557, 988)
        self.assertNotIn('click', read())

    def test_round_success_is_not_final_settlement_or_round_start(self):
        frame = type('Frame', (), {'shape': (1080, 1920, 3)})()
        markers = {key: (1,1) for key in ('win_banner','win_clue')}
        markers['blank'] = (962, 972)
        def read():
            def hit(name, *a, **kw):
                self.assertNotIn(name, ('vine_win_round', 'vine_win_ten'))
                return markers.get(name[5:])
            return vine.Player().step(frame, None, hit)
        self.assertEqual(read(), {'page': 'round_win', 'click': (962, 972), 'label': '回合胜利继续'})
        for name in tuple(markers):
            value = markers.pop(name)
            self.assertNotIn('click',read())
            markers[name] = value
        markers['items'] = (960,401)
        self.assertNotIn('click',read())
        markers.clear()
        markers.update(start=(419,520), goal=(1266,544), blank=(962,972))
        self.assertEqual(read()['page'], 'round')

    def test_round_success_requires_visible_bottom_continue_prompt(self):
        frame = type('Frame', (), {'shape': (1080,1920,3)})()
        for point in (None, (960, 500), (950, 940), (990, 972)):
            markers = {'win_banner': (450, 500), 'win_clue': (1378, 460), 'blank': point}
            state = vine.Player().step(frame, None, lambda key,*a,**kw: markers.get(key[5:]))
            self.assertNotIn('click', state)
        self.assertNotIn('vine_win_ten', vine.NEEDS)
        self.assertNotIn('vine_win_round', vine.NEEDS)

    def test_continue_prompt_ocr_fallback_for_round_win_and_start(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from src.daily_flow.activities import point_allowed
        frame = type('Frame', (), {'shape': (1080, 1920, 3)})()
        fake_task = SimpleNamespace(ocr=lambda **kw: ())
        win_markers = {'win_banner': (448, 521), 'win_clue': (1378, 459)}
        hit_win = lambda key, *a, **kw: win_markers.get(key[5:])
        with patch.object(vine, '_text', side_effect=lambda _f, _t, box: '点击空白处继续' if box == vine.WIN_PROMPT[1] else ''):
            state = vine.Player().step(frame, fake_task, hit_win)
        self.assertEqual(state, {'page': 'round_win', 'click': (960, 970), 'label': '回合胜利继续'})
        self.assertTrue(point_allowed('vine', 'round_win', (960, 970)))

        for bad in ('', '其他文字'):
            with patch.object(vine, '_text', return_value=bad):
                self.assertNotIn('click', vine.Player().step(frame, fake_task, hit_win))

        def final_text(_f, _t, box):
            if box == (602, 930, 804, 1005):
                return '结算'
            if box == (1100, 935, 1340, 1007):
                return '红藤尽头'
            return ''
        with patch.object(vine, '_text', side_effect=final_text):
            self.assertEqual(vine.Player().step(frame, fake_task, hit_win)['page'], 'win_settle')

        start_markers = {'start': (419, 520), 'goal': (1266, 544)}
        hit_start = lambda key, *a, **kw: start_markers.get(key[5:])
        with patch.object(vine, '_text', side_effect=lambda _f, _t, box: '点击空白处继续' if box == vine.WIN_PROMPT[1] else ''):
            state = vine.Player().step(frame, fake_task, hit_start)
        self.assertEqual(state, {'page': 'round', 'click': (960, 970), 'label': '回合开始'})
        self.assertTrue(point_allowed('vine', 'round', (960, 970)))
        with patch.object(vine, '_text', return_value=''):
            self.assertNotIn('click', vine.Player().step(frame, fake_task, hit_start))

    def test_discard_and_play_button_ocr_fallback_under_moving_dealer(self):
        import numpy as np
        from types import SimpleNamespace
        from unittest.mock import patch
        cards = tuple('aB qR qB 8Y 8B 6Y 5Y 2Y'.split())
        fake_task = SimpleNamespace(ocr=lambda **kw: ())

        def make_frame(play_mean=40):
            f = np.full((1080, 1920, 3), 40, dtype=np.uint8)
            f[675:705, 1101:1141] = play_mean
            return f

        def make_hit(markers):
            return lambda name, *a, **kw: (1, 1) if name.removeprefix('vine_') in markers else None

        # 1. discard 与 d1 模板均未命中，OCR '弃牌(1)' 正常进入 hand 且 discards=1
        markers = {'size', 'order', 'play_off', 'p3'}
        ocr_map = {(570, 653, 760, 725): '弃牌(1)', (1496, 137, 1896, 181): '我方：0对方：2200'}
        with patch.object(vine, 'read_hand', return_value=(cards, ())), \
             patch.object(vine, '_text', side_effect=lambda _f, _t, box: ocr_map.get(box, '')):
            state = vine.Player().step(make_frame(40), fake_task, make_hit(markers))
        self.assertEqual((state['page'], state['discards'], state['plays']), ('hand', 1, 3))

        # 2. discard 命中但 d2 未命中，OCR '弃牌(2)' 读出 discards=2
        markers = {'size', 'order', 'discard', 'play_off', 'p3'}
        ocr_map = {(570, 653, 760, 725): '弃牌(2)', (1496, 137, 1896, 181): '我方：0对方：2200'}
        with patch.object(vine, 'read_hand', return_value=(cards, ())), \
             patch.object(vine, '_text', side_effect=lambda _f, _t, box: ocr_map.get(box, '')):
            state = vine.Player().step(make_frame(40), fake_task, make_hit(markers))
        self.assertEqual((state['page'], state['discards'], state['plays']), ('hand', 2, 3))

        # 3. play_off / p3 未命中且按钮暗态时，OCR '出牌(3)' 读出 plays=3；明暗矛盾则拒绝
        markers = {'size', 'order', 'discard', 'd2'}
        ocr_map = {(1120, 653, 1310, 725): '出牌(3)', (1496, 137, 1896, 181): '我方：0对方：2200'}
        with patch.object(vine, 'read_hand', return_value=(cards, ())), \
             patch.object(vine, '_text', side_effect=lambda _f, _t, box: ocr_map.get(box, '')):
            state = vine.Player().step(make_frame(40), fake_task, make_hit(markers))
            self.assertEqual((state['page'], state['discards'], state['plays']), ('hand', 2, 3))
            bad = vine.Player().step(make_frame(200), fake_task, make_hit(markers))
            self.assertEqual(bad, {'page': 'unknown', 'reason': '出牌按钮未确认'})
        with patch.object(vine, 'read_hand', return_value=(cards, (0,))), \
             patch.object(vine, '_text', side_effect=lambda _f, _t, box: ocr_map.get(box, '')):
            bad = vine.Player().step(make_frame(40), fake_task, make_hit(markers))
            self.assertEqual(bad, {'page': 'unknown', 'reason': '出牌按钮未确认'})

        # 4. 2x OCR 漏掉右括号时，3x OCR 完整匹配 '弃牌(2)' 仍可恢复
        from types import SimpleNamespace as _NS
        task_3x = _NS(ocr=lambda frame=None, **kw: [_NS(name='弃牌(2)')])
        markers = {'size', 'order', 'play_off', 'p2'}
        with patch.object(vine, 'read_hand', return_value=(cards, ())), \
             patch.object(vine, '_text', side_effect=lambda _f, _t, box: '弃牌(2' if box == (570, 653, 760, 725) else ('我方：0对方：2200' if box == (1496, 137, 1896, 181) else '')):
            state = vine.Player().step(make_frame(40), task_3x, make_hit(markers))
        self.assertEqual((state['page'], state['discards'], state['plays']), ('hand', 2, 2))

        # 5. OCR 越界或无效文本仍拒绝
        for bad_text in ('弃牌(9)', '弃牌', ''):
            markers = {'size', 'order', 'play_off', 'p3'}
            with patch.object(vine, 'read_hand', return_value=(cards, ())), \
                 patch.object(vine, '_text', side_effect=lambda _f, _t, box, bt=bad_text: bt if box == (570, 653, 760, 725) else ''):
                state = vine.Player().step(make_frame(40), fake_task, make_hit(markers))
                self.assertEqual(state['page'], 'unknown')

    def test_edge_size_with_ocr_8_keeps_incomplete_hand_reason_for_hover_retry(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        frame = type('Frame', (), {'shape': (1080, 1920, 3)})()
        fake_task = SimpleNamespace(ocr=lambda **kw: ())
        markers = {'order', 'discard', 'play_off', 'd2', 'p3'}

        def hit(name, *a, **kw):
            key = name.removeprefix('vine_')
            if key == 'size':
                return (960, 1005) if kw.get('threshold', .90) <= .823 else None
            return (1, 1) if key in markers else None

        player = vine.Player()
        with patch.object(vine, 'read_hand', return_value=None), \
             patch.object(vine, '_text', side_effect=lambda _f, _t, box: '8/8' if box == (897, 979, 1031, 1048) else ''):
            state = player.step(frame, fake_task, hit)
        self.assertEqual(state, {'page': 'unknown', 'reason': '手牌未读全'})
        self.assertTrue(player.incomplete_hand(state))

        with patch.object(vine, 'read_hand', return_value=None), \
             patch.object(vine, '_text', return_value=''):
            state = player.step(frame, fake_task, hit)
        self.assertEqual(state, {'page': 'unknown'})

        player._submitted = {'page': 'hand'}
        with patch.object(vine, 'read_hand', return_value=None), \
             patch.object(vine, '_text', side_effect=lambda _f, _t, box: '8/8' if box == (897, 979, 1031, 1048) else ''):
            state = player.step(frame, fake_task, hit)
        self.assertEqual(state, {'page': 'unknown'})
        self.assertEqual(player.wait_phase, 'count')

    def test_partial_hand_only_accepted_when_deck_is_empty(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        cards = tuple('tG 9B 9G 5B 4G 2R'.split())
        frame = type('Frame', (), {'shape': (1080, 1920, 3)})()
        fake_task = SimpleNamespace(ocr=lambda **kw: ())
        markers = {'order', 'discard', 'play_off', 'd0', 'p1'}
        hit = lambda name, *a, **kw: (1, 1) if name.removeprefix('vine_') in markers else None

        def run(deck_text):
            ocr_map = {
                (897, 979, 1031, 1048): '6/8',
                (1530, 995, 1670, 1048): deck_text,
                (1496, 137, 1896, 181): '我方：2324对方：3500',
            }
            with patch.object(vine, 'read_hand', return_value=(cards, ())), \
                 patch.object(vine, '_text', side_effect=lambda _f, _t, box: ocr_map.get(box, '')):
                return vine.Player().step(frame, fake_task, hit)

        state = run('0/40')
        self.assertEqual((state['page'], state['hand_size'], state['discards'], state['plays']), ('hand', 6, 0, 1))
        for deck in ('14/40', '1/40', ''):
            self.assertEqual(run(deck)['page'], 'unknown')

    def test_4k_loss_summary_and_result_thresholds(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        frame = type('Frame', (), {'shape': (1080, 1920, 3)})()
        fake_task = SimpleNamespace(ocr=lambda **kw: (), config={})
        scores = {
            'failed': (0.8799, (957, 203)),
            'summary_score': (0.7941, (732, 525)),
            'summary_type': (0.7926, (1192, 525)),
        }
        def hit(name, x, y, r, b, threshold=.90):
            item = scores.get(name.removeprefix('vine_'))
            return item[1] if item and item[0] >= threshold else None
        with patch.object(vine, '_text', side_effect=lambda _f, _t, box: '点击空白处继续' if box == (779, 975, 1139, 1045) else ''):
            state = vine.Player().step(frame, fake_task, hit)
        self.assertEqual((state['page'], state['click']), ('loss_summary', (960, 1004)))
        scores['summary_score'] = (0.70, (732, 525))
        with patch.object(vine, '_text', return_value='点击空白处继续'):
            self.assertEqual(vine.Player().step(frame, fake_task, hit)['page'], 'unknown')

        scores = {
            'items': (0.8177, (960, 406)),
            'failed': (0.8799, (957, 203)),
            'cost': (0.8431, (1302, 936)),
            'exit': (0.9110, (628, 989)),
            'again': (0.8249, (974, 988)),
        }
        state = vine.Player().step(frame, fake_task, hit)
        self.assertEqual((state['page'], state['won'], state['again']), ('result', False, (974, 988)))
        self.assertEqual(vine.free_retry(state, 0, 3), ('重新挑战', (974, 988)))

    def test_level_one_table_and_counted_cards(self):
        hands = [
            ('族中秘闻', 'aR kR qR jR tR', (100, 10), 1510, 5),
            ('四家族', 'aR aY aB aG kR', (80, 8), 992, 4),
            ('三二互证', 'aR aY aB kG kR', (60, 6), 678, 5),
            ('同族', 'kB 7B 6B 5B 2B', (50, 6), 480, 5),
            ('连环', 'kR qR jG tB 9Y', (40, 4), 356, 5),
            ('三方', 'aR kR kY kG qY', (40, 3), 210, 3),
            ('双发', '8R 8G qY qB 7G', (40, 2), 152, 4),
            ('成对', '8R 8G kY qB 7G', (30, 2), 92, 2),
            ('散证', 'aG 7B 6B 5B 2B', (10, 1), 21, 1),
        ]
        self.assertEqual(len(vine.VALUES), len(hands))
        for expected, cards, base, total, size in hands:
            with self.subTest(expected):
                self.assertEqual(vine.VALUES[expected], base)
                name, points, ids = vine.score(cards.split())
                self.assertEqual((name, points, len(ids)), (expected, total, size))
        self.assertEqual(vine.score('6B 5R 4B 3Y 2Y'.split())[1], 240)

    def test_eight_cards_no_duplicate_submission_or_discard_overdraft(self):
        cards = 'aG kB tG 9G 7B 6B 5B 2B'.split()
        self.assertEqual(vine.choose(cards, 0, 1), ('play', (1, 4, 5, 6, 7), '同族', 480))
        cards = 'aR kY qY jY 8Y 8G 7R 2G'.split()
        self.assertEqual(vine.choose(cards, 4, 4)[:2], ('discard', (0, 5, 6, 7)))
        self.assertEqual(vine.choose(cards, 4, 4, 20)[:2], ('play', (4, 5)))
        self.assertEqual(vine.choose(cards, 0, 4)[0], 'play')
        for invalid in (cards[:-1], cards[:-1]+cards[:1]):
            with self.assertRaises(ValueError):
                vine.choose(invalid, 1, 1)

    def test_shop_and_results_never_claim_or_refresh(self):
        frame = type('Frame', (), {'shape': (1080, 1920, 3)})()
        player = vine.Player()
        buttons = {'vine_shop': (512, 248), 'vine_refresh': (748, 967)}
        def hit(name, *region, **kw):
            return buttons.get(name)
        self.assertEqual(player.step(frame, None, hit), {'page': 'unknown'})
        buttons['vine_next'] = (1209, 968)
        self.assertEqual(player.step(frame, None, hit)['click'], (1209, 968))
        buttons.clear()
        buttons.update(vine_items=(960, 408), vine_failed=(961, 201), vine_exit=(617, 986),
                       vine_again=(974, 988), vine_cost=(1301, 930))
        result = player.step(frame, None, hit)
        self.assertFalse(result['won'])
        self.assertEqual(result['again'], (974, 988))
        self.assertNotIn('click', result)
        del buttons['vine_cost']
        self.assertIsNone(player.step(frame, None, hit)['again'])
        del buttons['vine_failed']
        self.assertEqual(player.step(frame, None, hit), {'page': 'unknown'})
        with patch.object(vine, '_text', return_value='竞秘成功'):
            success = player.step(frame, None, hit)
            self.assertTrue(success['won'])
            self.assertIsNone(success['next'])
            self.assertIsNone(success['last'])
            self.assertNotIn('click', success)

    def test_selection_refreshes_before_submission(self):
        class Frame:
            shape = (1080, 1920, 3)
            def __getitem__(self, slices):
                self.dark = slices[1].start < 1000
                return self
            def mean(self):
                return 30 if self.dark else 220
        frame = Frame()
        for hand, desired, action in (
            ('aR kY qY jY 8Y 8G 7R 2G', (0,5,6,7), '弃牌'),
            ('kR qR jG tB 9Y 9G 7Y 3B', (0,1,2,3,4), '出牌·连环'),
        ):
            cards = tuple(hand.split())
            player = vine.Player()
            def hit(name, *region, **kw):
                visible = ('size', 'order', 'discard', 'd4', 'play' if selected else 'play_off',
                           'a4' if selected else 'p4')
                return (1,1) if name.removeprefix('vine_') in visible else None
            for n in range(len(desired)+1):
                selected = desired[:n]
                with patch.object(vine, 'read_hand', return_value=(cards, selected)):
                    result = player.step(frame, None, hit)
                if n < len(desired):
                    self.assertEqual(result['label'], f'选择第{desired[n]+1}张')
                else:
                    self.assertEqual(result['label'], action)
            with patch.object(vine, 'read_hand', return_value=None):
                self.assertEqual(player.step(frame, None, hit), {'page':'unknown', 'reason':'手牌未读全'})
