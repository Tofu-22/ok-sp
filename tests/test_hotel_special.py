"""旅馆需人工交接的页面；只替换 OCR，不发送键鼠。"""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import numpy as np

from src.daily_flow.modules import hotel_special as special


class HotelSpecialTests(TestCase):
    def setUp(self):
        self.frame = SimpleNamespace(shape=(1080, 1920, 3))
        self.task = SimpleNamespace(ocr=lambda: self.fail('预期通过替身读取'))

    def detect(self, crops):
        with patch.object(special, '_read', side_effect=lambda _f, _t, *r: crops.get(r, ())):
            return special.stop_reason(self.frame, self.task)

    def test_known_pages_only_return_stop_reasons(self):
        for region, word, expected in (
            (special.MODAL_TITLE, '住宿激励', '未领取或放弃'),
            (special.MODAL_TITLE, '客房寻珍', '未提交'),
            (special.BATTLE_TITLE, '战斗失败', '未终止结算或重新挑战'),
            (special.SUMMARY_TITLE, '住宿中止', '不视为通关'),
            (special.ROOM_TITLE, '纪念品选择', '未选择或确认'),
        ):
            extra = {special.REWARD_SUBTITLE_BOX: ('消耗精力获得住宿激励',)} if word == '住宿激励' else {}
            with self.subTest(word=word):
                self.assertIn(expected, self.detect({region: (word,), **extra}))
                self.assertIn(expected, self.detect({region: (word[:2], word[2:]), **extra}))

    def test_shop_requires_title_and_purchase_in_independent_regions(self):
        crops = {special.ROOM_TITLE: ('商店',)}
        self.assertIsNone(self.detect(crops))
        crops[(1580, 965, 1743, 1015)] = ('购买',)
        self.assertIn('未购买', self.detect(crops))

    def test_shop_exit_excludes_dialog_and_ambiguous_price(self):
        crops = {special.ROOM_TITLE: ('补给商店',), special.SHOP_BUY: ('F','购买')}
        self.assertEqual(self.detect(crops), special.SHOP_PAGE)
        self.assertNotEqual(self.detect({**crops, special.MODAL_TITLE:('购买确认',)}), special.SHOP_PAGE)
        self.assertNotEqual(self.detect({**crops, special.SHOP_BUY:('购买','400')}), special.SHOP_PAGE)
        self.assertIn('60/120', self.detect({
            **crops,
            special.MODAL_TITLE: ('住宿激励',),
            special.REWARD_SUBTITLE_BOX: ('消耗精力获得住宿激励',),
        }))

    def test_cost_overlay_wins_over_other_titles(self):
        self.assertIn('60/120', self.detect({
            special.MODAL_TITLE: ('住宿激励',),
            special.REWARD_SUBTITLE_BOX: ('消耗精力获得住宿激励',),
            special.SUMMARY_TITLE: ('住宿中止',),
        }))

    def test_floating_world_incentive_label_does_not_trigger_stop(self):
        # 复现 33_room5_false_incentive_stop.png：世界空间「住宿激励」浮标飘过 MODAL_TITLE，无弹窗副标题。
        self.assertIsNone(self.detect({special.MODAL_TITLE: ('住宿激励',)}))

    def test_unrelated_or_ambiguous_titles_never_report_a_terminal_page(self):
        self.assertIsNone(self.detect({
            special.MODAL_TITLE: ('查看住宿激励',),
            special.BATTLE_TITLE: ('战斗胜利',),
            special.SUMMARY_TITLE: ('住宿中止', '进度'),
            special.ROOM_TITLE: ('随机事件',),
        }))
        self.frame.shape = (720, 1280, 3)
        self.assertIsNone(self.detect({special.MODAL_TITLE: ('住宿激励',)}))


class FreeSouvenirTests(TestCase):
    def setUp(self):
        self.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        self.task = SimpleNamespace(ocr=lambda: self.fail('预期通过替身读取'))
        for x in (516, 965, 1413):
            self.frame[780:800, x-4:x+4] = 230
            self.frame[530:630, x-100:x+100] = 200
        self.labels = {
            special.ROOM_TITLE: ('纪念品选择',),
            (1345, 29, 1479, 87): ('查看纪念品',),
            (1660, 955, 1790, 1019): ('确认',),
        }
        self.enterContext(patch.object(special, '_read',
                                       side_effect=lambda _f, _t, *r: self.labels.get(r, ())))

    def read(self):
        return special.free_souvenir(self.frame, self.task)

    def select(self):
        for x in (338,654):
            self.frame[270:403, x:x+9] = 235
        self.frame[960:1016,1580:1848] = (190,220,240)
        self.frame[976:1000, 1679:1699] = 28
        self.labels[(1660,955,1790,1019)] = ('F','确认')

    def test_event_overlay_needs_dismiss_prompt_or_obtained_title(self):
        self.labels.clear()
        self.assertIsNone(special.event_continue(self.frame,self.task))
        self.labels[825,199,1100,275] = ('已获得',)
        self.assertEqual(special.event_continue(self.frame,self.task),special.EVENT_CONTINUE)
        self.assertIsNone(special.event_continue(self.frame,self.task,hud_visible=True))
        self.labels[560,840,1360,1060] = ('点击空白区域关闭',)
        self.assertEqual(special.event_continue(self.frame,self.task),special.EVENT_CONTINUE)
        for box,value in [(special.MODAL_TITLE,'住宿激励'),(special.CHOICE_LABEL,'F确认'),
                          (special.CHOICE_COST,'60'),(special.SUMMARY_TITLE,'退房离店'),
                          (special.ROOM_TITLE,'纪念品选择')]:
            with patch.dict(self.labels,{box:(value,)}):
                self.assertIsNone(special.event_continue(self.frame,self.task))

    def test_checkout_target_needs_objective_and_rejects_other_f(self):
        read = lambda: special.checkout_action(self.frame,self.task)
        self.assertIsNone(read())
        self.labels[72,287,365,328] = ('交互后结算本局',)
        self.assertEqual(read()[1],'checkout_scan')
        self.assertIsNone(special.checkout_action(self.frame,self.task,tracked=True))
        self.frame[292:436,903:971] = (204,155,120)
        self.assertIsNone(read())
        self.labels[807,122,1067,292] = ('退房离店',)
        self.assertEqual(read()[1],'checkout_walk')
        self.labels[807,122,1067,292] = ('退房离F钩索',)
        self.assertEqual(read()[1],'checkout_walk')
        self.labels[920,540,970,585] = ('F',)
        self.labels[1050,537,1300,590] = ('领取',)
        self.assertIsNone(read())
        self.labels[1050,537,1300,590] = ('退房离店',)
        self.assertIsNone(read())
        self.labels[870,505,1310,610] = ('F','退房离店')
        self.assertEqual(read(),('退房离店','f'))

    def test_checkout_complete_counter_and_exit_pair(self):
        self.labels.update({special.SUMMARY_TITLE:('退房离店',),
                            (962,79,1060,131):('8/8',),(730,952,861,1026):('退出',),
                            (1050,952,1220,1026):('重新挑战',)})
        read = lambda: special.summary_exit(self.frame,self.task,(8,8))
        self.assertEqual(read(),('退出退房结算',(716,989)))
        for key,word in ((special.MODAL_TITLE,'住宿激励'),((962,79,1060,131),'7/8'),
                         ((730,952,861,1026),'领取'),((1050,952,1220,1026),'退出')):
            with patch.dict(self.labels,{key:(word,)}):
                self.assertIsNone(read())

    def test_phone_alignment_switches_to_strafe_and_rejects_multiple_icons(self):
        self.labels[72,287,365,328] = ('与目标交互后进行随机事件',)
        for x,w,expected in ((1022,31,'phone_right'),(810,31,'event_step'),(950,45,'phone_d'),
                             (540,45,'phone_a'),(450,31,'phone_left')):
            self.frame[:] = 0
            self.frame[330:330+round(w*.8),x:x+w] = (230,198,175)
            self.assertEqual(special.event_target(self.frame,self.task)[1],expected)
        self.frame[330:355,995:1026] = (230,198,175)
        self.assertIsNone(special.event_target(self.frame,self.task))

    def test_chef_choice_checks_both_rows_and_same_room(self):
        self.labels.update({(36,88,213,185):('7/8','进度'),(565,816,840,868):('地狱厨神',),
            (570,864,1390,990):('食肉者狂欢和减脂沙拉,您的选择是?',),
            (1280,488,1710,554):('食肉者狂欢',),(1280,555,1710,630):('减脂沙拉',)})
        read = lambda room: special.phone_dialogue(self.frame,self.task,room)
        self.assertEqual(read((7,8))[1],(960,1004))
        self.labels[1000,400,1820,878] = ('食肉者狂欢','减脂沙拉')
        self.assertEqual(read((7,8))[1],(1430,521))
        self.assertIsNone(read((6,8)))
        self.labels[1280,488,1710,554] = ('食肉者狂欢','60')
        self.assertIsNone(read((7,8)))

    def test_thin_souvenir_highlight_needs_both_sides(self):
        self.select()
        for x in (338,654):
            self.frame[270:403,x+3:x+9] = 0
        self.assertEqual(self.read(),('确认纪念品',special.CHOICE_CONFIRM))
        self.frame[270:403,338:370] = 0
        self.assertIsNone(self.read())

    def test_split_souvenir_titles_still_require_empty_cost(self):
        self.labels[special.ROOM_TITLE] = ('纪念品', '选择')
        self.labels[(1345, 29, 1479, 87)] = ('查看', '纪念品')
        self.assertEqual(self.read(), ('选择纪念品', (516, 580)))
        self.select()
        self.labels[special.CHOICE_COST] = ('60',)
        self.assertIsNone(self.read())

    def test_free_selection_and_confirmation_are_separate(self):
        self.assertEqual(self.read(), ('选择纪念品', (516, 580)))
        self.assertEqual(special.stop_reason(self.frame,self.task), special.SOUVENIR_STOP)
        self.select()
        self.assertEqual(self.read(), ('确认纪念品', (1610, 1008)))
        self.frame[270:403,784:800] = 225
        self.assertIsNone(self.read())

    def test_locked_souvenir_requires_same_column(self):
        def locked(x):
            return special.free_souvenir(self.frame, self.task, selected_x=x)
        self.assertIsNone(locked(965))
        self.select()
        self.assertIsNone(locked(965))
        self.frame[270:403, :] = 0
        for x in (784, 1111):
            self.frame[270:403, x:x+9] = 235
        self.assertIsNone(locked(516))
        self.assertIsNone(locked(960))
        self.assertEqual(locked(965), ('确认纪念品', special.CHOICE_CONFIRM))

    def test_modal_cost_or_covered_button_never_confirms(self):
        self.select()
        for box, value in ((special.MODAL_TITLE, ('住宿激励',)),
                           (special.MODAL_TITLE, ('客房寻珍',)),
                           ((1550,888,1880,951), ('消耗60',)),
                           ((1660,955,1790,1019), ('F','确认','60'))):
            with self.subTest(box=box, value=value), patch.dict(self.labels,{box:value}):
                self.assertIsNone(self.read())
        self.frame[975:999,1581:1600] = 20
        self.assertIsNone(self.read())

    def test_souvenir_confirmation_requires_clear_cost_area_and_f_key(self):
        self.select()
        with patch.dict(self.labels, {special.CHOICE_LABEL: ('F',)}):
            self.assertIsNone(self.read())
        self.frame[909:930, 1690:1710] = 218
        self.assertIsNone(self.read())
        self.frame[909:930, 1690:1710] = 0
        self.frame[976:1000, 1677:1703] = (190, 220, 240)
        self.assertIsNone(self.read())

    def test_three_cards_flying_out_never_reconfirm(self):
        self.select()
        # 标题和按钮尚未消失，但未选的两张卡片已经变暗。
        self.frame[530:630, 865:1065] = 110
        self.frame[530:630, 1313:1513] = 110
        self.assertIsNone(self.read())

    def test_missing_card_or_transition_no_action(self):
        with patch.dict(self.labels, {(1345,29,1479,87): ()}):
            self.assertIsNone(self.read())
        self.frame[774:804,940:990] = 0
        self.assertIsNone(self.read())
        self.select()
        self.assertIsNone(self.read())

    def test_has_modal_ignores_ascii_noise_and_blocks_chinese_titles(self):
        self.select()
        with patch.dict(self.labels, {special.MODAL_TITLE: ('itt',)}):
            self.assertEqual(self.read(), ('确认纪念品', special.CHOICE_CONFIRM))
        with patch.dict(self.labels, {special.MODAL_TITLE: ('确认提示',)}):
            self.assertIsNone(self.read())

    def test_keycap_f_unscaled_ocr_fallback_and_cost_guard(self):
        self.select()
        self.labels[(1660, 955, 1790, 1019)] = ('确认',)
        self.labels[(1670, 968, 1712, 1008)] = ()
        self.task.ocr = lambda frame, threshold=0.6, **kw: [SimpleNamespace(name='F')]
        self.assertEqual(self.read(), ('确认纪念品', special.CHOICE_CONFIRM))
        with patch.dict(self.labels, {special.CHOICE_COST: ('60',)}):
            self.assertIsNone(self.read())

    def test_souvenir_card_3_right_border_at_4k_position(self):
        self.frame[270:403, :] = 0
        self.frame[270:403, 1246:1252] = 235
        self.frame[270:403, 1565:1570] = 235
        self.frame[960:1016, 1580:1848] = (190, 220, 240)
        self.frame[976:1000, 1679:1699] = 28
        self.labels[(1660, 955, 1790, 1019)] = ('F', '确认')
        self.assertEqual(special.free_souvenir(self.frame, self.task, selected_x=special.SOUVENIR_CENTERS[2][0]),
                         ('确认纪念品', special.CHOICE_CONFIRM))

    def test_generic_free_phone_dialogue_advances_and_blocks_cost_or_digits(self):
        self.labels.clear()
        self.labels[(36, 88, 213, 185)] = ('7/12', '进度')
        self.labels[(565, 816, 840, 868)] = ('神秘客房侍者',)
        self.labels[(570, 864, 1390, 990)] = ('欢迎光临今晚的茶会。',)
        read = lambda: special.phone_dialogue(self.frame, self.task, (7, 12))
        self.assertEqual(read(), ('电话对白·继续·欢迎光临今晚的茶会。', (960, 1004)))
        # Free option
        self.labels[(1000, 400, 1820, 878)] = ('品尝红茶', '礼貌离开')
        self.labels[(1280, 488, 1710, 554)] = ('品尝红茶',)
        self.assertEqual(read(), ('电话对白·选项·品尝红茶', (1430, 521)))
        # Forbidden keyword or digit in option area or dialogue line blocks click
        for bad_box, bad_val in (
            ((1000, 400, 1820, 878), ('支付60银币',)),
            ((1000, 400, 1820, 878), ('领取60招待券',)),
            ((1280, 488, 1710, 554), ('消耗体力',)),
            ((570, 864, 1390, 990), ('需要银币方可继续',)),
            (special.MODAL_TITLE, ('住宿激励',)),
        ):
            with self.subTest(bad=(bad_box, bad_val)), patch.dict(self.labels, {bad_box: bad_val}):
                self.assertIsNone(read())

    def test_card_gain_dismiss_requires_safe_header_bottom_and_blank_target(self):
        self.labels.clear()
        self.frame[:] = (40, 30, 25)
        # 必须同时具备安全顶栏与「点击空白处关闭」底栏
        self.assertIsNone(special.card_gain_dismiss(self.frame, self.task))
        self.labels[special.CARD_GAIN_HEADER] = ('O', '获得礼宾卡')
        self.assertIsNone(special.card_gain_dismiss(self.frame, self.task))
        self.labels[special.CARD_GAIN_BOTTOM] = ('点击空白处关闭',)
        self.assertEqual(special.card_gain_dismiss(self.frame, self.task), special.CARD_GAIN_DISMISS)
        # 支持升级/催化剂等同类安全展示
        for header in ('获得催化剂', '获得纪念品', '礼宾卡升级', '已升级'):
            with self.subTest(header=header), patch.dict(self.labels, {special.CARD_GAIN_HEADER: (header,)}):
                self.assertEqual(special.card_gain_dismiss(self.frame, self.task), special.CARD_GAIN_DISMISS)
        # 未知顶栏、弹窗、费用、按钮、禁用词必须拒绝
        for bad_box, bad_val in (
            (special.CARD_GAIN_HEADER, ('未知弹窗',)),
            (special.CARD_GAIN_HEADER, ('消耗精力',)),
            (special.CARD_GAIN_BOTTOM, ('点击确认消耗60精力',)),
            (special.MODAL_TITLE, ('住宿激励',)),
            (special.CHOICE_LABEL, ('F确认',)),
            (special.CHOICE_COST, ('60',)),
            (special.ROOM_TITLE, ('商店',)),
            (special.SUMMARY_TITLE, ('退房离店',)),
        ):
            with self.subTest(bad=(bad_box, bad_val)), patch.dict(self.labels, {bad_box: bad_val}):
                self.assertIsNone(special.card_gain_dismiss(self.frame, self.task))
        # 点击落点非暗色空白时拒绝
        bright = self.frame.copy()
        bright[925:975, 920:1000] = 180
        self.assertIsNone(special.card_gain_dismiss(bright, self.task))
        # 领奖后「已获得」标题在 y=199..275，底栏「点击空白区域关闭」
        self.labels.clear()
        self.labels[special.REWARD_GAIN_HEADER] = ('已获得',)
        self.labels[special.CARD_GAIN_BOTTOM] = ('点击空白区域关闭',)
        self.assertEqual(special.card_gain_dismiss(self.frame, self.task), special.CARD_GAIN_DISMISS)
        # 复现 7/12 催化剂 Bonus 单卡展示（标题仍为催化剂选择，但无按钮/费用且两翼全暗）
        bonus = np.full((1080, 1920, 3), 42, dtype=np.uint8)
        bonus[240:760, 790:1130] = 90
        self.labels.clear()
        self.labels[special.ROOM_TITLE] = ('催化剂选择',)
        self.labels[special.CARD_GAIN_BOTTOM] = ('点击空白处关闭',)
        self.assertEqual(special.card_gain_dismiss(bonus, self.task), special.CARD_GAIN_DISMISS)
        # 若左/右翼存在其他卡片（3卡页），绝不误点
        three = bonus.copy()
        three[300:700, 320:680] = 170
        self.assertIsNone(special.card_gain_dismiss(three, self.task))

    def test_reforge_confirm_requires_free_catalyst_reforge_and_gold_f_button(self):
        self.labels.clear()
        self.task.ocr = lambda **kw: []
        f = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        f[958:1016, 1560:1870] = (186, 218, 238)
        f[976:1000, 1679:1699] = 28
        self.labels[special.ROOM_TITLE] = ('催化剂重塑',)
        self.labels[special.CHOICE_LABEL] = ('F确认',)
        self.labels[special.MODAL_TITLE] = ('Max',)  # 左卡角标 ASCII 噪点不得拦截
        self.assertEqual(special.reforge_confirm(f, self.task), special.REFORGE_CONFIRM)
        for bad_box, bad_val in (
            (special.ROOM_TITLE, ('催化剂选择',)),
            (special.MODAL_TITLE, ('住宿激励',)),
            (special.CHOICE_COST, ('60',)),
            (special.REFORGE_HEADER, ('消耗60精力',)),
            (special.CHOICE_LABEL, ('确认',)),
        ):
            with self.subTest(bad=(bad_box, bad_val)), patch.dict(self.labels, {bad_box: bad_val}):
                self.assertIsNone(special.reforge_confirm(f, self.task))

    def test_battle_start_target_approaches_unique_pink_hourglass(self):
        self.labels.clear()
        f = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        f[260:520, 1030:1120] = (145, 145, 220)
        # 缺少任务目标时不动作
        self.assertIsNone(special.battle_start_target(f, self.task))
        self.labels[(72, 287, 365, 328)] = ('与目标交互后开启战斗',)
        self.assertEqual(special.battle_start_target(f, self.task), ('横移靠近战斗沙漏', 'battle_d'))
        # 居中后直走
        f_mid = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        f_mid[260:520, 860:950] = (145, 145, 220)
        self.assertEqual(special.battle_start_target(f_mid, self.task), ('靠近开启战斗', 'battle_step'))
        # 已有交互按钮时让给 room_start
        with patch.dict(self.labels, {(1050, 537, 1300, 590): ('开启战斗',)}):
            self.assertIsNone(special.battle_start_target(f, self.task))
        # 两个沙漏歧义或未入视野时转入有界扫视
        f_two = f.copy()
        f_two[260:520, 420:510] = (145, 145, 220)
        self.assertEqual(special.battle_start_target(f_two, self.task), ('寻找战斗沙漏', 'battle_scan'))

    def test_checkout_marker_accepts_slim_angled_blue_pillar(self):
        # 复现 14_room12_post_boss.png 侧视角退房蓝门（外接框被住宿激励拉宽，填充率 ~0.26）
        f = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        f[446:592, 1281:1294] = (200, 155, 130)
        f[510:550, 1294:1345] = (200, 155, 130)
        self.assertEqual(special.checkout_marker(f), (1313, 446, 64))
        self.labels.clear()
        self.labels[(72, 287, 365, 328)] = ('交互后结算本局',)
        self.labels[(1183, 276, 1443, 446)] = ('退房离店',)
        self.assertEqual(special.checkout_action(f, self.task), ('对准退房离店', 'checkout_right'))
        # 复现 30_room12_checkout_miss2.png 远距离窄竖蓝柱（w=33, h=136, h/w=4.12）
        f_far = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        f_far[424:560, 1037:1070] = (200, 155, 130)
        self.assertEqual(special.checkout_marker(f_far), (1053, 424, 33))
        # 复现 40_room12_checkout_oscillate.png 左侧 HUD 后方蓝柱被白字横切（row_any=1.00, col_max≈0.56）
        f_hud = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        f_hud[279:450, 290:336] = (204, 155, 120)
        f_hud[295:335, 290:320] = 240
        f_hud[360:395, 306:336] = 240
        self.assertEqual(special.checkout_marker(f_hud), (313, 279, 46))
        self.labels[(72, 287, 365, 328)] = ('交互后结算本局', '住宿激励')
        self.assertTrue(special.checkout_prompt(f_hud, self.task))
        self.labels[(72, 287, 365, 328)] = ('交互后结算本局', '未知弹窗')
        self.assertFalse(special.checkout_prompt(f_hud, self.task))
        # 远距离窄蓝柱（w=64, 偏移 -90px）应直接前进，避免拉入角色肩部遮挡区
        self.labels[(72, 287, 365, 328)] = ('交互后结算本局',)
        with patch.object(special, 'checkout_marker', return_value=(803, 446, 64)):
            self.assertEqual(special.checkout_action(f, self.task, tracked=True), ('靠近退房离店', 'checkout_walk'))
        with patch.object(special, 'checkout_marker', return_value=(716, 446, 64)):
            self.assertEqual(special.checkout_action(f, self.task, tracked=True), ('对准退房离店', 'checkout_left'))
        with patch.object(special, 'checkout_marker', return_value=(720, 446, 130)):
            self.assertEqual(special.checkout_action(f, self.task, tracked=True), ('对准退房离店', 'checkout_left'))

    def test_checkout_action_opens_incentive_only_when_opted_in(self):
        self.labels.clear()
        self.labels[(72, 287, 365, 328)] = ('交互后结算本局',)
        self.labels[(920, 540, 970, 585)] = ('F',)
        self.labels[(1050, 537, 1300, 590)] = ('领取奖励',)
        self.assertIsNone(special.checkout_action(self.frame, self.task, want_reward=False))
        self.assertEqual(special.checkout_action(self.frame, self.task, want_reward=True), ('打开住宿激励', 'f'))

    def test_reward_modal_action_opt_in_stamina_check_and_never_forfeits(self):
        self.labels.clear()
        self.labels[special.MODAL_TITLE] = ('住宿激励',)
        self.labels[special.REWARD_SUBTITLE_BOX] = ('消耗精力获得住宿激励',)
        self.labels[special.REWARD_STAMINA_BOX] = ('78/240',)
        self.labels[special.REWARD_SINGLE_BOX] = ('x60', '单倍领取')
        self.labels[special.REWARD_DOUBLE_BOX] = ('x120', '双倍领取')
        f = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        f[733:789, 818:1119] = (170, 215, 235)
        f[733:789, 1158:1462] = (170, 215, 235)

        # 默认未开启：返回 None，且 stop_reason 保持停止行为
        self.task.config = {}
        self.assertIsNone(special.reward_modal_action(f, self.task))
        self.assertIn('60/120', special.stop_reason(f, self.task))

        # 显式开启 + 单倍 + 精力 78/240 >= 60 -> 点击单倍领取
        self.task.config = {special.CFG_CLAIM_REWARD: True, special.CFG_REWARD_MODE: '单倍'}
        self.assertEqual(special.reward_modal_action(f, self.task), special.REWARD_CLAIM_SINGLE)

        # 显式开启 + 双倍 + 精力 78/240 < 120 -> 关闭弹窗（绝不点放弃 615,762）
        self.task.config = {special.CFG_CLAIM_REWARD: True, special.CFG_REWARD_MODE: '双倍'}
        self.assertEqual(special.reward_modal_action(f, self.task), special.REWARD_CLOSE)

        # 显式开启 + 双倍 + 精力 150/240 >= 120 -> 点击双倍领取
        with patch.dict(self.labels, {special.REWARD_STAMINA_BOX: ('150/240',)}):
            self.assertEqual(special.reward_modal_action(f, self.task), special.REWARD_CLAIM_DOUBLE)

        # 缺少或无法解析精力余额 -> 不操作
        with patch.dict(self.labels, {special.REWARD_STAMINA_BOX: ('--/--',)}):
            self.assertIsNone(special.reward_modal_action(f, self.task))

        # 确认绝不返回左侧「放弃」按钮坐标
        self.assertEqual(special.parse_stamina_balance(('78/240',)), 78)
        self.assertNotEqual(special.REWARD_CLOSE[1][0], 615)
