import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.daily_flow.modules import hotel
from src.daily_flow.modules.hotel_door import parse_progress
from src.daily_flow.modules.hotel_progress import HotelProgress


def scene(kind, progress=None, tier=None):
    return (kind, progress, tier)


class HotelFlowTests(unittest.TestCase):
    def simulate(self, scenes, *, count=5, lose_on_move=False, config=None, enable_step_turn=False, battle_result="返回观察", courtesy_slot=2, screenshot=None):
        frames = iter(frame for stage in scenes for frame in [stage] * count)
        now = [0]
        actions = []
        window = SimpleNamespace(hwnd=17)
        task = SimpleNamespace(
            config=config or {}, executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=window)),
            next_frame=lambda: next(frames, scene('unknown')),
            sleep=lambda n: now.__setitem__(0, now[0]+n),
            check_exit_policy=lambda: None, info_set=Mock(),
        )
        if screenshot is not None:
            task.screenshot = screenshot
        def check():
            if lose_on_move and now[0] > .8:
                raise RuntimeError('lost focus')

        def record(target, guard):
            guard()
            actions.append(target)

        def keys(keys, seconds, check, release_when=None):
            if keys == ('w',):
                self.assertTrue(callable(release_when))
                self.assertLessEqual(seconds, 6.)
                task.sleep(seconds)
            record(keys if len(keys)>1 else keys[0], check)

        native = SimpleNamespace(size=(1920,1080), hwnd_window=window, target=17, check=check,
                                 send_reward_esc=lambda check: record('esc',check),
                                  hotel_scroll=lambda check,n,verify:record(('scroll',n),check) or n,
                                 click_client=lambda label,point,check:record(label,check),
                                  activity_keys=keys,
                                 hotel_turn=lambda direction,check:record(direction,check) or 'turned')
        if enable_step_turn:
            native.hotel_turn_step = lambda step, check: record(('step', step), check) or 'turned'
        journal = SimpleNamespace(assert_clear=lambda: None)
        lease = SimpleNamespace(assert_valid=lambda: None)
        entries = {'home':('打开主菜单','esc'), 'menu':('打开待办事项',(559,481)),
                   'todo_tab':('切换希尔伯特旅馆页签',(952,239)),
                   'todo_card':('点击希尔伯特旅馆卡片',(574,526)),
                   'wagon':('进入希尔伯特旅馆','f'),
                   'lobby':('选择辉煌岁月层级',(1235,981)), 'tier':('选择难度I',(116,959)),
                   'hard':('登记入住难度III',(1518,988)), 'register':('登记入住难度I',(1518,988)),
                   'resume':('续订客房难度IV',(1665,988))}
        cards = {'c':('选择催化剂',(960,512)), 'cc':('确认催化剂',(1638,989)),
                  'l':('选择礼宾卡',hotel.hotel_cards.CARD_CENTERS[courtesy_slot-1]), 'lc':('确认礼宾卡',(1638,989))}
        cards.update(l2=cards['l'], lc2=cards['lc'], c2=cards['c'], cc2=cards['cc'])
        battle = Mock(side_effect=lambda *a, **kw: actions.append('combat') or battle_result)
        patches = [
            patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda frame,*a,**kw:frame)),
            patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
            patch.object(hotel, 'check_key_runtime'),
            patch.object(hotel.battle_mode, 'available', return_value=True),
            patch.object(hotel.battle_mode, 'ensure_simple'),
            patch.object(hotel.battle_mode, 'classify', return_value=('in_combat',None)),
            patch.object(hotel.hotel_entry, 'entry_action', side_effect=lambda f,*a: entries.get(f[0])),
            patch.object(hotel.hotel_entry, 'room_start', side_effect=lambda f,*a: f[0]=='start'),
            patch.object(hotel.hotel_cards, 'cards_action', side_effect=lambda f,*a,**kw: cards.get(f[0])),
            patch.object(hotel.hotel_cards, 'group_names', side_effect=lambda f,t,k:
                         (('火欧珀','猛火油','日出红') if f[0].endswith('2') else ('千层山','猫眼晶','斜长晶'))
                         if k == '催化剂' else (('弹奏竖琴','开幕鸣铳','鸢盾与骑枪') if f[0].endswith('2')
                                             else ('火海流淌','火中锻剑','盾上家徽'))),
            patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f,*a:f[1:]),
            patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f,*a,**kw: f[0] in ('door','turn','hook','lost','seen')),
            patch.object(hotel.hotel_door, 'door_action', side_effect=self.direction),
            patch.object(hotel.hotel_door.DoorTrack, 'follow', side_effect=self.direction),
            patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f,*a:
                         hotel.hotel_special.SHOP_PAGE if f[0]=='shop' else
                         '非免费，停止' if f[0]=='paid' else
                         hotel.hotel_special.SOUVENIR_STOP if f[0].startswith('souvenir') else None),
            patch.object(hotel.hotel_special, 'free_souvenir', side_effect=lambda f,*a,**kw:
                         {'souvenir':('选择纪念品',(516,580)), 'souvenir_ok':('确认纪念品',(1638,989))}.get(f[0])),
            patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f,*a:
                         {'page':'combat' if f[0]=='battle' else 'unknown'})),
            patch.object(hotel.combat, 'run_combat', battle),
        ]
        for item in patches:
            item.start()
        try:
            message = hotel.run_hotel(task,native,lease,journal)
        finally:
            for item in reversed(patches):
                item.stop()
        if battle.called:
            self.assertTrue(all(not c.kwargs['allow_manual_skills'] for c in battle.call_args_list))
            self.assertTrue(all(c.kwargs['hotel'] for c in battle.call_args_list))
        return message, actions

    @staticmethod
    def direction(frame, *args, **kwargs):
        return {'door':('靠近战斗门','w'), 'turn':('对准战斗门','left_small')}.get(frame[0])

    def test_track_follows_turn_but_never_starts_walk_on_disappearing_prompt(self):
        turn = scene('turn',(1,10),'I')
        door = scene('door',(1,10),'I')
        _, actions = self.simulate([turn]*4+[door]*2+[scene('paid')]*2, count=1)
        self.assertEqual(actions,['left_small','w'])
        _, actions = self.simulate([turn]*4+[door]+[scene('paid')]*2, count=1)
        self.assertEqual(actions,['left_small'])

    def test_stop_hands_raw_frame_to_task_screenshot(self):
        """ok-script 保存时会经 screenshot_processor 遮挡；这里预先遮挡会遮两次。"""
        paid = scene('paid')
        shot = Mock()
        msg, _ = self.simulate([paid], screenshot=shot)
        self.assertIn('停止', msg)
        shot.assert_called_once()
        self.assertEqual(shot.call_args.kwargs['name'], '旅馆待接手')
        # 交出的是本流程读到的帧对象本身（测试帧为元组，预先遮挡会改成数组或报错）。
        self.assertIn(shot.call_args.kwargs['frame'], (paid, scene('unknown')))
        self.assertIs(type(shot.call_args.kwargs['frame']), tuple)

    def test_walking_budget_resets_only_in_new_room(self):
        msg, actions = self.simulate([scene('door',(1,10),'I')]*3)
        self.assertIn('停止移动',msg)
        self.assertEqual(actions,['w','w','w'])
        _, actions = self.simulate([scene('door',(1,10),'I'),scene('door',(2,10),'I')],count=7)
        self.assertEqual(actions,['w']*4)

    def test_resume_requires_two_new_matches_and_rejects_changed_prompt_or_direction(self):
        action = ('靠近战斗门','w')
        now = [0.]
        task = SimpleNamespace(sleep=lambda n: now.__setitem__(0,now[0]+n))
        def resume(frames, reason='取帧超时'):
            track = SimpleNamespace(portal=None,reason='房号、难度或选门提示变化',
                                    follow=Mock(side_effect=frames))
            with patch.object(hotel,'monotonic',side_effect=lambda:now[0]):
                return hotel._reacquire(task, lambda:(object(),None), track, action, reason)
        self.assertTrue(resume([action,action]))
        self.assertFalse(resume([action,None]))
        self.assertFalse(resume([action,('对准战斗门','left_small')]))
        self.assertFalse(resume([], '门标不唯一'))

    def test_in_room_tier_ocr_mismatch_does_not_abort_active_run(self):
        mode = {'旅馆难度':'最高'}
        msg, actions = self.simulate([scene('hard')]*4 + [scene('start',(1,9),'III'),scene('battle'),
                    scene('door',(1,9),'III'),scene('battle'),scene('start',(2,9),'II'),scene('paid')],config=mode)
        self.assertEqual(actions.count('hotel_登记入住难度III'),1)
        self.assertEqual(actions.count('combat'),2)
        self.assertIn('非免费',msg)
        for cfg in ({'旅馆难度':'最高'}, {'旅馆难度':'最高-X'}, {'旅馆难度':'最低'}):
            with self.subTest(config=cfg):
                msg, actions = self.simulate(
                    [scene('start',(1,9),'IV'), scene('battle'),
                     scene('door',(1,9),'IV'), scene('battle'),
                     scene('start',(2,9),'V'), scene('paid')],
                    config=cfg,
                )
                self.assertEqual(actions.count('combat'), 2)
                self.assertIn('非免费', msg)

    def test_midroom_takeover_without_readable_tier_proceeds_for_all_modes(self):
        for mode in ('最高', '最低'):
            with self.subTest(mode=mode):
                msg, actions = self.simulate(
                    [scene('door',(2,12),None), scene('paid')],
                    config={'旅馆难度': mode},
                )
                self.assertEqual(actions, ['w'])
                self.assertIn('非免费', msg)

    def test_retry_only_reversible_operations(self):
        msg, actions = self.simulate([scene('tier')]*22+[scene('register')]*8+[scene('lobby')]*3)
        self.assertEqual(actions,['hotel_选择难度I']*4+['hotel_登记入住难度I'])
        self.assertIn('未重复提交',msg)

    def test_courtesy_slot_shortcut_then_confirm(self):
        for slot in (1,2,3):
            with self.subTest(slot=slot):
                _, actions = self.simulate([scene('start',(2,8),'I'),scene('l'),scene('lc'),scene('paid')],
                                           courtesy_slot=slot)
                self.assertEqual(actions, ['f',str(slot),'f'])

    def test_card_confirmation_requires_own_selection_and_same_kind(self):
        _, act = self.simulate([scene('start',(1,8),'I')] +
                               [scene(k) for k in ('lc', 'cc', 'c', 'lc', 'cc', 'paid')])
        self.assertEqual(act, ['f','hotel_选择催化剂','f'])

    def test_different_free_buff_pages_work_in_either_order(self):
        for sequence, first, second in (
                (('c','cc','l','lc'), '催化剂','礼宾卡'),
                (('l','lc','c','cc'), '礼宾卡','催化剂')):
            with self.subTest(sequence=sequence):
                _, act = self.simulate([scene('start',(2,8),'I')] +
                                       [scene(k) for k in (*sequence, *sequence, 'paid')])
                self.assertEqual(act, ['f', ('2' if first == '礼宾卡' else 'hotel_选择催化剂'), 'f', ('2' if second == '礼宾卡' else 'hotel_选择催化剂'), 'f'])

    def test_missed_confirmation_can_move_on_only_to_new_unselected_kind(self):
        for sequence, first, second in (
                (('c','lc','l','lc'), '催化剂','礼宾卡'),
                (('l','cc','c','cc'), '礼宾卡','催化剂')):
            with self.subTest(sequence=sequence):
                _, act = self.simulate([scene('start',(2,8),'I')] +
                                       [scene(k) for k in (*sequence, 'paid')])
                self.assertEqual(act, ['f',('2' if first == '礼宾卡' else 'hotel_选择催化剂'),('2' if second == '礼宾卡' else 'hotel_选择催化剂'),'f'])

    def test_catalyst_second_group_not_swallowed_or_replayed(self):
        _, act = self.simulate([scene('start',(5,9),'I')] + [scene(k) for k in (
            'c','cc','cc','unknown','c','cc','c2','cc2','c','cc','c2','cc2','paid')])
        self.assertEqual(act, ['f'] + ['hotel_选择催化剂','f']*2)

    def test_buff_groups_reject_reorder_single_title_change_or_unreadable(self):
        r = HotelProgress()
        r.buff_groups['礼宾卡'] = [('甲','乙','丙')]
        self.assertFalse(r.new_buff_group('礼宾卡',('丙','甲','乙')))
        self.assertFalse(r.new_buff_group('礼宾卡',('甲','乙','丁')))
        self.assertFalse(r.new_buff_group('礼宾卡', None))
        self.assertFalse(r.new_buff_group('催化剂',('丙','丁','戊')))
        self.assertTrue(r.new_buff_group('礼宾卡',('丙','丁','戊')))
        r.buff_groups['礼宾卡'].append(None)
        self.assertFalse(r.new_buff_group('礼宾卡',('丁','戊','己')))

    def test_two_distinct_courtesy_sets_in_one_room(self):
        _, act = self.simulate([scene('start',(5,9),'I')] + [
            scene(k) for k in ('l','lc','lc','unknown','l','lc','l2','lc2','l2','lc2','paid')])
        self.assertEqual(act, ['f']+['2','f']*2)

    def test_todo_entry_coordinates_allow_jitter_but_not_another_target(self):
        for label in ('打开待办事项', '切换希尔伯特旅馆页签', '点击希尔伯特旅馆卡片'):
            def item(x, y, name=label):
                return None, None, (name, (x, y)), None
            self.assertTrue(hotel._same_step(item(574, 526), item(578, 522)))
            self.assertFalse(hotel._same_step(item(574, 526), item(574, 620)))

    def test_todo_entry_full_path_slow_loading_blackscreen_and_no_duplicate_inputs(self):
        """完整待办事项路线：慢加载/黑屏/传送落地延迟出F/过场动画期间绝不重复点击卡片、连按F或重开菜单。"""
        scenes = (
            [scene('home')] * 6
            + [scene('menu')] * 4
            + [scene('todo_tab')] * 4
            + [scene('todo_card')] * 4
            + [scene('unknown')] * 320
            + [scene('home')] * 12
            + [scene('wagon')] * 4
            + [scene('unknown')] * 320
            + [scene('home')] * 5
            + [scene('lobby')] * 4
            + [scene('tier')] * 4
            + [scene('register')] * 4
            + [scene('paid')] * 4
        )
        msg, actions = self.simulate(scenes, count=1)
        self.assertIn('非免费', msg)
        self.assertEqual(actions, [
            'esc',
            'hotel_打开待办事项',
            'hotel_切换希尔伯特旅馆页签',
            'hotel_点击希尔伯特旅馆卡片',
            'f',
            'hotel_选择辉煌岁月层级',
            'hotel_选择难度I',
            'hotel_登记入住难度I',
        ])
        self.assertFalse(any(isinstance(a, tuple) and a[0] == 'scroll' for a in actions))

    def test_todo_entry_mid_route_takeover_from_any_stage(self):
        """支持从待办事项新路线任意中间页面启动接手，直达旅馆大厅并接回主线登记流程。"""
        tail = ['hotel_选择辉煌岁月层级', 'hotel_选择难度I', 'hotel_登记入住难度I']
        cases = [
            ('menu', ['hotel_打开待办事项', 'hotel_切换希尔伯特旅馆页签', 'hotel_点击希尔伯特旅馆卡片', 'f', *tail]),
            ('todo_tab', ['hotel_切换希尔伯特旅馆页签', 'hotel_点击希尔伯特旅馆卡片', 'f', *tail]),
            ('todo_card', ['hotel_点击希尔伯特旅馆卡片', 'f', *tail]),
            ('wagon', ['f', *tail]),
            ('lobby', tail),
        ]
        order = ['menu', 'todo_tab', 'todo_card', 'unknown', 'wagon', 'unknown', 'lobby', 'tier', 'register', 'paid']
        for start_stage, expected_actions in cases:
            with self.subTest(start_stage=start_stage):
                idx = order.index(start_stage)
                seq = [scene(s) for s in order[idx:]]
                msg, actions = self.simulate(seq, count=6)
                self.assertIn('非免费', msg)
                self.assertEqual(actions, expected_actions)

    def test_todo_entry_bounded_retries_and_no_repeat_after_leaving_page(self):
        """普通导航卡在原页最多重试3次（共4次）；离开卡片/马车进入过渡后绝不再重复点击或按F。"""
        _, actions_tab = self.simulate([scene('todo_tab')] * 260, count=1)
        self.assertEqual(actions_tab, ['hotel_切换希尔伯特旅馆页签'] * 4)

        # 点击卡片后直接黑屏超时 -> 仅点 1 次，文案准确提示“未重复点击”。
        msg_card_once, actions_card_once = self.simulate([scene('todo_card')] * 4, count=1)
        self.assertEqual(actions_card_once, ['hotel_点击希尔伯特旅馆卡片'])
        self.assertIn('未重复点击', msg_card_once)

        # 点击卡片已进入黑屏过渡，即使黑屏后偶发再闪回待办卡片也不重复点击
        _, actions_card = self.simulate(
            [scene('todo_card')] * 4 + [scene('unknown')] * 60 + [scene('todo_card')] * 60 + [scene('register')] * 4 + [scene('paid')] * 3,
            count=1,
        )
        self.assertEqual(actions_card.count('hotel_点击希尔伯特旅馆卡片'), 1)

        # 马车按 F 已进入黑屏过场，即使偶发再闪回马车提示也不重复按 F；单次按 F 超时提示“未重复按键”。
        msg_wagon_once, actions_wagon_once = self.simulate([scene('wagon')] * 4, count=1)
        self.assertEqual(actions_wagon_once, ['f'])
        self.assertIn('未重复按键', msg_wagon_once)

        # 马车持续未响应发生重试后超时 -> 最多 1+3=4 次，文案如实体现重试且不得显示“未重复按键”。
        msg_wagon_retry, actions_wagon_retry = self.simulate([scene('wagon')] * 650, count=1)
        self.assertEqual(actions_wagon_retry, ['f'] * 4)
        self.assertIn('重试 3/3', msg_wagon_retry)
        self.assertNotIn('未重复按键', msg_wagon_retry)

    def test_todo_entry_alternating_card_and_tab_cannot_bypass_retry_limit_or_refresh_timeout(self):
        """离线复现 ['todo_card', 'todo_tab'] * 8 交替识别：不回切页签、不绕过重试上限、不无限续期超时、文案不误报未重复点击。"""
        msg, actions = self.simulate([scene(k) for k in ['todo_card', 'todo_tab'] * 8], count=5)
        self.assertEqual(actions.count('hotel_切换希尔伯特旅馆页签'), 0)
        self.assertLessEqual(actions.count('hotel_点击希尔伯特旅馆卡片'), 2)
        self.assertGreaterEqual(actions.count('hotel_点击希尔伯特旅馆卡片'), 1)
        if actions.count('hotel_点击希尔伯特旅馆卡片') > 1:
            self.assertNotIn('未重复点击', msg)
            self.assertIn('重试', msg)

        # 超长持续交替也不得突破 1+3=4 次上限，且 75 秒内正常超时停机。
        msg_long, actions_long = self.simulate([scene(k) for k in ['todo_card', 'todo_tab'] * 80], count=5)
        self.assertEqual(actions_long.count('hotel_切换希尔伯特旅馆页签'), 0)
        self.assertEqual(actions_long.count('hotel_点击希尔伯特旅馆卡片'), 4)
        self.assertIn('重试 3/3', msg_long)
        self.assertNotIn('未重复点击', msg_long)

        # 前置阶段交替（menu <-> todo_tab）同样不允许倒退或绕过重试上限。
        _, actions_pre = self.simulate([scene(k) for k in ['todo_tab', 'menu'] * 30], count=5)
        self.assertEqual(actions_pre.count('hotel_打开待办事项'), 0)
        self.assertEqual(actions_pre.count('hotel_切换希尔伯特旅馆页签'), 4)

    def test_three_rooms_and_persistent_pages_use_one_run(self):
        initial = [scene(k) for k in ('home','menu','todo_tab','todo_card','wagon','lobby','tier','register')]
        for total in (10,12,15):
            with self.subTest(total=total):
                seen = initial+[scene('start',(1,total),'I'),scene('battle'),scene('battle'),
                                *[scene(k) for k in ('c','cc','cc','l','lc','lc')],
                                scene('door',(1,total),'I'),
                                # Incoming HUD was hidden in the supplied capture.
                                scene('battle'),scene('battle'),scene('c'),scene('cc'),
                                scene('door',(2,total),'I'),scene('battle'),scene('door',(3,total),'I'),
                                scene('paid')]
                message, actions = self.simulate(seen)
                self.assertEqual(actions.count('combat'),3)
                for kind, count in [('催化剂', 2), ('礼宾卡', 1)]:
                    selected = [i for i, name in enumerate(actions) if name == ('2' if kind == '礼宾卡' else 'hotel_选择催化剂')]
                    self.assertEqual(len(selected), count)
                    self.assertTrue(all(actions[i+1] == 'f' for i in selected))
                self.assertEqual(actions.count('hotel_登记入住难度I'),1)
                self.assertIn('非免费',message)

    def test_middle_entry_and_last_room_are_not_success(self):
        for total in (10,12,15):
            with self.subTest(total=total):
                result, actions = self.simulate([scene('start',(total,total),'I'),scene('battle'),scene('battle')])
                self.assertEqual(actions,['f','combat'])
                self.assertIn('未核实成功结算',result)

    def test_hud_timeout_allows_one_verified_reentry_only(self):
        start = [scene('start',(3,10),'I')]*5 + [scene('battle')]*2
        recovered = [scene('unknown'), scene('battle'), scene('battle')]
        _, actions = self.simulate(start + recovered*3, count=1,
                                   battle_result=hotel.combat.HOTEL_HUD_TIMEOUT)
        self.assertEqual(actions, ['f','combat','combat'])
        _, actions = self.simulate(start + [scene('unknown'), scene('battle'), scene('paid')], count=1,
                                   battle_result=hotel.combat.HOTEL_HUD_TIMEOUT)
        self.assertEqual(actions, ['f','combat'])

    def test_shop_escape_once_then_wait_for_exit_prompt(self):
        room = (4,8)
        _, actions = self.simulate([scene('unknown',room,'I'), scene('shop'), scene('shop'),
                                    scene('start',room,'I'), scene('door',room,'I'), scene('paid')])
        self.assertEqual(actions, ['esc','w'])
        msg, actions = self.simulate([scene('unknown',room,'I'), scene('shop'), scene('shop')])
        self.assertEqual(actions, ['esc'])
        self.assertIn('未重复按 Esc', msg)

    def test_shop_rechecks_before_escape_and_requires_hotel_on_resume(self):
        with patch.object(hotel.hotel_special,'hotel_shop_identity',return_value=False):
            _, actions = self.simulate([scene('shop')])
            self.assertEqual(actions, [])
        with patch.object(hotel.hotel_special,'hotel_shop_identity',return_value=True):
            _, actions = self.simulate([scene('shop'),scene('door',(4,8),'I'),scene('paid')])
            self.assertEqual(actions,['esc','w'])
            _, actions = self.simulate([scene('shop')]*2+[scene('paid')]*2,count=1)
            self.assertEqual(actions, [])

    def test_left_curtain_only_turns_once_after_card_never_walks(self):
        room = (1,8)
        left = scene('left_edge',room,'I')
        with patch.object(hotel.hotel_door, 'left_curtain',
                          side_effect=lambda f: (336,444) if f[0]=='left_edge' else None):
            _, actions = self.simulate([left, scene('c',room,'I'),scene('cc',room,'I'),
                                        left,left,scene('paid')], enable_step_turn=True)
        self.assertEqual(actions,['hotel_选择催化剂','f',('step',-320)])

    def test_after_courtesy_supply_marker_can_replace_unreadable_prompt(self):
        def direction(frame,*args,track=None,**kwargs):
            if frame[0] != 'supply':
                return None
            if track:
                track.kind, track.x, track.y = '补给门',930,270
                track.door_stage = '首次锁定门标'
            return '靠近补给门', 'w'
        with patch.object(self,'direction',side_effect=direction):
            _, actions = self.simulate([scene('unknown',(3,8),'I'),scene('supply',(3,8),'I'),
                                        scene('l'),scene('lc'),scene('supply',(3,8),'I'), scene('paid')])
        self.assertEqual(actions,['2','f','w'])

    def test_supply_room_bypasses_interaction_and_resumes_after_door(self):
        def direction(frame,*args,track=None,**kwargs):
            if frame[0] == 'door':
                if track:
                    track.kind, track.x, track.y = ('补给门' if frame[1][0]==3 else '战斗门'),950,230
                return '靠近补给门' if frame[1][0]==3 else '靠近战斗门', 'w'
        with patch.object(self,'direction',side_effect=direction):
            _, actions = self.simulate([scene('door',(3,8),'I'), scene('start',(4,8),'I'),
                                        scene('door',(4,8),'I'), scene('start',(5,8),'I')])
        self.assertEqual(actions,['w','w','f'])

    def test_checkout_after_boss_only_once_then_stop(self):
        special = hotel.hotel_special
        def decide(frame,task,**kw):
            return {'blue':('靠近退房离店','checkout_walk'),'check':('退房离店','f')}.get(frame[0])
        with patch.object(special,'checkout_action',side_effect=decide), \
             patch.object(special,'checkout_marker',return_value=(937,292,68)), \
             patch.object(special,'summary_exit',side_effect=lambda f,*a:special.SUMMARY_EXIT if f[0]=='end' else None):
            result,actions=self.simulate([scene('unknown',(8,8),'I'),scene('battle'),
                scene('blue',(8,8),'I'),scene('check',(8,8),'I'),scene('check',(8,8),'I'),
                scene('end'),scene('register')],enable_step_turn=True)
            self.assertEqual(actions,['combat','w','f','hotel_退出退房结算'])
            self.assertIn('退出',result)
            _,actions=self.simulate([scene('check',(7,8),'I'),scene('paid')],enable_step_turn=True)
            self.assertEqual(actions,[])

    def test_phone_to_souvenir_then_boss_door(self):
        special = hotel.hotel_special
        event = {'align':('对准事件电话','phone_right'), 'walk':('靠近随机事件','event_step'),
                 'side':('横移靠近电话','phone_d'), 'phone':('电话开启随机事件','f')}
        lines = ['接听','午餐介绍','显示套餐选项','食肉者狂欢','答复','备餐','用餐']
        def dialogue(frame,*args):
            if frame[0] in lines:
                return '电话对白·'+frame[0], (1430,521) if frame[0]=='食肉者狂欢' else (960,1004)
        def boss(frame,*args,track=None,**kw):
            if frame[0]=='door':
                if track:
                    track.kind,track.x,track.y = '首领门',900,230
                return '靠近首领门','w'
        with patch.object(special,'event_target',side_effect=lambda f,t:event.get(f[0])), \
             patch.object(special,'phone_marker',return_value=(200,30)), \
             patch.object(special,'phone_dialogue',side_effect=dialogue), \
             patch.object(self,'direction',side_effect=boss):
            _,actions = self.simulate([scene(k,(7,8),'I') for k in event]+
                [scene(k) for k in lines+['souvenir','souvenir_ok']]+
                [scene('door',(7,8),'I'),scene('paid',(8,8),'I')],enable_step_turn=True)
        self.assertEqual(actions,[('step',500),'w','d','f']+
                         ['hotel_电话对白·'+k for k in lines]+['1','f','w'])

    def test_dismiss_event_buff_once_only_after_our_confirmation(self):
        special = hotel.hotel_special
        with patch.object(special,'event_target',side_effect=lambda f,t:
                          ('电话开启随机事件','f') if f[0]=='phone' else None), \
             patch.object(special,'event_continue',side_effect=lambda f,t,**kw:
                          special.EVENT_CONTINUE if f[0]=='overlay' else None):
            scenes = [scene('souvenir'),scene('souvenir_ok')]+[scene('overlay')]*6+[scene('paid')]
            _,actions=self.simulate([scene('phone',(7,8),'I')]+scenes,enable_step_turn=True)
            self.assertEqual(actions,['f','1','f','hotel_关闭事件增益展示'])
            _,actions=self.simulate([scene('unknown',(7,8),'I')]+scenes,enable_step_turn=True)
            self.assertEqual(actions,['1','f'])

    def test_souvenir_without_our_selection_is_not_confirmed(self):
        _, actions = self.simulate([scene('start',(3,10),'I'), scene('battle'),
                                    scene('souvenir_ok'), scene('paid')])
        self.assertEqual(actions, ['f','combat'])

    def test_souvenir_animation_does_not_repeat_or_confirm_paid_dialog(self):
        msg, actions = self.simulate([scene('start',(3,10),'I'), scene('battle'),
                                      scene('souvenir'), scene('souvenir_ok'), scene('souvenir_flying'),
                                      scene('paid')])
        self.assertEqual(actions, ['f','combat','1','f'])
        self.assertIn('非免费',msg)

    def test_midroom_requires_two_room_reads_not_two_difficulty_reads(self):
        _,actions = self.simulate([scene('start',(2,10),'I')]+[scene('start',None,None)]*5
                                  +[scene('battle')]*5, count=1)
        self.assertEqual(actions, [])
        _,actions = self.simulate([scene('start',(2,10),'I')]+[scene('start',(2,10),None)]*5
                                  +[scene('battle')]*5, count=1)
        self.assertIn('f', actions)
        self.assertIn('combat', actions)

    def test_room_mismatch_blocks_input_while_midroom_different_tier_proceeds(self):
        result, actions = self.simulate([scene('start',(1,15),'III'), scene('paid')])
        self.assertEqual(actions, ['f'])
        self.assertIn('非免费', result)
        for bad in ((4,12),(2,15),(1,15)):
            msg, act = self.simulate([scene('door',(2,12),'I'),scene('battle',bad,'I')])
            self.assertNotIn('combat',act)
            self.assertIn('房号',msg)

    def test_unverified_hook_sends_no_turn_or_interaction(self):
        msg, actions = self.simulate([scene('hook',(1,12),'I')]*50)
        self.assertEqual(actions, ['right']*hotel.MAX_SCANS)
        self.assertNotIn('f', actions)
        self.assertNotIn('w', actions)
        self.assertIn('停止', msg)

    def test_no_visible_door_scans_then_locks_and_advances(self):
        def direction(frame, *args, track=None, **kwargs):
            if frame[0] == 'seen':
                return None
            if frame[0] == 'door':
                if track is not None and not track.kind:
                    track.kind, track.x, track.y, track.scale = '战斗门', 1100, 300, 1
                    track.template_reads = 0
                return '靠近战斗门', 'w'
        with patch.object(self, 'direction', side_effect=direction):
            msg, actions = self.simulate([scene('seen',(1,8),'I')]*10 +
                                         [scene('door',(1,8),'I')]*4 +
                                         [scene('paid')]*2, count=1)
        self.assertIn('right', actions)
        self.assertEqual(actions[-1], 'w')
        self.assertEqual(actions, ['right','right','w'])
        self.assertIn('非免费', msg)

    def test_varying_room_count_uses_confirmed_progress_not_turn_count(self):
        for total in (8, 12, 15):
            r = HotelProgress()
            self.assertFalse(r.observe((total-2,total)))
            self.assertTrue(r.observe((total-2,total)))
            r.door_walked = True
            self.assertFalse(r.observe((total-1,total)))
            self.assertFalse(r.observe(None))
            self.assertFalse(r.observe((total-1,total)))
            self.assertTrue(r.observe((total-1,total)))
            self.assertEqual(r.room,(total-1,total))

    def test_lost_focus_releases_flow_without_dispatch(self):
        with self.assertRaisesRegex(RuntimeError,'lost focus'):
            self.simulate([scene('unknown')]*3+[scene('door',(1,12),'I')],lose_on_move=True)

    def test_progress_is_not_an_enemy_counter_and_requires_two_observations(self):
        self.assertEqual(parse_progress(('进度','10/15','辉煌岁月层级难度I')),(10,15))
        self.assertIsNone(parse_progress(('击败所有敌人','0/6')))
        self.assertIsNone(parse_progress(('进度','16/15','辉煌岁月层级难度I')))
        self.assertIsNone(parse_progress(('进度','2/15','3/15','辉煌岁月层级难度I')))
        r = HotelProgress()
        self.assertFalse(r.observe((1,12)))
        self.assertFalse(r.observe(None))
        self.assertFalse(r.observe((1,12)))
        self.assertTrue(r.observe((1,12)))
        r.door_walked = True
        r.begin_provisional()
        r.sent.add('combat')
        self.assertFalse(r.observe((2,12)))
        self.assertTrue(r.observe((2,12)))
        self.assertIn('combat',r.sent)
        self.assertIsNone(HotelProgress().room)  # New task starts a fresh session.


    def test_midpoint_rechecks_door_corrects_once_and_stops_on_changed_page(self):
        def direction(frame, *args, track=None, **kwargs):
            nonlocal current
            if frame[0] not in ('door','turn'):
                return None
            if track is not None:
                current = track
                track.kind = '战斗门'
            current.y = 200
            current.x = 845 if frame[0] == 'turn' else 876
            return current.direction()

        def walk(native, guard, track, action, seconds, **kwargs):
            durations.append(seconds)
            native.activity_keys(('w',), seconds, guard, release_when=lambda:False)
            return '达到本段时限'

        current = None
        door, turn, stop = scene('door',(2,8),'I'), scene('turn',(2,8),'I'), scene('paid')
        with patch.object(self,'direction',side_effect=direction), patch.object(hotel,'_walk',side_effect=walk):
            durations = []
            _, actions = self.simulate([door]*4+[turn]*3+[door]*2+[stop]*2,count=1,enable_step_turn=True)
            self.assertEqual(durations, [2.,6.])
            self.assertEqual([actions[0],actions[-1]], ['w','w'])
            self.assertEqual(len(actions),3)
            self.assertEqual(actions[1][0], 'step')
            self.assertLess(actions[1][1],0)
            durations.clear()
            _, actions = self.simulate([door]*4+[stop]*2,count=1,enable_step_turn=True)
            self.assertEqual(durations, [2.])
            self.assertEqual(actions,['w'])

    def test_near_door_strafe_then_recheck_and_walk(self):
        def direction(frame, *args, track=None, **kwargs):
            if frame[0] == 'door':
                if track:
                    track.kind, track.x, track.y = '战斗门', 691, 56
                    track.close_approach = True
                return '靠近战斗门','w'

        def portal(track, frame):
            track.x, track.y = (x if not track.side_steps or stuck else 720), 718
            track.portal = (track.x, track.y, 220)
            return track._portal_direction()

        for x, key, stuck in ((625,'a',False),(815,'d',False),(625,'a',True)):
            with self.subTest(x=x, stuck=stuck), patch.object(self, 'direction', side_effect=direction), \
                    patch.object(hotel.hotel_door.DoorTrack,'follow_portal',portal):
                msg, actions = self.simulate([scene('door',(2,8),'I')]*4 +
                                             [scene('lost',(2,8),'I')]*(16 if stuck else 6) +
                                             [scene('paid')]*2, count=1, enable_step_turn=True)
                self.assertEqual(actions, ['w',('w',key),('w',key),('w',key)] if stuck else ['w',('w',key),'w'])
                if stuck:
                    self.assertIn('横移后仍未对准', msg)

    def test_walk_through_portal_never_steers(self):
        action = ('靠近战斗门','w')
        track = SimpleNamespace(portal=(663,718,219), x=663, y=718, reason='偏离门洞中线',
                                follow=Mock(side_effect=[action,None]))
        def keys(keys, seconds, guard, release_when):
            self.assertEqual(keys, ('w',))
            self.assertFalse(release_when())
            self.assertTrue(release_when())
        native = SimpleNamespace(activity_keys=keys, hotel_steer=Mock(), capture=Mock(),size=(1920,1080))
        with patch.object(hotel, 'FrameGate'):
            self.assertEqual(hotel._walk(native, lambda:None, track, action, 2.), '偏离门洞中线')
        native.hotel_steer.assert_not_called()

    def test_logged_close_loss_never_restarts_a_full_scan(self):
        def direction(frame, *args, track=None, **kwargs):
            if frame[0] == 'door':
                if track:
                    track.kind, track.x, track.y = '战斗门', 691, 56
                    track.close_approach = True
                return '靠近战斗门','w'
        with (patch.object(self, 'direction', side_effect=direction),
              patch.object(hotel.hotel_door.DoorTrack,'follow_portal',return_value=None)):
            msg, actions = self.simulate([scene('door',(2,8),'I')]*4 +
                                         [scene('lost',(2,8),'I')]*16, count=1, enable_step_turn=True)
        self.assertEqual(actions, ['w'])
        self.assertIn('近门连续丢失', msg)

    def test_lost_door_search_turns_twice_then_waits_for_actual_recovery(self):
        def direction(frame, *args, track=None, **kwargs):
            if frame[0] == 'seen' and track:
                track.kind, track.x, track.y = '战斗门', 834, 133
            if frame[0] == 'door':
                return '靠近战斗门', 'w'
        with patch.object(self, 'direction', side_effect=direction):
            _, actions = self.simulate([scene('seen',(1,8),'I')] +
                                       [scene('lost',(1,8),'I')]*12 +
                                       [scene('door',(1,8),'I'),scene('paid')])
        self.assertEqual(actions, ['left_small','left_small','w'])

    def test_stale_transition_lock_resets_and_relocks_visible_door(self):
        seen_tracks = []
        relocked = False

        def direction(frame, *args, track=None, **kwargs):
            nonlocal relocked
            if frame[0] == 'seen':
                seen_tracks.append(track)
                track.kind, track.x, track.y, track.scale = '战斗门', 1100, 300, 1
                track.template_reads = 0
                track.block_search = True
                track.door_counts = (1, 0)
                track.door_stage = '只看到其他门，原锁定门不在局部'
                return None
            if frame[0] == 'door':
                if track is not None:
                    seen_tracks.append(track)
                if track is not None and not track.kind:
                    relocked = True
                    track.kind, track.x, track.y, track.scale = '战斗门', 1100, 300, 1
                    track.template_reads = 0
                return '靠近战斗门', 'w'
        with patch.object(self, 'direction', side_effect=direction):
            msg, actions = self.simulate(
                [scene('seen',(1,8),'I')]*5 + [scene('door',(1,8),'I')]*4 +
                [scene('paid')]*2, count=1)
        self.assertEqual(actions, ['w'])
        self.assertEqual(len({id(t) for t in seen_tracks}), 2)
        self.assertTrue(relocked)
        self.assertIn('非免费', msg)

    def test_walk_then_marker_mismatch_relocks_and_resumes_advance(self):
        for stage in ('门标失配', '门标图案未确认'):
            with self.subTest(stage=stage):
                seen_tracks = []
                relocked = False

                def direction(frame, *args, track=None, **kwargs):
                    nonlocal relocked
                    if frame[0] == 'seen':
                        seen_tracks.append(track)
                        track.block_search = True
                        track.door_counts = (1, 0)
                        track.door_stage = stage
                        return None
                    if frame[0] == 'door':
                        if track is not None:
                            seen_tracks.append(track)
                        if track is not None and not track.kind:
                            if len({id(t) for t in seen_tracks}) > 1:
                                relocked = True
                            track.kind, track.x, track.y, track.scale = '战斗门', 960, 256, 1
                            track.template_reads = 0
                        return '靠近战斗门', 'w'
                    return None

                with patch.object(self, 'direction', side_effect=direction):
                    msg, actions = self.simulate(
                        [scene('door',(1,8),'I')]*4 +
                        [scene('seen',(1,8),'I')]*4 +
                        [scene('door',(1,8),'I')]*3 +
                        [scene('paid')]*2, count=1)
                self.assertEqual(actions, ['w', 'w'])
                self.assertEqual(len({id(t) for t in seen_tracks}), 2)
                self.assertTrue(relocked)
                self.assertIn('非免费', msg)

    def test_turn_controller_calibrates_gain_and_damps_overshoot(self):
        ctrl = hotel._TurnController()
        # 未校准首转受限于安全探针上限 TURN_FIRST_MAX_STEP (350)
        self.assertEqual(ctrl.compute_step(-600), -hotel.TURN_FIRST_MAX_STEP)
        # 实机标定：左转 -200 鼠标单位使门标右移 +84px -> measured = 0.42，平滑到 ~0.38
        ctrl.observe(678, 762, -200)
        self.assertTrue(ctrl.calibrated)
        self.assertAlmostEqual(ctrl.px_per_unit, 0.38, places=2)
        # 校准后允许更大步长快速收敛，且过冲时自动降低阻尼幅度
        normal = abs(ctrl.compute_step(-280))
        damped = abs(ctrl.compute_step(-280, overshot=True))
        self.assertGreater(normal, hotel.TURN_FIRST_MAX_STEP)
        self.assertLess(damped, normal)
        # 同向漂移或极小位移不污染增益
        ctrl.observe(762, 700, -200)
        ctrl.observe(762, 768, -200)
        self.assertAlmostEqual(ctrl.px_per_unit, 0.38, places=2)
        # 扫视步长随灵敏度自适应
        self.assertEqual(ctrl.scan_step(), round(hotel.SCAN_SHIFT_PX / ctrl.px_per_unit))
        ctrl.observe(960, 760, 200)  # measured=1.0 -> smoothed ~0.69
        self.assertLess(ctrl.scan_step(), 800)

    def test_step_turn_scans_continuously_stops_on_door_and_aligns_to_walk(self):
        door_x = [None]
        active_track = [None]

        def direction(frame, *args, track=None, **kwargs):
            if track is not None:
                active_track[0] = track
            if frame[0] == 'seen':
                if track is not None:
                    track.door_counts = (0, 0)
                return None
            if frame[0] == 'door_right':
                t = track if track is not None else active_track[0]
                if t is not None:
                    if not t.kind:
                        t.kind, t.x, t.y, t.scale = '战斗门', 1260, 260, 1
                        t.template_reads = 0
                        door_x[0] = 1260
                    t.door_counts = (1, 0)
                    t.x = door_x[0]
                return t.direction()
            return None

        def step_side_effect(step, check):
            check()
            if door_x[0] is not None:
                door_x[0] -= round(step * 0.42)
            return 'turned'

        with patch.object(self, 'direction', side_effect=direction):
            frames = (
                [scene('seen', (1, 8), 'I')] * 5 +      # 2帧确认房号 + 2帧miss触发扫视 + 1帧扫视未见门
                [scene('door_right', (1, 8), 'I')] * 10 +  # 第2步扫视见门停扫 -> 比例对准 -> 无缝按 W
                [scene('paid')] * 2
            )
            now = [0]
            actions = []
            window = SimpleNamespace(hwnd=17)
            it = iter(frames)
            task = SimpleNamespace(
                config={}, executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=window)),
                next_frame=lambda: next(it, scene('paid')),
                sleep=lambda n: now.__setitem__(0, now[0]+n),
                check_exit_policy=lambda: None, info_set=Mock(),
            )
            def keys(k, seconds, check, release_when=None):
                check()
                task.sleep(seconds)
                actions.append(k[0])
            def step_turn(step, check):
                res = step_side_effect(step, check)
                actions.append(('step', step))
                return res
            native = SimpleNamespace(
                size=(1920, 1080), hwnd_window=window, target=17, check=lambda: None,
                send_reward_esc=lambda check: None,
                hotel_scroll=lambda check, n, verify: n,
                click_client=lambda label, point, check: None,
                activity_keys=keys,
                hotel_turn=lambda d, check: actions.append(d) or 'turned',
                hotel_turn_step=step_turn,
            )
            patches = [
                patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
                patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
                patch.object(hotel, 'check_key_runtime'),
                patch.object(hotel.battle_mode, 'available', return_value=True),
                patch.object(hotel.battle_mode, 'ensure_simple'),
                patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
                patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
                patch.object(hotel.hotel_entry, 'room_start', return_value=False),
                patch.object(hotel.hotel_cards, 'cards_action', return_value=None),
                patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: f[1:]),
                patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f[0] in ('seen', 'door_right')),
                patch.object(hotel.hotel_door, 'door_action', side_effect=direction),
                patch.object(hotel.hotel_door.DoorTrack, 'follow', side_effect=direction),
                patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: '非免费，停止' if f[0] == 'paid' else None),
                patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'})),
            ]
            for p in patches:
                p.start()
            try:
                msg = hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
            finally:
                for p in reversed(patches):
                    p.stop()
        # 先有2次大步幅连续扫视(1500)，见门即停，随后比例对准到右越肩补偿目标x(~886±55)并直接按 'w'
        step_vals = [a[1] for a in actions if isinstance(a, tuple) and a[0] == 'step']
        self.assertGreaterEqual(len(step_vals), 3)
        self.assertEqual(step_vals[:2], [hotel.SCAN_MAX_STEP, hotel.SCAN_MAX_STEP])
        self.assertTrue(all(0 < v <= hotel.TURN_MAX_STEP for v in step_vals[2:]))
        self.assertEqual(actions[-1], 'w')
        expected_aim = hotel.hotel_door.aim_x_for(260)
        self.assertLessEqual(abs(door_x[0] - expected_aim), hotel.TURN_CENTER_PX)
        self.assertIn('非免费', msg)

    def test_tier_flicker_does_not_drop_move_confirmation(self):
        # 房号已授权后，难度文字在 'I' 和 None 间闪烁不应导致同一移动动作被判不一致
        frames = [
            scene('door', (1, 8), 'I'),
            scene('door', (1, 8), 'I'),
            scene('door', (1, 8), None),
            scene('door', (1, 8), 'I'),
            scene('paid'),
            scene('paid'),
        ]
        msg, actions = self.simulate(frames, count=1)
        self.assertEqual(actions, ['w'])
        self.assertIn('非免费', msg)

    def test_boss_objective_matches_regular_hotel_objective(self):
        import numpy as np
        frame = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        boss = hotel.BossObjective(SimpleNamespace())
        with (patch.object(hotel, 'monotonic', return_value=1.0),
              patch.object(hotel, '_read', return_value=('击败所有敌人：0/6',))):
            self.assertTrue(boss(frame))
        with (patch.object(hotel, 'monotonic', return_value=1.0),
              patch.object(hotel, '_read', return_value=('未知提示',))):
            self.assertFalse(hotel.BossObjective(SimpleNamespace())(frame))

    def test_walk_side_strafe_stops_on_hud_change(self):
        import numpy as np
        frame1 = np.full((1080, 1920, 3), 20, dtype=np.uint8)
        rng = np.random.RandomState(1)
        frame1[108:281, 30:395] = rng.randint(40, 220, (173, 365, 3), dtype=np.uint8)
        frame1[280:335, 20:510] = rng.randint(40, 220, (55, 490, 3), dtype=np.uint8)
        frame2 = frame1.copy()
        frame2[108:281, 30:395] = 0
        track = hotel.hotel_door.DoorTrack(compensate=True)
        track.hud = tuple(line[4:-4, 4:-4] for line in track._hud(frame1))
        recorded = {}
        def fake_keys(keys, duration, guard, release_when=None):
            recorded['keys'] = keys
            recorded['duration'] = duration
            recorded['r1'] = release_when()
            recorded['r2'] = release_when()
        native = SimpleNamespace(
            size=(1920, 1080),
            capture=SimpleNamespace(get_frame_for_probe=Mock(side_effect=[frame1, frame2])),
            activity_keys=fake_keys,
        )
        with patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, **kw: f)):
            reason = hotel._walk(native, lambda: None, track, ('横移对准门洞', 'd'), 0.28, side='d')
        self.assertEqual(recorded['keys'], ('w', 'd'))
        self.assertAlmostEqual(recorded['duration'], 0.28)
        self.assertFalse(recorded['r1'])
        self.assertTrue(recorded['r2'])
        self.assertIn('房号', reason)

    def test_scan_triggers_hotel_pitch_once_at_scan_8(self):
        frames = [scene('seen', (1, 8), 'I')] * 60 + [scene('paid')] * 4
        index = 0
        now = [0.0]
        pitch_calls = []
        scan_count = [0]

        def next_frame():
            nonlocal index
            frame = frames[min(index, len(frames) - 1)]
            index += 1
            return frame

        def sleep(seconds):
            now[0] += seconds

        task = SimpleNamespace(
            config={},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=SimpleNamespace(hwnd=1))),
            next_frame=next_frame,
            sleep=sleep,
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
        )
        native = SimpleNamespace(
            target=1,
            size=(1920, 1080),
            hwnd_window=task.executor.method.hwnd_window,
            check=lambda: None,
            send_reward_esc=lambda check: None,
            hotel_scroll=lambda check, n, verify: n,
            click_client=lambda label, point, check: None,
            activity_keys=lambda *a, **kw: None,
            hotel_turn=lambda d, check: 'turned',
            hotel_turn_step=lambda step, check: (scan_count.__setitem__(0, scan_count[0] + 1) or 'turned'),
            hotel_pitch=lambda dy, check: (pitch_calls.append(dy) or 'pitched'),
        )
        patches = [
            patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
            patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
            patch.object(hotel, 'check_key_runtime'),
            patch.object(hotel.battle_mode, 'available', return_value=True),
            patch.object(hotel.battle_mode, 'ensure_simple'),
            patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
            patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
            patch.object(hotel.hotel_entry, 'room_start', return_value=False),
            patch.object(hotel.hotel_cards, 'cards_action', return_value=None),
            patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: f[1:]),
            patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f[0] == 'seen'),
            patch.object(hotel.hotel_door, 'door_action', return_value=None),
            patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: '非免费，停止' if f[0] == 'paid' else None),
            patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'})),
        ]
        for p in patches:
            p.start()
        try:
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        finally:
            for p in reversed(patches):
                p.stop()
        self.assertEqual(pitch_calls, [-300, 300])
        self.assertEqual(scan_count[0], hotel.MAX_SCANS)

    def test_resume_room_clicks_once_and_authorizes_midrun_room(self):
        msg, actions = self.simulate(
            [scene('resume')]*4 + [scene('door', (5, 12), 'IV'), scene('paid')],
            config={'旅馆难度': '最高'},
        )
        self.assertEqual(actions.count('hotel_续订客房难度IV'), 1)
        self.assertIn('w', actions)
        self.assertIn('停止', msg)

        msg, actions = self.simulate(
            [scene('resume')]*10 + [scene('lobby')]*3,
            config={'旅馆难度': '最高'},
        )
        self.assertEqual(actions, ['hotel_续订客房难度IV'])
        self.assertIn('未重复提交', msg)

    def test_center_lost_lock_and_ambiguous_lock_relock_without_deadlock(self):
        # (a) 画面中线失联锁定 (x=912, visible=0) 在 4 次 miss 后重置并开始扫视
        tracks_a = []
        scans_a = []

        def dir_a(frame, *args, track=None, **kwargs):
            if track is not None:
                tracks_a.append(track)
            if frame[0] == 'seen':
                if track is not None and len({id(t) for t in tracks_a}) == 1:
                    track.kind, track.x, track.y = '事件门', 912, 233
                    track.door_counts = (0, 0)
                    track.other_counts = (0, 0)
                    track.door_stage = '原锁定门未被识别'
                elif track is not None:
                    track.door_counts = (0, 0)
                    track.other_counts = (0, 0)
                return None
            if frame[0] == 'door':
                if track is not None:
                    track.kind, track.x, track.y = '战斗门', 900, 220
                    track.door_counts = (1, 0)
                    track.other_counts = (0, 0)
                return ('靠近战斗门', 'w')
            return None

        frames_a = [scene('seen', (2, 12), 'I')] * 10 + [scene('door', (2, 12), 'I')] * 3 + [scene('paid')] * 2
        it_a = iter(frames_a)
        now = [0.0]
        win = SimpleNamespace(hwnd=1)
        task_a = SimpleNamespace(
            config={},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=lambda: next(it_a, scene('paid')),
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=Mock(),
        )
        native_a = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda l, p, g: None,
            activity_keys=lambda k, s, g, release_when=None: None,
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: (scans_a.append(step) or 'turned'),
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.battle_mode, 'available', return_value=True),
              patch.object(hotel.battle_mode, 'ensure_simple'),
              patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
              patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
              patch.object(hotel.hotel_entry, 'room_start', return_value=False),
              patch.object(hotel.hotel_cards, 'cards_action', return_value=None),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: f[1:]),
              patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f[0] in ('seen', 'door')),
              patch.object(hotel.hotel_door, 'door_action', side_effect=dir_a),
              patch.object(hotel.hotel_door.DoorTrack, 'follow', side_effect=dir_a),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: '非免费，停止' if f[0] == 'paid' else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task_a, native_a, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertGreaterEqual(len({id(t) for t in tracks_a}), 2)
        self.assertTrue(scans_a)

        # (b) 门标不唯一 / 只看到其他门 交替出现 (visible=1) 仍会在第 4 次 miss 后重锁并推进
        tracks_b = []
        stages_b = iter(['门标不唯一', '只看到其他门，原锁定门不在局部', '门标不唯一', '原锁定门未被识别'])

        def dir_b(frame, *args, track=None, **kwargs):
            if track is not None:
                tracks_b.append(track)
            if frame[0] == 'seen':
                if track is not None:
                    track.kind, track.x, track.y = '补给门', 976, 421
                    track.door_counts = (0, 1)
                    track.other_counts = (0, 0)
                    track.door_stage = next(stages_b, '门标不唯一')
                return None
            if frame[0] == 'door':
                if track is not None:
                    track.kind, track.x, track.y = '补给门', 950, 320
                    track.door_counts = (0, 1)
                    track.other_counts = (0, 0)
                return ('靠近补给门', 'w')
            return None

        with patch.object(self, 'direction', side_effect=dir_b):
            msg, actions = self.simulate(
                [scene('seen', (3, 12), 'I')] * 6 + [scene('door', (3, 12), 'I')] * 3 + [scene('paid')] * 2,
                count=1, enable_step_turn=True,
            )
        self.assertEqual(actions, ['w'])
        self.assertEqual(len({id(t) for t in tracks_b}), 2)
        self.assertIn('非免费', msg)

    def test_extreme_y_door_triggers_pitch_adjustment_then_walks(self):
        for y_val, expected_dy in ((3, -220), (476, 220)):
            with self.subTest(y=y_val):
                pitches = []
                walked = []
                def direction(frame, *args, track=None, **kwargs):
                    if frame[0] == 'extreme' and track is not None:
                        track.kind, track.x, track.y = '战斗门', 930, y_val
                        track.door_counts = (1, 0)
                        track.other_counts = (0, 0)
                        return ('靠近战斗门', 'w')
                    if frame[0] == 'normal' and track is not None:
                        track.kind, track.x, track.y = '战斗门', 930, 220
                        track.door_counts = (1, 0)
                        track.other_counts = (0, 0)
                        return ('靠近战斗门', 'w')
                    return None
                frames = [scene('extreme', (2, 12), 'I')] * 4 + [scene('normal', (2, 12), 'I')] * 4 + [scene('paid')] * 2
                it = iter(frames)
                now = [0.0]
                win = SimpleNamespace(hwnd=1)
                task = SimpleNamespace(
                    config={},
                    executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
                    next_frame=lambda: next(it, scene('paid')),
                    sleep=lambda n: now.__setitem__(0, now[0] + n),
                    check_exit_policy=lambda: None,
                    info_set=Mock(),
                )
                native = SimpleNamespace(
                    target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
                    send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
                    click_client=lambda l, p, g: None,
                    activity_keys=lambda k, s, g, release_when=None: walked.append(k[0]),
                    hotel_turn=lambda d, g: 'turned',
                    hotel_turn_step=lambda step, g: 'turned',
                    hotel_pitch=lambda dy, g: (pitches.append(dy) or 'pitched'),
                )
                with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
                      patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
                      patch.object(hotel, 'check_key_runtime'),
                      patch.object(hotel.battle_mode, 'available', return_value=True),
                      patch.object(hotel.battle_mode, 'ensure_simple'),
                      patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
                      patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
                      patch.object(hotel.hotel_entry, 'room_start', return_value=False),
                      patch.object(hotel.hotel_cards, 'cards_action', return_value=None),
                      patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: f[1:]),
                      patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f[0] in ('extreme', 'normal')),
                      patch.object(hotel.hotel_door, 'door_action', side_effect=direction),
                      patch.object(hotel.hotel_door.DoorTrack, 'follow', side_effect=lambda f, **kw: ('靠近战斗门', 'w') if f[0] == 'normal' else None),
                      patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: '非免费，停止' if f[0] == 'paid' else None),
                      patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
                    msg = hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
                self.assertEqual(pitches, [expected_dy])
                self.assertEqual(walked, ['w'])
                self.assertIn('非免费', msg)

    def test_window_temporarily_blocked_recovers_without_aborting_hotel(self):
        from src.daily_flow.window_retry import WindowTemporarilyBlocked

        def run_case(fail_count):
            attempts = [0]
            walked = []
            def step_turn(step, g):
                attempts[0] += 1
                if attempts[0] <= fail_count:
                    raise WindowTemporarilyBlocked('鼠标所在位置被其他窗口遮挡，等待恢复。')
                return 'turned'
            def direction(frame, *args, track=None, **kwargs):
                if frame[0] == 'turn':
                    if track is not None:
                        track.kind, track.x, track.y = '战斗门', 1200, 220
                    return ('对准战斗门', 'right')
                if frame[0] == 'door':
                    if track is not None:
                        track.kind, track.x, track.y = '战斗门', 900, 220
                    return ('靠近战斗门', 'w')
                return None
            frames = [scene('turn', (2, 12), 'I')] * 30 + [scene('door', (2, 12), 'I')] * 4 + [scene('paid')] * 2
            it = iter(frames)
            now = [0.0]
            win = SimpleNamespace(hwnd=1)
            task = SimpleNamespace(
                config={},
                executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
                next_frame=lambda: next(it, scene('paid')),
                sleep=lambda n: now.__setitem__(0, now[0] + n),
                check_exit_policy=lambda: None,
                info_set=Mock(),
            )
            native = SimpleNamespace(
                target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
                send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
                click_client=lambda l, p, g: None,
                activity_keys=lambda k, s, g, release_when=None: walked.append(k[0]),
                hotel_turn=lambda d, g: 'turned',
                hotel_turn_step=step_turn,
            )
            with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
                  patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
                  patch.object(hotel, 'check_key_runtime'),
                  patch.object(hotel.battle_mode, 'available', return_value=True),
                  patch.object(hotel.battle_mode, 'ensure_simple'),
                  patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
                  patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
                  patch.object(hotel.hotel_entry, 'room_start', return_value=False),
                  patch.object(hotel.hotel_cards, 'cards_action', return_value=None),
                  patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: f[1:]),
                  patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f[0] in ('turn', 'door')),
                  patch.object(hotel.hotel_door, 'door_action', side_effect=direction),
                  patch.object(hotel.hotel_door.DoorTrack, 'follow', side_effect=direction),
                  patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: '非免费，停止' if f[0] == 'paid' else None),
                  patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
                return hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None)), walked, attempts[0]

        msg, walked, attempts = run_case(2)
        self.assertGreaterEqual(attempts, 3)
        self.assertIn('非免费', msg)
        with self.assertRaises(WindowTemporarilyBlocked):
            run_case(6)

    def test_generic_phone_dialogue_retries_and_dismisses_non_card_event_overlay(self):
        special = hotel.hotel_special
        now = [0.0]
        def fake_dialogue(frame, *args):
            if frame[0] == 'line':
                return '电话对白·继续·神秘来电响起', (960, 1004)
            return None
        def fake_overlay(frame, *args, **kw):
            return special.EVENT_CONTINUE if frame[0] == 'overlay' else None
        frames = (
            [scene('phone', (4, 12), 'I')] * 6 +
            [scene('line')] * 22 +
            [scene('overlay')] * 8 +
            [scene('paid')] * 2
        )
        it = iter(frames)
        win = SimpleNamespace(hwnd=1)
        actions = []
        task = SimpleNamespace(
            config={},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=lambda: next(it, scene('paid')),
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=Mock(),
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda l, p, g: (g() or actions.append(l)),
            activity_keys=lambda k, s, g, release_when=None: (g() or actions.append(k[0])),
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.battle_mode, 'available', return_value=True),
              patch.object(hotel.battle_mode, 'ensure_simple'),
              patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
              patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
              patch.object(hotel.hotel_entry, 'room_start', return_value=False),
              patch.object(hotel.hotel_cards, 'cards_action', return_value=None),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: f[1:]),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=False),
              patch.object(hotel.hotel_door, 'door_action', return_value=None),
              patch.object(special, 'event_target', side_effect=lambda f, t: ('电话开启随机事件', 'f') if f[0] == 'phone' else None),
              patch.object(special, 'phone_dialogue', side_effect=fake_dialogue),
              patch.object(special, 'event_continue', side_effect=fake_overlay),
              patch.object(special, 'stop_reason', side_effect=lambda f, *a: '非免费，停止' if f[0] == 'paid' else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        # 同句对白可重试推进，且无选卡事件后仍能关闭增益遮罩。
        self.assertGreaterEqual(actions.count('hotel_电话对白·继续·神秘来电响起'), 2)
        self.assertIn('hotel_关闭事件增益展示', actions)

    def test_scan_uses_non_mutating_probe_and_retries_pitch_on_edge_retry(self):
        frames = [scene('seen', (1, 8), 'I')] * 6 + [scene('flash', (1, 8), 'I')] + [scene('paid')] * 2
        index = [0]
        now = [0.0]
        seen_tracks = []
        pitch_results = iter(['edge_retry', 'pitched'])
        pitch_calls = []
        scans = [0]

        def next_frame():
            f = frames[min(index[0], len(frames) - 1)]
            index[0] += 1
            return f

        def door_action(frame, *args, track=None, **kwargs):
            seen_tracks.append(track)
            if frame[0] == 'flash' and track is not None:
                track.kind, track.x, track.y = '补给门', 1200, 260
                track.door_counts = (0, 1)
                return ('靠近补给门', 'w')
            return None

        task = SimpleNamespace(
            config={},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=SimpleNamespace(hwnd=1))),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
        )
        def do_step(step, check):
            scans[0] += 1
            return 'turned'
        def do_pitch(dy, check):
            pitch_calls.append(dy)
            return next(pitch_results, 'pitched')
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=task.executor.method.hwnd_window,
            check=lambda: None, send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda l, p, g: None, activity_keys=lambda *a, **kw: None,
            hotel_turn=lambda d, g: 'turned', hotel_turn_step=do_step, hotel_pitch=do_pitch,
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.battle_mode, 'available', return_value=True),
              patch.object(hotel.battle_mode, 'ensure_simple'),
              patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
              patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
              patch.object(hotel.hotel_entry, 'room_start', return_value=False),
              patch.object(hotel.hotel_cards, 'cards_action', return_value=None),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: f[1:]),
              patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f[0] in ('seen', 'flash')),
              patch.object(hotel.hotel_door, 'door_action', side_effect=door_action),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: '非免费，停止' if f[0] == 'paid' else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        # 扫视期间的 'flash' 必须使用独立 probe_track，不得污染外层原始 track。
        self.assertGreaterEqual(len({id(t) for t in seen_tracks}), 2)
        self.assertIsNone(seen_tracks[0].kind)

        # 'edge_retry' 应在下一次扫视时补做俯仰调整。
        frames2 = [scene('seen', (1, 8), 'I')] * 60 + [scene('paid')] * 2
        index2 = [0]
        pitch_calls.clear()
        pitch_results = iter(['edge_retry', 'pitched', 'pitched'])
        def next_frame2():
            f = frames2[min(index2[0], len(frames2) - 1)]
            index2[0] += 1
            return f
        task2 = SimpleNamespace(
            config={},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=task.executor.method.hwnd_window)),
            next_frame=next_frame2,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.battle_mode, 'available', return_value=True),
              patch.object(hotel.battle_mode, 'ensure_simple'),
              patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
              patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
              patch.object(hotel.hotel_entry, 'room_start', return_value=False),
              patch.object(hotel.hotel_cards, 'cards_action', return_value=None),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: f[1:]),
              patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f[0] == 'seen'),
              patch.object(hotel.hotel_door, 'door_action', return_value=None),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: '非免费，停止' if f[0] == 'paid' else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task2, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(pitch_calls, [-300, -300, 300])

    def test_occluded_hint_triggers_lateral_reposition_and_locks_revealed_door(self):
        def direction(frame, *args, track=None, **kwargs):
            if frame[0] == 'occluded':
                if track is not None:
                    track.occluded_hint = 'd'
                    track.door_stage = '疑似奖励/困难门遮挡普通门，待侧移错位'
                return None
            if frame[0] == 'revealed':
                if track is not None:
                    track.kind, track.x, track.y = '战斗门', 1105, 323
                    track.door_counts = (1, 0)
                    track.occluded_hint = None
                    track.door_stage = '首次锁定门标'
                return ('对准战斗门', 'right_small')
            return None

        frames = (
            [scene('occluded', (5, 12), 'IV')] * 6
            + [scene('revealed', (5, 12), 'IV')] * 4
            + [scene('paid')] * 2
        )
        it = iter(frames)
        now = [0.0]
        actions = []
        win = SimpleNamespace(hwnd=1)
        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=lambda: next(it, scene('paid')),
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=Mock(),
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda l, p, g: None,
            activity_keys=lambda k, s, g, release_when=None: (g() or actions.append((k[0], s))),
            hotel_turn=lambda d, g: (actions.append(d) or 'turned'),
            hotel_turn_step=lambda step, g: (actions.append(('step', step)) or 'turned'),
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.battle_mode, 'available', return_value=True),
              patch.object(hotel.battle_mode, 'ensure_simple'),
              patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
              patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
              patch.object(hotel.hotel_entry, 'room_start', return_value=False),
              patch.object(hotel.hotel_cards, 'cards_action', return_value=None),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: f[1:]),
              patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f[0] in ('occluded', 'revealed')),
              patch.object(hotel.hotel_door, 'door_action', side_effect=direction),
              patch.object(hotel.hotel_door.DoorTrack, 'follow', side_effect=direction),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: '非免费，停止' if f[0] == 'paid' else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            msg = hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(actions[0][0], 'd')
        self.assertFalse(any(isinstance(a, tuple) and a[0] == 'step' and a[1] == hotel.SCAN_MAX_STEP for a in actions))
        self.assertTrue(any(isinstance(a, tuple) and a[0] == 'step' and a[1] > 0 for a in actions))
        self.assertIn('非免费', msg)

        # 同方向连续侧移 2 次后仍被遮挡，第 3 次应自动反向改为 'a'
        frames2 = [scene('occluded', (5, 12), 'IV')] * 26 + [scene('paid')] * 2
        it2 = iter(frames2)
        strafes = []
        task2 = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=lambda: next(it2, scene('paid')),
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=Mock(),
        )
        native2 = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda l, p, g: None,
            activity_keys=lambda k, s, g, release_when=None: (g() or strafes.append((k[0], s))),
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.battle_mode, 'available', return_value=True),
              patch.object(hotel.battle_mode, 'ensure_simple'),
              patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
              patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
              patch.object(hotel.hotel_entry, 'room_start', return_value=False),
              patch.object(hotel.hotel_cards, 'cards_action', return_value=None),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: f[1:]),
              patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f[0] == 'occluded'),
              patch.object(hotel.hotel_door, 'door_action', side_effect=direction),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: '非免费，停止' if f[0] == 'paid' else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task2, native2, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertGreaterEqual(len(strafes), 3)
        self.assertEqual([k for k, _ in strafes[:3]], ['d', 'd', 'a'])

    def test_scan_repositions_laterally_at_scan_8_and_16(self):
        frames = [scene('seen', (1, 8), 'I')] * 60 + [scene('paid')] * 4
        index = [0]
        now = [0.0]
        pitch_calls = []
        strafe_events = []
        scan_count = [0]

        def next_frame():
            f = frames[min(index[0], len(frames) - 1)]
            index[0] += 1
            return f

        win = SimpleNamespace(hwnd=1)
        task = SimpleNamespace(
            config={},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda check: None,
            hotel_scroll=lambda check, n, verify: n,
            click_client=lambda label, point, check: None,
            activity_keys=lambda k, s, g, release_when=None: strafe_events.append((scan_count[0], k[0], s)),
            hotel_turn=lambda d, check: 'turned',
            hotel_turn_step=lambda step, check: (scan_count.__setitem__(0, scan_count[0] + 1) or 'turned'),
            hotel_pitch=lambda dy, check: (pitch_calls.append(dy) or 'pitched'),
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.battle_mode, 'available', return_value=True),
              patch.object(hotel.battle_mode, 'ensure_simple'),
              patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
              patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
              patch.object(hotel.hotel_entry, 'room_start', return_value=False),
              patch.object(hotel.hotel_cards, 'cards_action', return_value=None),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: f[1:]),
              patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f[0] == 'seen'),
              patch.object(hotel.hotel_door, 'door_action', return_value=None),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: '非免费，停止' if f[0] == 'paid' else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(pitch_calls, [-300, 300])
        self.assertEqual(strafe_events, [(8, 'd', 1.5), (16, 'd', 2.0), (24, 'w', 1.8)])
        self.assertEqual(scan_count[0], hotel.MAX_SCANS)

    def test_pending_card_retries_by_click_and_times_out_at_30s(self):
        import numpy as np
        real_like = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        now = [0.0]
        events = []
        clicked_reselect = [False]
        win = SimpleNamespace(hwnd=1)

        def fake_cards(frame, task, *, selected_x=None, pending_kind=None, **kw):
            if selected_x is None:
                return ('选择礼宾卡', (960, 512))
            if clicked_reselect[0]:
                return ('确认礼宾卡', hotel.hotel_special.CHOICE_CONFIRM)
            return None

        def do_click(label, point, check):
            check()
            events.append(('click', label, point))
            if label == 'hotel_重选礼宾卡':
                clicked_reselect[0] = True

        def do_keys(keys, secs, guard, release_when=None):
            guard()
            events.append(('key', keys[0]))

        state = [0]
        def next_frame():
            state[0] += 1
            return real_like

        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + (1.0 if state[0] > 4 and not clicked_reselect[0] else n)),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=do_click, activity_keys=do_keys,
            hotel_turn=lambda d, g: 'turned', hotel_turn_step=lambda s, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.battle_mode, 'available', return_value=True),
              patch.object(hotel.battle_mode, 'ensure_simple'),
              patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
              patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
              patch.object(hotel.hotel_entry, 'room_start', return_value=False),
              patch.object(hotel.hotel_cards, 'cards_action', side_effect=fake_cards),
              patch.object(hotel.hotel_cards, 'group_names', return_value=None),
              patch.object(hotel.hotel_special, 'choice_button', return_value='确认'),
              patch.object(hotel.hotel_special, 'card_gain_dismiss', return_value=None),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: '非免费，停止' if ('key', 'f') in events else None),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: ((5, 12), 'IV') if state[0] <= 2 else (None, None)),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=False),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(events, [('key', '2'), ('click', 'hotel_重选礼宾卡', (960, 512)), ('key', 'f')])

        # 始终未高亮时最多重选 2 次，并在 30s 超时停止（而非 150s）。
        now[0] = 0.0
        state[0] = 0
        events.clear()
        clicked_reselect[0] = False
        task2 = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + (1.0 if state[0] > 4 else n)),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native2 = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda label, point, check: (check() or events.append(('click', label, point))),
            activity_keys=do_keys,
            hotel_turn=lambda d, g: 'turned', hotel_turn_step=lambda s, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.battle_mode, 'available', return_value=True),
              patch.object(hotel.battle_mode, 'ensure_simple'),
              patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
              patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
              patch.object(hotel.hotel_entry, 'room_start', return_value=False),
              patch.object(hotel.hotel_cards, 'cards_action', side_effect=fake_cards),
              patch.object(hotel.hotel_cards, 'group_names', return_value=None),
              patch.object(hotel.hotel_special, 'choice_button', return_value='确认'),
              patch.object(hotel.hotel_special, 'card_gain_dismiss', return_value=None),
              patch.object(hotel.hotel_special, 'stop_reason', return_value=None),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: ((5, 12), 'IV') if state[0] <= 2 else (None, None)),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=False),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            msg = hotel.run_hotel(task2, native2, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual([e for e in events if e[0] == 'click'], [
            ('click', 'hotel_重选礼宾卡', (960, 512)),
            ('click', 'hotel_重选礼宾卡', (960, 512)),
        ])
        self.assertNotIn(('key', 'f'), events)
        self.assertLess(now[0], 45.0)
        self.assertIn('未确认旅馆下一步', msg)

    def test_incentive_modal_claims_once_only_when_opted_in(self):
        import numpy as np
        real_like = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        real_like[733:789, 818:1119] = (170, 215, 235)
        now = [0.0]
        clicks = []
        win = SimpleNamespace(hwnd=1)
        task = SimpleNamespace(
            config={hotel.hotel_special.CFG_CLAIM_REWARD: True, hotel.hotel_special.CFG_REWARD_MODE: '单倍'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=lambda: real_like,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda label, point, check: (check() or clicks.append((label, point))),
            activity_keys=lambda *a, **kw: None,
            hotel_turn=lambda d, g: 'turned', hotel_turn_step=lambda s, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_entry, 'entry_action', return_value=None),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=(None, None)),
              patch.object(hotel.hotel_special, 'summary_exit', return_value=None),
              patch.object(hotel.hotel_special, 'card_gain_dismiss', return_value=None),
              patch.object(hotel.hotel_special, 'stop_reason', return_value=hotel.hotel_special.MODALS['住宿激励']),
              patch.object(hotel.hotel_special, 'reward_modal_action', return_value=hotel.hotel_special.REWARD_CLAIM_SINGLE),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            msg = hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        # 单次保护：即使弹窗仍留在屏幕上，也绝不第二次点击领取。
        self.assertEqual(clicks, [('hotel_领取住宿激励·单倍', hotel.hotel_special.REWARD_SINGLE_BTN)])
        self.assertIn('60/120', msg)

    def test_post_checkout_dismisses_reward_overlay_before_summary_exit(self):
        import numpy as np
        f_room = np.full((1080, 1920, 3), 20, dtype=np.uint8)
        f_prompt = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        f_gain = np.full((1080, 1920, 3), 50, dtype=np.uint8)
        f_summary = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        seq = [f_room, f_room, f_prompt, f_prompt, f_prompt, f_gain, f_gain, f_gain, f_summary, f_summary, f_summary]
        idx = [0]
        now = [0.0]
        actions = []
        win = SimpleNamespace(hwnd=1)
        def next_frame():
            cur = seq[min(idx[0], len(seq) - 1)]
            idx[0] += 1
            return cur
        def evidence(frame, *a):
            if frame is f_room or frame is f_prompt:
                return (12, 12), 'IV'
            return None, None
        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda label, point, check: (check() or actions.append((label, point))),
            activity_keys=lambda keys, secs, guard, release_when=None: (guard() or actions.append(('key', keys[0]))),
            hotel_turn=lambda d, g: 'turned', hotel_turn_step=lambda s, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=evidence),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=False),
              patch.object(hotel.hotel_special, 'stop_reason', return_value=None),
              patch.object(hotel.hotel_special, 'checkout_action', side_effect=lambda f, *a, **kw: ('退房离店', 'f') if f is f_prompt else None),
              patch.object(hotel.hotel_special, 'card_gain_dismiss', side_effect=lambda f, *a: hotel.hotel_special.CARD_GAIN_DISMISS if f is f_gain else None),
              patch.object(hotel.hotel_special, 'summary_exit', side_effect=lambda f, *a: hotel.hotel_special.SUMMARY_EXIT if f is f_summary else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            msg = hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(actions, [
            ('key', 'f'),
            ('hotel_关闭获得卡牌展示', hotel.hotel_special.CARD_GAIN_DISMISS[1]),
            ('hotel_退出退房结算', hotel.hotel_special.SUMMARY_EXIT[1]),
        ])
        self.assertIn('退出', msg)

    def test_scan_continues_when_prompt_temporarily_occluded_mid_room(self):
        import numpy as np
        f_seen = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        f_occ = np.full((1080, 1920, 3), 35, dtype=np.uint8)
        seq = [f_seen] * 4 + [f_occ] * 10
        idx = [0]
        now = [0.0]
        scans = []
        win = SimpleNamespace(hwnd=1)
        def next_frame():
            cur = seq[min(idx[0], len(seq) - 1)]
            idx[0] += 1
            return cur
        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda *a: None, activity_keys=lambda *a, **kw: None,
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: (scans.append(step) or 'turned'),
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=((4, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f is f_seen),
              patch.object(hotel.hotel_door, 'door_action', return_value=None),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'stop' if len(scans) >= 2 else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        # 提示被遮挡后仍继续扫视，而不是因 door_misses 清零卡死 150s。
        self.assertGreaterEqual(len(scans), 2)

    def test_scan_limit_stops_promptly_instead_of_hanging_silently(self):
        import numpy as np
        f_seen = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        now = [0.0]
        scans = []
        win = SimpleNamespace(hwnd=1)
        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=lambda: f_seen,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda *a: None, activity_keys=lambda *a, **kw: None,
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: (scans.append(step) or 'turned'),
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=((9, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=True),
              patch.object(hotel.hotel_door, 'door_action', return_value=None),
              patch.object(hotel.hotel_special, 'stop_reason', return_value=None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            msg = hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(len(scans), hotel.MAX_SCANS)
        self.assertIn('扫视寻找门已达上限', msg)
        self.assertLess(now[0], 30.0)

    def test_reforge_and_card_gain_run_after_door_walked_when_room_unreadable(self):
        import numpy as np
        f_room = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        f_reforge = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        f_gain = np.full((1080, 1920, 3), 55, dtype=np.uint8)
        seq = [f_room] * 5 + [f_reforge] * 4 + [f_gain] * 4 + [f_room] * 2
        idx = [0]
        now = [0.0]
        events = []
        win = SimpleNamespace(hwnd=1)

        def next_frame():
            cur = seq[min(idx[0], len(seq) - 1)]
            idx[0] += 1
            return cur

        def fake_evidence(f, *a):
            return ((10, 12), 'IV') if f is f_room else (None, None)

        def fake_door(f, *a, track=None, **kw):
            if f is f_room:
                if track is not None:
                    track.kind, track.x, track.y = '战斗门', 960, 420
                return ('靠近战斗门', 'w')
            return None

        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda label, point, guard: (guard() or events.append(('click', label, point))),
            activity_keys=lambda keys, secs, guard, release_when=None: (guard() or events.append(('key', keys[0]))),
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel, '_walk', return_value='门标离开'),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=fake_evidence),
              patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f is f_room),
              patch.object(hotel.hotel_door, 'door_action', side_effect=fake_door),
              patch.object(hotel.hotel_door.DoorTrack, 'follow', side_effect=lambda f, *a, **kw: ('靠近战斗门', 'w') if f is f_room else None),
              patch.object(hotel.hotel_special, 'reforge_confirm', side_effect=lambda f, *a: hotel.hotel_special.REFORGE_CONFIRM if f is f_reforge else None),
              patch.object(hotel.hotel_special, 'card_gain_dismiss', side_effect=lambda f, *a: hotel.hotel_special.CARD_GAIN_DISMISS if f is f_gain else None),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if idx[0] >= len(seq) else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertIn(('key', 'f'), events)
        self.assertIn(('click', 'hotel_关闭获得卡牌展示', hotel.hotel_special.CARD_GAIN_DISMISS[1]), events)

    def test_checkout_resumes_scan_after_tracked_marker_disappears(self):
        import numpy as np
        f_seen = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        f_lost = np.full((1080, 1920, 3), 35, dtype=np.uint8)
        f_found = np.full((1080, 1920, 3), 45, dtype=np.uint8)
        # 先看到蓝门触发 checkout_left (checkout_steps=1)，随后丢失标记 -> 需重回 checkout_scan
        seq = [f_seen] * 6 + [f_lost] * 14
        idx = [0]
        now = [0.0]
        turns = []
        win = SimpleNamespace(hwnd=1)

        def next_frame():
            if any(t == -500 for t in turns):
                return f_found
            cur = seq[min(idx[0], len(seq) - 1)]
            idx[0] += 1
            return cur

        def fake_checkout(f, *a, tracked=False, want_reward=False):
            if f is f_seen:
                return ('对准退房离店', 'checkout_left')
            if f is f_lost:
                return None if tracked else ('寻找退房离店', 'checkout_scan')
            if f is f_found:
                return ('退房离店', 'f')
            return None

        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        pressed = []
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda *a: None,
            activity_keys=lambda keys, secs, guard, release_when=None: (guard() or pressed.append(keys[0])),
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: (turns.append(step) or 'turned'),
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=((12, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=False),
              patch.object(hotel.hotel_door, 'door_action', return_value=None),
              patch.object(hotel.hotel_special, 'checkout_action', side_effect=fake_checkout),
              patch.object(hotel.hotel_special, 'checkout_prompt', return_value=True),
              patch.object(hotel.hotel_special, 'checkout_marker', side_effect=lambda f: (700, 480, 50) if f is f_seen else None),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if pressed else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertIn(-500, turns)
        self.assertTrue(all(abs(t) <= 500 for t in turns))
        self.assertEqual(pressed, ['f'])

    def test_card_gain_dismiss_runs_while_provisional_after_combat(self):
        import numpy as np
        f_room = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        f_combat = np.full((1080, 1920, 3), 35, dtype=np.uint8)
        f_gain = np.full((1080, 1920, 3), 50, dtype=np.uint8)
        seq = [f_room] * 5 + [f_combat] * 3 + [f_gain] * 5
        idx = [0]
        now = [0.0]
        clicks = []
        win = SimpleNamespace(hwnd=1)

        def next_frame():
            cur = seq[min(idx[0], len(seq) - 1)]
            idx[0] += 1
            return cur

        def fake_door(f, *a, track=None, **kw):
            if f is f_room:
                if track is not None:
                    track.kind, track.x, track.y = '战斗门', 960, 420
                return ('靠近战斗门', 'w')
            return None

        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda label, point, guard: (guard() or clicks.append((label, point))),
            activity_keys=lambda *a, **kw: None,
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel, '_walk', return_value='门标离开'),
              patch.object(hotel.battle_mode, 'classify', return_value=('in_combat', None)),
              patch.object(hotel.combat, 'run_combat', return_value='胜利'),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: ((6, 12), 'IV') if f is f_room else (None, None)),
              patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f, *a, **kw: f is f_room),
              patch.object(hotel.hotel_door, 'door_action', side_effect=fake_door),
              patch.object(hotel.hotel_door.DoorTrack, 'follow', side_effect=lambda f, *a, **kw: ('靠近战斗门', 'w') if f is f_room else None),
              patch.object(hotel.hotel_special, 'card_gain_dismiss', side_effect=lambda f, *a: hotel.hotel_special.CARD_GAIN_DISMISS if f is f_gain else None),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if clicks else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'combat' if f is f_combat else 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(clicks, [('hotel_关闭获得卡牌展示', hotel.hotel_special.CARD_GAIN_DISMISS[1])])

    def test_close_locked_portal_follows_through_unverified_close_label(self):
        import numpy as np
        f_door = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        f_conflict = np.full((1080, 1920, 3), 45, dtype=np.uint8)
        now = [0.0]
        fp_calls = []
        win = SimpleNamespace(hwnd=1)

        def fake_door_action(f, *a, track=None, **kw):
            if track is not None:
                track.kind = '事件门'
                track.close_approach = True
                track.portal = (882, 665, 263)
                track.x, track.y = 882, 665
                track.door_counts = (0, 0)
                track.other_counts = (0, 0)
                track.block_search = True
                track.door_stage = '同一门标类型冲突' if f is f_conflict else '候选门标未复核，等待重读'
            return None

        def fake_follow_portal(f, *a, **kw):
            fp_calls.append(f is f_conflict)
            return ('横移对准门洞', 'd')

        # 先验证未复核近门标签仍继续 follow_portal，而不误停在「近门连续丢失」
        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=lambda: f_door,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda *a: None, activity_keys=lambda *a, **kw: None,
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=((2, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=True),
              patch.object(hotel.hotel_door, 'door_action', side_effect=fake_door_action),
              patch.object(hotel.hotel_door.DoorTrack, 'follow_portal', side_effect=fake_follow_portal),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if fp_calls else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(fp_calls, [False])

        # 类型冲突时绝不放行 follow_portal
        fp_calls.clear()
        ticks = [0]
        task2 = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=lambda: (ticks.__setitem__(0, ticks[0] + 1) or f_conflict),
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=((2, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=True),
              patch.object(hotel.hotel_door, 'door_action', side_effect=fake_door_action),
              patch.object(hotel.hotel_door.DoorTrack, 'follow_portal', side_effect=fake_follow_portal),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if ticks[0] >= 5 else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task2, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(fp_calls, [])

    def test_checkout_allows_more_than_14_steps_across_wide_boss_room(self):
        import numpy as np
        f_walk = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        walks = []
        now = [0.0]
        win = SimpleNamespace(hwnd=1)

        def fake_checkout(f, *a, tracked=False, want_reward=False):
            if len(walks) >= 16:
                return ('退房离店', 'f')
            return ('靠近退房离店', 'checkout_walk')

        pressed = []
        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=lambda: f_walk,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda *a: None,
            activity_keys=lambda keys, secs, guard, release_when=None: (
                guard() or (walks.append(keys[0]) if keys[0] == 'w' else pressed.append(keys[0]))
            ),
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=((12, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=False),
              patch.object(hotel.hotel_door, 'door_action', return_value=None),
              patch.object(hotel.hotel_special, 'checkout_action', side_effect=fake_checkout),
              patch.object(hotel.hotel_special, 'checkout_marker', return_value=(766, 179, 217)),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if pressed else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(hotel.MAX_CHECKOUT_STEPS, 24)
        self.assertEqual(len(walks), 16)
        self.assertEqual(pressed, ['f'])

    def test_close_approach_follows_portal_when_shifted_label_marks_other_door(self):
        import numpy as np
        f_walk = np.full((1080, 1920, 3), 20, dtype=np.uint8)
        f_one = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        f_two = np.full((1080, 1920, 3), 45, dtype=np.uint8)
        seq = [f_walk] * 5 + [f_one] * 5
        idx = [0]
        now = [0.0]
        fp_calls = []
        win = SimpleNamespace(hwnd=1)

        def next_frame():
            cur = seq[min(idx[0], len(seq) - 1)]
            idx[0] += 1
            return cur

        def fake_door_action(f, *a, track=None, **kw):
            if track is not None:
                track.kind = '精英门'
                track.portal = None
                track.x, track.y = 857, 116
                if f is f_walk:
                    track.close_approach = False
                    track.door_counts = (1, 0)
                    track.other_counts = (0, 0)
                    return ('靠近精英门', 'w')
                track.close_approach = True
                track.door_counts = (2 if f is f_two else 1, 0)
                track.other_counts = (0, 0)
                track.block_search = True
                track.door_stage = '只看到其他门，原锁定门不在局部'
            return None

        def fake_follow_portal(f, *a, **kw):
            fp_calls.append(f is f_two)
            return ('对准近门光幕', 'right_small')

        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda *a: None, activity_keys=lambda *a, **kw: None,
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel, '_walk', return_value='门标偏移'),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=((4, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=True),
              patch.object(hotel.hotel_door, 'door_action', side_effect=fake_door_action),
              patch.object(hotel.hotel_door.DoorTrack, 'follow', return_value=('靠近精英门', 'w')),
              patch.object(hotel.hotel_door.DoorTrack, 'follow_portal', side_effect=fake_follow_portal),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if fp_calls else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(fp_calls, [False])

        # 两扇门同时可见时不放行 follow_portal
        fp_calls.clear()
        ticks = [0]
        task2 = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=lambda: (ticks.__setitem__(0, ticks[0] + 1) or f_two),
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=((4, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=True),
              patch.object(hotel.hotel_door, 'door_action', side_effect=fake_door_action),
              patch.object(hotel.hotel_door.DoorTrack, 'follow_portal', side_effect=fake_follow_portal),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if ticks[0] >= 5 else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task2, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(fp_calls, [])

    def test_close_loss_with_prompt_backs_up_and_relocks_capped_at_2(self):
        import numpy as np
        f_walk = np.full((1080, 1920, 3), 20, dtype=np.uint8)
        f_room = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        seq = [f_walk] * 5 + [f_room] * 60
        idx = [0]
        now = [0.0]
        backs = []
        win = SimpleNamespace(hwnd=1)

        def next_frame():
            cur = seq[min(idx[0], len(seq) - 1)]
            idx[0] += 1
            return cur

        def fake_door_action(f, *a, track=None, **kw):
            if track is not None:
                track.kind = '战斗门'
                track.x, track.y = 748, 33
                if f is f_walk:
                    track.portal = None
                    track.close_approach = False
                    track.door_counts = (1, 0)
                    track.other_counts = (0, 0)
                    return ('靠近战斗门', 'w')
                # 复现 73：portal 仍缓存着旧门洞，但 follow_portal 已返回「近门不再可见」
                track.portal = (1145, 792, 210)
                track.reason = '近门不再可见'
                track.close_approach = True
                track.door_counts = (0, 0)
                track.other_counts = (0, 0)
                track.door_stage = '原锁定门未被识别'
            return None

        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda *a: None,
            activity_keys=lambda keys, secs, guard, release_when=None: (_ for _ in ()).throw(AssertionError(f'不应通过 activity_keys 发送 {keys}')),
            hotel_reverse_step=lambda g: (g() or backs.append('s')),
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel, '_walk', return_value='门标离开'),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=((7, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=True),
              patch.object(hotel.hotel_door, 'door_action', side_effect=fake_door_action),
              patch.object(hotel.hotel_door.DoorTrack, 'follow', return_value=('靠近战斗门', 'w')),
              patch.object(hotel.hotel_door.DoorTrack, 'follow_portal', return_value=None),
              patch.object(hotel.hotel_special, 'stop_reason', return_value=None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            msg = hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(backs, ['s'] * 6)
        self.assertIn('近门连续丢失', msg)

    def test_checkout_scan_continues_through_occluded_hud_and_prompt_flicker(self):
        import numpy as np
        f_scan = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        f_occ = np.full((1080, 1920, 3), 35, dtype=np.uint8)
        f_found = np.full((1080, 1920, 3), 45, dtype=np.uint8)
        seq = [f_scan] * 6 + [f_occ] * 12
        idx = [0]
        now = [0.0]
        turns = []
        pressed = []
        win = SimpleNamespace(hwnd=1)

        def next_frame():
            if len(turns) >= 2:
                return f_found
            cur = seq[min(idx[0], len(seq) - 1)]
            idx[0] += 1
            return cur

        def fake_checkout(f, *a, tracked=False, want_reward=False):
            if f is f_scan:
                return ('寻找退房离店', 'checkout_scan')
            if f is f_found:
                return ('退房离店', 'f')
            return None

        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda *a: None,
            activity_keys=lambda keys, secs, guard, release_when=None: (guard() or pressed.append(keys[0])),
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: (turns.append(step) or 'turned'),
        )
        # 复现 69：扫视中房号被「退房离店」短暂遮挡 (raw=None) 后仍继续扫视直到按 F
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: (None, None) if f is f_occ else ((12, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=False),
              patch.object(hotel.hotel_door, 'door_action', return_value=None),
              patch.object(hotel.hotel_special, 'checkout_action', side_effect=fake_checkout),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if pressed else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertGreaterEqual(len(turns), 2)
        self.assertEqual(pressed, ['f'])

    def test_second_buff_group_not_blocked_when_first_group_has_unknown_catalog_card(self):
        import numpy as np
        f_start = np.full((1080, 1920, 3), 20, dtype=np.uint8)
        f_g1_sel = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        f_g1_cfm = np.full((1080, 1920, 3), 35, dtype=np.uint8)
        f_g2_sel = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        f_g2_cfm = np.full((1080, 1920, 3), 45, dtype=np.uint8)
        # 复现 78：第一组含未知卡导致 group_names 返回 None，但 raw card_names 可读出三张不同牌名
        seq = ([f_start] * 4 + [f_g1_sel] * 3 + [f_g1_cfm] * 3
               + [f_g2_sel] * 3 + [f_g2_cfm] * 5)
        idx = [0]
        now = [0.0]
        keys = []
        win = SimpleNamespace(hwnd=1)

        def next_frame():
            cur = seq[min(idx[0], len(seq) - 1)]
            idx[0] += 1
            return cur

        def fake_cards(f, *a, selected_x=None, **kw):
            if f is f_g1_sel or f is f_g2_sel:
                return ('选择礼宾卡', (960, 512))
            if f is f_g1_cfm or f is f_g2_cfm:
                return ('确认礼宾卡', hotel.hotel_special.CHOICE_CONFIRM)
            return None

        def fake_group_names(f, *a):
            if f is f_g2_sel or f is f_g2_cfm:
                return ('地窖新酒', '锋利的兵刃', '须臾繁华')
            return None

        def fake_card_names(f, *a):
            if f is f_g1_sel or f is f_g1_cfm:
                return ('未知新卡一', '未知新卡二', '未知新卡三')
            return ('地窖新酒', '锋利的兵刃', '须臾繁华')

        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda *a: None,
            activity_keys=lambda ks, secs, guard, release_when=None: (guard() or keys.append(ks[0])),
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: 'turned',
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_entry, 'room_start', side_effect=lambda f, *a: f is f_start),
              patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f, *a: ((5, 12), 'IV') if f is f_start else (None, None)),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=False),
              patch.object(hotel.hotel_door, 'door_action', return_value=None),
              patch.object(hotel.hotel_cards, 'cards_action', side_effect=fake_cards),
              patch.object(hotel.hotel_cards, 'group_names', side_effect=fake_group_names),
              patch.object(hotel.hotel_cards, 'card_names', side_effect=fake_card_names),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if idx[0] >= len(seq) else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(keys, ['f', '2', 'f', '2', 'f'])

    def test_unverified_candidate_resumes_scan_and_caps_at_3(self):
        import numpy as np
        f_unver = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        f_door = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        now = [0.0]
        scans = []
        win = SimpleNamespace(hwnd=1)

        # (1) 复现 80/77：未复核候选门标停留 8 帧后继续扫视，找到真实门标并锁定
        def next_frame1():
            return f_door if scans else f_unver

        def fake_door1(f, *a, track=None, **kw):
            if f is f_unver:
                if track is not None:
                    track.kind = None
                    track.door_counts = (0, 0)
                    track.other_counts = (0, 0)
                    track.block_search = True
                    track.door_stage = '候选门标未复核，等待重读'
                return None
            if track is not None:
                track.kind, track.x, track.y = '战斗门', 960, 360
                track.door_counts = (1, 0)
                track.other_counts = (0, 0)
                track.block_search = False
                track.door_stage = '首次锁定门标'
            return ('靠近战斗门', 'w')

        task1 = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=next_frame1,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda *a: None, activity_keys=lambda *a, **kw: None,
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: (scans.append(step) or 'turned'),
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel, '_walk', return_value='门标离开'),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=((2, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=True),
              patch.object(hotel.hotel_door, 'door_action', side_effect=fake_door1),
              patch.object(hotel.hotel_door.DoorTrack, 'follow', return_value=('靠近战斗门', 'w')),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if (f is f_door and len(scans) >= 1) else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task1, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertGreaterEqual(len(scans), 1)

        # (2) 连续 3 次跳过仍未找到可通行门时停止在「候选门标连续未通过图标核对」
        scans.clear()
        task2 = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=lambda: f_unver,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=((2, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=True),
              patch.object(hotel.hotel_door, 'door_action', side_effect=fake_door1),
              patch.object(hotel.hotel_special, 'stop_reason', return_value=None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            msg = hotel.run_hotel(task2, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertEqual(len(scans), 3)
        self.assertIn('候选门标连续未通过图标核对', msg)

    def test_portal_mode_caps_close_turn_step_at_110(self):
        import numpy as np
        f_room = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        now = [0.0]
        steps = []
        win = SimpleNamespace(hwnd=1)

        def fake_door(f, *a, track=None, **kw):
            if track is not None:
                track.kind = '补给门'
                track.close_approach = True
                track.portal = (680, 94, 246)
                track.x, track.y = 680, 94
                track.door_counts = (0, 0)
                track.other_counts = (0, 0)
                track.door_stage = '同轴门标复核门洞'
            return ('对准近门光幕', 'left_small')

        task = SimpleNamespace(
            config={'旅馆难度': '最高'},
            executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
            next_frame=lambda: f_room,
            sleep=lambda n: now.__setitem__(0, now[0] + n),
            check_exit_policy=lambda: None,
            info_set=lambda *a: None,
            ocr=lambda **kw: [],
        )
        native = SimpleNamespace(
            target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
            send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
            click_client=lambda *a: None, activity_keys=lambda *a, **kw: None,
            hotel_turn=lambda d, g: 'turned',
            hotel_turn_step=lambda step, g: (steps.append(step) or 'turned'),
        )
        with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
              patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
              patch.object(hotel, 'check_key_runtime'),
              patch.object(hotel.hotel_door, 'room_evidence', return_value=((3, 12), 'IV')),
              patch.object(hotel.hotel_door, 'room_prompt', return_value=True),
              patch.object(hotel.hotel_door, 'door_action', side_effect=fake_door),
              patch.object(hotel.hotel_door.DoorTrack, 'follow_portal', return_value=('对准近门光幕', 'left_small')),
              patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if steps else None),
              patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
            hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
        self.assertTrue(steps)
        self.assertTrue(all(abs(s) <= 110 for s in steps))

    def test_locked_portal_waits_for_review_follows_portal_with_single_visible_label(self):
        # 复现 9/12 补给门前 (92_room9_in_doorway_720.png)：
        # 近门等待门洞复核 且 补给门=1、portal=(720,920,420) 或后续 _lit_portal=(720,267,210) 时，
        # 应继续调用 follow_portal；visible==2 时不得放行。
        def run_case(target_portal, count):
            f_walk = ('walk',)
            f_case = ('case',)
            f_stop = ('stop',)
            seq = iter([f_walk, f_walk, f_walk, f_walk, f_case, f_stop])
            now = [0.0]
            calls = []
            win = SimpleNamespace(hwnd=1)

            def fake_door(f, *a, track=None, **kw):
                if track is not None:
                    track.kind = '补给门'
                    track.close_approach = True
                    if f is f_walk:
                        track.portal = (720, 920, 420)
                        track.x, track.y = 720, 920
                        track.door_counts = (0, 1)
                        track.other_counts = (0, 0)
                        track.door_stage = '首次锁定门标'
                        return ('靠近补给门', 'w')
                    track.portal = target_portal
                    track.x, track.y = target_portal[:2]
                    track.door_counts = (0, count)
                    track.other_counts = (0, 0)
                    track.block_search = True
                    track.door_stage = '近门等待门洞复核'
                return None

            task = SimpleNamespace(
                config={'旅馆难度': '最高'},
                executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=win)),
                next_frame=lambda: next(seq, f_stop),
                sleep=lambda n: now.__setitem__(0, now[0] + n),
                check_exit_policy=lambda: None,
                info_set=lambda *a: None,
                ocr=lambda **kw: [],
            )
            native = SimpleNamespace(
                target=1, size=(1920, 1080), hwnd_window=win, check=lambda: None,
                send_reward_esc=lambda g: None, hotel_scroll=lambda g, n, v: 0,
                click_client=lambda *a: None, activity_keys=lambda *a, **kw: None,
                hotel_turn=lambda d, g: 'turned',
                hotel_turn_step=lambda step, g: 'turned',
            )
            with (patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda f, *a, **kw: f)),
                  patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
                  patch.object(hotel, 'check_key_runtime'),
                  patch.object(hotel, '_walk', return_value='门标偏移'),
                  patch.object(hotel.hotel_door, 'room_evidence', return_value=((9, 12), 'IV')),
                  patch.object(hotel.hotel_door, 'room_prompt', return_value=True),
                  patch.object(hotel.hotel_door, 'door_action', side_effect=fake_door),
                  patch.object(hotel.hotel_door.DoorTrack, 'follow', return_value=('靠近补给门', 'w')),
                  patch.object(hotel.hotel_door.DoorTrack, 'follow_portal', side_effect=lambda f, *a, **kw: (calls.append(f[0]) or ('靠近补给门', 'w'))),
                  patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f, *a: 'done' if f is f_stop else None),
                  patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f, *a: {'page': 'unknown'}))):
                hotel.run_hotel(task, native, SimpleNamespace(assert_valid=lambda: None), SimpleNamespace(assert_clear=lambda: None))
            return calls

        self.assertEqual(run_case((720, 920, 420), 1), ['case'])
        self.assertEqual(run_case((720, 267, 210), 1), ['case'])
        self.assertEqual(run_case((720, 920, 420), 2), [])
