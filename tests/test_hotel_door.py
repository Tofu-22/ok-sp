"""旅馆选门导航的核心分支；不发送实际输入。"""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.daily_flow.modules import hotel_door


class DoorBox(SimpleNamespace):
    def center(self):
        return round(self.x+self.width/2), round(self.y+self.height/2)


class RegionOCR(Mock):
    """用原有裁区样例模拟 OK 的整帧返回坐标，Mock 只记录裁区。"""

    def __call__(self, *, frame, x, y, to_x, to_y, **kw):
        h, w = frame.shape[:2]
        left, top = round(x*w), round(y*h)
        crop = frame[top:round(to_y*h), left:round(to_x*w)]
        words = super().__call__(frame=crop, **kw)
        return [DoorBox(**{**vars(word), 'x': word.x+left, 'y': word.y+top})
                for word in words]


class HotelDoorTest(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1080,1920,3), dtype=np.uint8)
        self.words = { (20,280,510,335):('选择一扇门进入下一房间',),
                       (30,108,395,281):('1/12','进度','250','辉煌岁月层级难度III') }
        self.task = SimpleNamespace(ocr=RegionOCR(return_value=[]))
        self.enterContext(patch.object(hotel_door, '_read', side_effect=lambda f,t,*b:self.words.get(b,())))

    def marker(self, center, text='战斗'):
        self.frame[200:220,center-20:center] = 220
        self.frame[200:220,center:center+20] = (50,50,180)
        return SimpleNamespace(name=text,x=center-340,y=110,width=40,height=26)

    def test_prompt_without_visible_target_is_not_navigation(self):
        self.assertTrue(hotel_door.room_prompt(self.frame,self.task))
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))

    def test_missing_numerator_needs_consistent_independent_crops(self):
        self.words[30,108,395,281] = ('进度','/8','980','辉煌岁月层级难度1')
        self.words[38,108,329,278] = ('6/8','进度','980','辉煌岁月层级难度1')
        self.assertIsNone(hotel_door.read_progress(self.frame,self.task))
        self.words[40,110,162,217] = ('6/8','进度')
        self.assertEqual(hotel_door.read_progress(self.frame,self.task),(6,8))
        for box,words in (((40,110,162,217),('7/8','进度')),
                          ((30,108,395,281),('进度','/9','辉煌岁月层级难度1')),
                          ((30,108,395,281),('进度','7/8','6/8','辉煌岁月层级难度1')),
                          ((30,108,395,281),('击败敌人','/8','辉煌岁月层级难度1'))):
            with patch.dict(self.words,{box:words}):
                self.assertIsNone(hotel_door.read_progress(self.frame,self.task))

    def test_cropped_line_recovers_missing_or_truncated_tier(self):
        for wide in ('辉煌岁月层级难度', '辉煌岁月层级难度I'):
            self.words[(30,108,395,281)] = ('进度', '2/15', '400', wide)
            self.words[(28,235,410,280)] = ('辉煌岁月层级', '难度III')
            self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((2,15),'III'))

    def test_close_door_crop_recovers_hard_tier_but_never_grants_easy_alone(self):
        self.words[(30,108,395,281)] = ('4/12', '进度', '470', '辉煌岁月层级难度')
        self.words[(28,235,410,280)] = ('辉煌岁月层级难度',)
        self.words[(30,240,290,275)] = ('辉煌岁月层级难度III',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((4,12),'III'))
        self.words[(30,240,290,275)] = ('辉煌岁月层级难度I',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((4,12),None))

    def test_trailing_text_cannot_hide_a_hard_tier(self):
        self.words[(30,108,395,281)] = ('进度', '3/10', '辉煌岁月层级难度III', '其他')
        self.words[(28,235,410,280)] = self.words[(50,238,370,276)] = ('辉煌岁月层级难度I',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((3,10),'III'))
        self.words[(30,108,395,281)] = ('进度', '3/10', '辉煌岁月层级难度川')
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((3,10),None))
        self.words[(30,108,395,281)] = ('进度', '3/10', '辉煌岁月层级难度I')
        self.words[(30,240,290,275)] = ('辉煌岁月层级难度III',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((3,10),'III'))

    def test_difficulty_one_needs_two_matching_reads_and_valid_progress(self):
        self.words[(30,108,395,281)] = ('进度1/10', '辉煌岁月层级难度I')
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((1,10),None))
        self.words[(28,235,410,280)] = ('辉煌岁月层级难度I',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((1,10),'I'))
        self.words[(30,108,395,281)] = ('1/10', '进度', '辉煌岁月层级难度')
        self.words[(50,238,370,276)] = ('辉煌岁月层级难度III',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((1,10),None))
        self.words[(50,238,370,276)] = ('辉煌岁月层级难度I',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((1,10),'I'))
        self.words[(30,108,395,281)] = ('进度', '辉煌岁月层级难度I')
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), (None,None))

    def test_centered_battle_door_advances(self):
        self.task.ocr.return_value = [self.marker(958)]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('靠近战斗门','w'))

    def tracking_hud(self):
        self.frame[150:180,60:90:4] = 220
        self.frame[245:270,60:260:5] = 205
        self.frame[295:320,80:300:6] = 215

    def test_logged_first_room_alignment_starts_and_holds_forward(self):
        self.tracking_hud()
        self.task.ocr.return_value = [self.marker(847)]
        initial = hotel_door.DoorTrack(compensate=True)
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=initial)[1], 'left_small')
        self.frame[200:220] = 0
        self.task.ocr.return_value = [self.marker(911)]
        track = hotel_door.DoorTrack(compensate=True)
        forward = ('靠近战斗门', 'w')
        self.assertEqual(hotel_door.door_action(self.frame, self.task, track=track), forward)
        self.assertEqual(track.follow(self.frame), forward)
        self.assertEqual(track.follow(self.frame, walking=True), forward)
        track.x, track.y = 847, 204
        self.assertEqual(track.direction(), forward)
        track.midpoint_check = True
        self.assertEqual(track.direction()[1], 'left_small')
        track.x = 879
        self.assertEqual(track.direction(), forward)
        for x, expected in [(770, 'left_small'), (925, 'right_small')]:
            track.x = x
            self.assertEqual(track.direction()[1], expected)
            self.assertEqual(track.direction(walking=True), forward)
        track.x = 1010
        self.assertNotEqual(track.direction(walking=True), forward)

    def test_tracker_requires_same_room_prompt_and_unique_centered_marker(self):
        self.task.ocr.return_value = [self.marker(958)]
        self.tracking_hud()
        track = hotel_door.DoorTrack()
        action = hotel_door.door_action(self.frame,self.task,track=track)
        self.assertEqual(track.follow(self.frame), action)
        for start, end in ((140,185),(240,270),(290,325)):
            changed = self.frame.copy()
            changed[start:end,:320] = 0
            self.assertIsNone(track.follow(changed))
        moved = self.frame.copy()
        moved[:,320:] = np.roll(moved[:,320:], 55, axis=1)
        self.assertIsNone(track.follow(np.maximum(moved, self.frame)))
        self.assertEqual(track.follow(moved), action)
        moved[:,320:] = np.roll(moved[:,320:], 60, axis=1)
        self.assertEqual(track.follow(moved), ('对准战斗门','right_small'))
        moved[:,320:] = 0
        self.assertIsNone(track.follow(moved))
        self.assertEqual(self.task.ocr.call_count,1)

    def test_existing_battle_door_keeps_w_on_small_drift_only(self):
        self.tracking_hud()
        self.task.ocr.return_value = [self.marker(1035)]
        going = ('靠近战斗门', 'w')
        track = hotel_door.DoorTrack()
        self.assertEqual(hotel_door.door_action(self.frame, self.task, track=track), going)
        shifted = self.frame.copy()
        shifted[:,320:] = np.roll(shifted[:,320:], 28, axis=1)
        self.assertEqual(track.follow(shifted,walking=True), going)
        self.assertEqual(track.follow(shifted), ('对准战斗门', 'right_small'))
        farther = self.frame.copy()
        farther[:,320:] = np.roll(farther[:,320:], 55, axis=1)
        self.assertNotEqual(track.follow(farther, walking=True), going)
        missing = shifted.copy()
        missing[:,320:] = 0
        self.assertIsNone(track.follow(missing, walking=True))
        changed = shifted.copy()
        changed[:,:320] = 0
        self.assertIsNone(track.follow(changed, walking=True))

    def test_close_centered_label_can_reacquire_without_recognizing_hook(self):
        # User's near-door frame: centered label is around normalized Y=112.
        self.frame[73:95, 977:997] = 220
        self.frame[73:95, 997:1017] = (50,50,180)
        word = SimpleNamespace(name='战斗',x=997-320-22,y=112-65,width=44,height=24)
        hook = SimpleNamespace(**{**vars(word), 'name':'钩索'})
        self.task.ocr.side_effect = [[], [], [word], [], [], [hook], [], [], [], [word], []]
        self.assertEqual(hotel_door.door_action(self.frame,self.task),('靠近战斗门','w'))
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))
        self.frame[73:95, 977:1017] = 0
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))

    def test_walk_scales_original_text_and_stops_on_hidden_or_duplicate_marker(self):
        import cv2
        self.tracking_hud()
        self.task.ocr.return_value = [self.marker(960)]
        cv2.putText(self.frame, 'AB', (943,268), cv2.FONT_HERSHEY_SIMPLEX, .65, (255,255,255), 2)
        track = hotel_door.DoorTrack()
        action = hotel_door.door_action(self.frame,self.task,track=track)
        for scale in (1., 1.08, 1.16, 1.24, 1.32, 1.4):
            fresh = self.frame.copy()
            fresh[:,320:] = 0
            text = cv2.resize(self.frame[250:274,937:983], None, fx=scale, fy=scale)
            start = 960-text.shape[1]//2
            fresh[250:250+text.shape[0],start:start+text.shape[1]] = text
            self.assertIsNone(track.follow(fresh,walking=True))
            fresh[200:220,940:980] = self.frame[200:220,940:980]
            self.assertEqual(track.follow(fresh,walking=True),action)
        fresh[:,1000:1070] = fresh[:,925:995]
        self.assertIsNone(track.follow(fresh,walking=True))
        self.assertEqual(track.reason, '门标不唯一')

    def test_close_portal_needs_hud_both_sides_and_short_deadline(self):
        self.tracking_hud()
        self.frame[181:202,850:1070] = (60,95,126)
        self.frame[220:320,820:850] = self.frame[220:320,1070:1100] = (20,35,100)
        track = hotel_door.DoorTrack()
        track.lock(self.frame,960,200,'战斗门')
        self.assertIsNone(track.follow(self.frame,walking=True))
        track.portal = hotel_door._portal(self.frame,960,180)
        self.assertIsNotNone(track.portal)
        track.portal_until = 5
        with patch.object(hotel_door,'monotonic',return_value=4.9):
            self.assertIsNone(track.follow(self.frame))
            self.assertEqual(track.follow(self.frame,walking=True),('靠近战斗门','w'))
            for region in ((220,320,820,850),(180,205,850,1070),(290,325,0,320)):
                t,b,l,r = region
                changed = self.frame.copy()
                changed[t:b,l:r] = 0
                self.assertIsNone(track.follow(changed,walking=True))
        with patch.object(hotel_door,'monotonic',return_value=5.1):
            self.assertIsNone(track.follow(self.frame,walking=True))

    def test_split_prompt_requires_exact_text_and_a_remaining_room(self):
        self.words[(20,280,510,335)] = ('选择一扇门', '进入下一房间')
        for total in (9, 12, 17):
            self.words[(30,108,395,281)] = ('进度', f'{total-1}/{total}', '辉煌岁月层级难度III')
            self.assertTrue(hotel_door.room_prompt(self.frame,self.task))
            self.assertFalse(hotel_door.room_prompt(self.frame,self.task,progress=(total,total)))
        self.words[(20,280,510,335)] += ('其他',)
        self.assertFalse(hotel_door.room_prompt(self.frame,self.task))

    def test_enemy_counter_does_not_replace_missing_room_number(self):
        self.assertIsNone(hotel_door.parse_progress(('进度','击败所有敌人','2/6','辉煌岁月层级难度III')))
        self.assertIsNone(hotel_door.parse_progress(('本周进度','2/6','辉煌岁月层级难度III')))

    def _route_ocr(self, hits, *, ordinary_left_crop_only=False):
        # 样例按裁区记录，RegionOCR 将坐标还原至整帧。
        crops = {(360,1560):(320,140), (380,1200):(350,120),
                 (165,1560):(320,65), (360,380):(240,140)}
        def read(frame, **kw):
            left,top = crops[frame.shape[:2]]
            w,h = frame.shape[1], frame.shape[0]
            return [SimpleNamespace(name=name,x=x-left-20,y=y-top,width=40,height=24)
                    for name,x,y in hits if left+20 <= x <= left+w-20 and top <= y < top+h-24
                    and not (ordinary_left_crop_only and name=='战斗' and left != 240)]
        self.task.ocr.side_effect = read

    def test_normal_beats_elite_and_all_special_doors_independent_of_order(self):
        self.tracking_hud()
        for x in (550,950):
            self.marker(x)
        hits = [('战斗',550,250),('精英战斗',950,250),('首领战斗',1150,250),
                ('随机事件',1360,250),('补给商店',1570,250)]
        for _,x,y in hits[2:]:
            self.draw_opening(x,y+60,85)
        self._route_ocr(hits)
        for _ in range(2):
            track = hotel_door.DoorTrack()
            self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track)[0],'对准战斗门')
            self.assertEqual((track.kind,track.x),('战斗门',550))
            self.assertEqual((track.door_counts,track.other_counts),((2,1),(1,1)))
            hits.reverse()

    def test_left_crop_checked_before_accepting_lone_central_nonbattle(self):
        self.tracking_hud()
        self.marker(362)
        self.draw_opening(960,310,85)
        self._route_ocr([('首领战斗',960,250),('战斗',362,250)], ordinary_left_crop_only=True)
        track = hotel_door.DoorTrack()
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track),('对准战斗门','left'))
        self.assertEqual(track.other_counts,(1,0))

    def test_hook_covers_swords_only_same_axis_opening_can_confirm(self):
        for name,kind in [('战斗','战斗门'),('精英战斗','精英门')]:
            with self.subTest(kind=kind):
                self.frame[:] = 0
                self.tracking_hud()
                self._route_ocr([(name,960,250),('F钩索',960,175)])
                self.frame[209:230,950:970] = (225,100,175)
                self.draw_opening(1230,310,85)
                track = hotel_door.DoorTrack()
                read = lambda: hotel_door.door_action(self.frame,self.task,track=track)
                self.assertIsNone(read())
                self.assertTrue(track.block_search)
                self.draw_opening(960,310,85)
                self.assertFalse(hotel_door._battle_marker(self.frame,960,250))
                self.assertEqual(read(),('靠近'+kind,'w'))
                self.assertFalse(track.block_search)
                self.assertEqual(read(),('靠近'+kind,'w'))

    def test_unverified_other_label_does_not_prove_a_single_exit(self):
        self.tracking_hud()
        self.draw_opening(960,310,85)
        self._route_ocr([('首领战斗',960,250),('战斗',700,250)])  # No battle icon yet.
        track = hotel_door.DoorTrack()
        self.assertIsNone(hotel_door.door_action(self.frame,self.task,track=track))
        self.assertIsNone(track.kind)
        self.assertTrue(track.block_search)
        self.marker(700)
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track),('对准战斗门','left_small'))

    def test_single_confirmed_door_is_approached_without_search_or_wild_guess(self):
        for name,kind in [('战斗','战斗门'),('补给商店','补给门'),('随机事件','事件门'),
                          ('首领战斗','首领门'),('菁英战斗','精英门')]:
            with self.subTest(name=name):
                self.frame[:] = 0
                self.tracking_hud()
                if kind in ('战斗门','精英门'):
                    self.marker(960)
                else:
                    self.draw_opening(960,310,85)
                self._route_ocr([(name,960,250)])
                track = hotel_door.DoorTrack()
                self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track),('靠近'+kind,'w'))
                self.assertEqual(track.kind,kind)

    def test_normal_replaces_tentative_special_only_before_confirmation(self):
        self.tracking_hud()
        hits = [('首领战斗',960,250)]
        self.draw_opening(960,310,85)
        import cv2
        cv2.putText(self.frame,'S',(948,267),cv2.FONT_HERSHEY_SIMPLEX,.65,(255,255,255),2)
        self._route_ocr(hits)
        stable, tentative = hotel_door.DoorTrack(), hotel_door.DoorTrack()
        for track in (stable,stable,tentative):
            self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track),('靠近首领门','w'))
        self.marker(690)
        hits.append(('战斗',690,250))
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=tentative),('对准战斗门','left_small'))
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=stable),('靠近首领门','w'))

    def test_elite_battle_door_beside_shop_does_not_use_interaction(self):
        self.task.ocr.return_value = [self.marker(675,'补给商店'),self.marker(1058,'精英战斗')]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('对准精英门','right_small'))
        self.task.ocr.return_value = [self.marker(850,'补给商店'), self.marker(960,'F钩索')]
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))

    def test_distant_battle_door_relocated_among_hard_door_and_reward(self):
        # 全宽读数漏掉远处的右门，第二次 OCR 坐标相对于局部裁区。
        wide = [self.marker(820,'战斗·困难'), self.marker(998,'住宿激励')]
        target = self.marker(1093)
        target.x -= 30
        target.y += 20
        self.task.ocr.side_effect = [wide, [target]]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('对准战斗门','right_small'))

    def test_high_door_left_and_right_reacquire_with_exact_icon(self):
        self.tracking_hud()
        for x, side in ((720, 'left_small'), (1200, 'right_small')):
            with self.subTest(x=x):
                frame = self.frame.copy()
                frame[103:128,x-20:x] = 220
                frame[103:128,x:x+20] = (50,50,180)
                word = SimpleNamespace(name='战斗',x=x-340,y=133-65,width=40,height=23)
                self.task.ocr.side_effect = None
                self.task.ocr.return_value = [word]
                self.assertEqual(hotel_door.door_action(frame,self.task),('对准战斗门',side))
                frame[103:128,x-20:x+20] = 0
                self.assertIsNone(hotel_door.door_action(frame,self.task))

    def test_multiple_doors_keep_selected_target_until_room_reset(self):
        self.tracking_hud()
        off = self.marker(703)
        close = self.marker(986)
        track = hotel_door.DoorTrack()
        self.task.ocr.return_value = [off, close]
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track),('靠近战斗门','w'))
        self.assertEqual(track.x,986)
        self.task.ocr.return_value = [close,off]
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track),('靠近战斗门','w'))
        self.task.ocr.return_value = [off]
        self.assertIsNone(hotel_door.door_action(self.frame,self.task,track=track))
        self.assertTrue(track.block_search)
        self.assertEqual(track.door_stage, "只看到其他门，原锁定门不在局部")
        self.assertEqual(track.door_counts, (1, 0))
        self.assertEqual(track.x,986)
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=hotel_door.DoorTrack()),
                         ('对准战斗门','left_small'))

    def test_two_symmetric_battle_markers_choose_left_stably(self):
        self.task.ocr.return_value = [self.marker(840),self.marker(1080)]
        self.assertEqual(hotel_door.door_action(self.frame,self.task),
                         ('对准战斗门','left_small'))
        self.task.ocr.return_value = [self.marker(1080),self.marker(840)]
        self.assertEqual(hotel_door.door_action(self.frame,self.task),
                         ('对准战斗门','left_small'))
        self.task.ocr.return_value = [self.marker(840),self.marker(1000)]
        self.assertEqual(hotel_door.door_action(self.frame,self.task),
                         ('靠近战斗门','w'))

    def test_supply_door_requires_separate_marker_and_yields_to_battle(self):
        shop = SimpleNamespace(name='补给商店', x=590, y=110, width=80, height=26)
        self.frame[209:224,942:960] = (200,120,80)
        self.frame[225:238,942:960] = 210
        self.task.ocr.return_value = [shop]
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))
        self.frame[211:220,991:1002] = (155,55,120)
        self.assertEqual(hotel_door.door_action(self.frame,self.task),('靠近补给门','w'))
        self.task.ocr.return_value = [shop, self.marker(740)]
        self.assertEqual(hotel_door.door_action(self.frame,self.task),('对准战斗门','left_small'))

    def test_floating_hook_does_not_hide_next_room_prompt(self):
        prompt = '选择一扇门进入下一房间'
        self.words[65,284,340,332] = (prompt,)
        for words in ((prompt,'F钩索'), ('F','钩索',prompt), (prompt+'钩索',)):
            self.words[20,280,510,335] = words
            self.assertTrue(hotel_door.room_prompt(self.frame,self.task,progress=(5,8)))
            self.assertFalse(hotel_door.room_prompt(self.frame,self.task,progress=(8,8)))
        self.words[20,280,510,335] = ('F钩索',)
        self.assertFalse(hotel_door.room_prompt(self.frame,self.task,progress=(5,8)))
        self.words[20,280,510,335] = (prompt,'F钩索')
        self.words[65,284,340,332] = ('选择一扇门',)
        self.assertFalse(hotel_door.room_prompt(self.frame,self.task,progress=(5,8)))

    def test_supply_name_overlaps_prompt_requires_clean_second_read(self):
        prompt = '选择一扇门进入下一房间'
        self.words[(20,280,510,335)] = (prompt,'补给商店')
        self.assertFalse(hotel_door.room_prompt(self.frame,self.task,progress=(3,8)))
        self.words[(65,284,340,332)] = (prompt,)
        self.assertTrue(hotel_door.room_prompt(self.frame,self.task,progress=(3,8)))

    def test_same_visible_battle_marker_does_not_block_near_portal(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack(compensate=True)
        track.lock(self.frame,919,160,'战斗门')
        track.portal = (914,274,217)
        track.close_approach = True
        def read(frame,task,left,top,right,groups,**kw):
            groups['战斗门'] = [(919,92)]
        with patch.object(hotel_door,'_read_doors',read), patch.object(
                hotel_door,'find_near_portal',return_value=(909,683,316)):
            self.assertEqual(hotel_door.door_action(self.frame,self.task,verified_prompt=True,track=track),
                             ('横移对准门洞','d'))
            track.portal = (650,683,316)
            self.assertIsNone(hotel_door.door_action(self.frame,self.task,verified_prompt=True,track=track))
            self.assertTrue(track.block_search)

    def test_panel_lintel_requires_edge_and_floor(self):
        self.frame[72:86,452:633] = (60,142,195)
        self.frame[710:768,455:560] = (60,142,195)
        self.assertFalse(list(hotel_door._panel_openings(self.frame)))
        self.frame[86:317,442:449] = (60,142,195)
        self.assertEqual(list(hotel_door._panel_openings(self.frame)), [(542,710,210)])
        self.frame[610:] = 0
        self.assertFalse(list(hotel_door._panel_openings(self.frame)))

    def test_supply_after_hook_disappears_needs_scales_and_lit_threshold(self):
        self.frame[157:174,889:909] = (200,120,80)
        self.frame[175:189,889:909] = 210
        self.frame[550:569,854:960] = (60,142,195)
        self.assertTrue(hotel_door._supply_marker(self.frame,899,202))
        self.frame[370:540,854:960] = 160
        self.assertFalse(hotel_door._supply_marker(self.frame,899,202))

    def test_overlap_of_wide_and_narrow_shop_reads_is_a_single_target(self):
        self.tracking_hud()
        self.frame[209:224,942:960] = (200,120,80)
        self.frame[225:238,942:960] = 210
        self.frame[211:220,991:1002] = (155,55,120)
        def read(frame, **kw):
            if frame.shape[0] < 200:
                return []
            x,y = (590,110) if frame.shape[1] == 1560 else (562,131)
            return [SimpleNamespace(name='补给商店', x=x,y=y,width=80,height=26)]
        self.task.ocr.side_effect = read
        track = hotel_door.DoorTrack()
        for _ in range(2):
            self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track), ('靠近补给门','w'))
            self.assertEqual(track.door_counts,(0,1))

    def test_isolated_tier_bar_needs_both_titles_and_rejects_extra_strokes(self):
        self.words[(30,108,395,281)] = ('进度','3/8','辉煌岁月层级难度')
        self.words[(28,235,410,280)] = self.words[(30,240,290,275)] = ('辉煌岁月层级难度',)
        self.frame[248:265,251:254] = 212
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((3,8),'I'))
        self.frame[248:265,260:263] = 212
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((3,8),None))

    def test_shared_curtain_partial_panel_and_carpet(self):
        gold = (60,142,195)
        self.frame[:] = 30
        self.frame[260:270,920:974] = gold
        self.frame[260:418,969:974] = gold
        self.frame[398:418,920:974] = gold
        for kind in ('事件门','首领门','补给门'):
            self.assertTrue(hotel_door._marker(self.frame,943,223,kind))
        self.frame[:] = 30
        self.frame[416:438,824:933] = gold
        self.assertTrue(hotel_door._marker(self.frame,867,126,'首领门'))
        self.frame[300:400,810:945] = 155
        self.assertFalse(hotel_door._marker(self.frame,867,126,'首领门'))

    def test_event_interaction_requires_matching_objective_key_and_option(self):
        from src.daily_flow.modules import hotel_special as hs
        from unittest.mock import patch
        good = ['与目标交互后进行随机事件','F','开启事件','F开启事件']
        for i,wrong in enumerate(['选择一扇门','E','商店','F购买','']):
            words = good.copy()
            if wrong:
                words[i] = wrong
            with patch.object(hs,'_read',side_effect=[(word,) for word in words]):
                action = hs.event_target(self.frame,self.task)
                self.assertEqual(action,None if wrong else ('电话开启随机事件','f'))

    def test_tier_bar_in_front_of_wall_and_anonymous_high_glow(self):
        self.frame[248:265,241:288] = 0
        self.frame[248:265,251:253] = (167,229,241)
        self.frame[258:265,266] = (180,184,204)
        self.assertTrue(hotel_door.single_tier_bar(self.frame))
        self.frame[248:265,266] = (167,229,241)
        self.assertFalse(hotel_door.single_tier_bar(self.frame))
        from unittest.mock import patch
        track = hotel_door.DoorTrack(compensate=True)
        with patch.object(hotel_door,'find_near_portal',return_value=(625,145,200)):
            self.assertIsNone(track.resume_threshold(self.frame,self.task))
            self.assertFalse(track.kind)

    def test_resume_from_room_two_with_clipped_battle_icon(self):
        self.tracking_hud()
        self.words[(30,108,395,281)] = ('2/8','进度','720','辉煌岁月层级难度1')
        self.words[(28,235,410,280)] = ('辉煌岁月层级难度',)
        self.words[(30,240,290,275)] = ('辉煌岁月层级难度1',)
        self.frame[245:270,235:290] = 0
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((2,8),None))
        self.frame[248:265,251:254] = 212
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((2,8),'I'))
        track = hotel_door.DoorTrack(compensate=True)
        self.frame[680:810,710:820] = (60,142,195)
        self.task.ocr.side_effect = lambda frame,**kw: (
            [SimpleNamespace(name='战斗',x=390,y=36,width=50,height=22)] if frame.shape[0]==155 else [])
        read = lambda: hotel_door.door_action(self.frame,self.task,verified_prompt=True,track=track)
        track.prompt_missing = True
        self.assertIsNone(read())
        track.prompt_missing = False
        self.assertEqual(read(), ('靠近光幕','w'))
        self.assertEqual(read(), ('靠近光幕','w'))
        self.assertEqual(track.follow_portal(self.frame), ('靠近光幕','w'))
        track.begin_crossing()
        self.assertEqual(track.follow(self.frame,walking=True), ('靠近光幕','w'))
        self.frame[610:] = 0
        self.assertIsNone(track.follow(self.frame,walking=True))
        self.frame[290:325,:310] = 0
        self.assertIsNone(track.follow(self.frame,walking=True))
        track.portal = (819,717,380)
        self.assertEqual(track._portal_direction()[1], 'w')

    def test_warm_wall_is_not_a_red_battle_icon(self):
        self.task.ocr.return_value = [self.marker(960)]
        self.frame[200:220,960:980] = (35,90,160)
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))

    def test_near_left_door_uses_small_correction_and_ignores_hook(self):
        self.task.ocr.return_value = [self.marker(729),self.marker(1170,'F钩索')]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('对准战斗门','left_small'))

    def test_battle_door_wins_over_random_event(self):
        self.task.ocr.return_value = [self.marker(783),self.marker(960,'随机事件')]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('对准战斗门','left_small'))

    def test_far_right_door_turns_but_never_sends_hook_key(self):
        self.task.ocr.return_value = [self.marker(1530)]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('对准战斗门','right'))

    def test_no_prompt_or_visual_marker_stops_navigation(self):
        self.task.ocr.return_value = [SimpleNamespace(name='战斗',x=618,y=110,width=40,height=26)]
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))
        self.task.ocr.return_value = [self.marker(958)]
        self.words[(20,280,510,335)] = ('击败全部敌人',)
        self.assertFalse(hotel_door.room_prompt(self.frame,self.task))
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))


    def test_ocr_miss_only_recovers_prior_battle_door_for_small_turn(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack()
        self.task.ocr.return_value = [self.marker(834)]
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track)[1], 'left_small')
        self.task.ocr.return_value = []
        for _ in range(2):
            self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track)[1], 'left_small')
            self.assertEqual(track.door_stage, '局部补读找回同门')
        self.assertIsNone(hotel_door.door_action(self.frame,self.task,track=track))
        self.task.ocr.return_value = [self.marker(834)]
        self.assertIsNotNone(hotel_door.door_action(self.frame,self.task,track=track))
        centered = self.frame.copy()
        centered[:,320:] = np.roll(centered[:,320:], 62, axis=1)
        self.task.ocr.return_value = []
        self.assertIsNone(hotel_door.door_action(centered,self.task,track=track))
        self.assertTrue(track.block_search)
        self.assertEqual(track.x,896)

    def test_ocr_miss_does_not_fallback_to_other_door_or_changed_hud(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack()
        door = self.marker(834)
        self.task.ocr.return_value = [door]
        hotel_door.door_action(self.frame,self.task,track=track)
        self.task.ocr.return_value = [self.marker(1140)]
        self.assertIsNone(hotel_door.door_action(self.frame,self.task,track=track))
        self.assertTrue(track.block_search)
        self.assertEqual(track.template_reads,0)
        self.task.ocr.return_value = []
        frame = self.frame.copy()
        frame[150:180,:320] = 0
        self.assertIsNone(hotel_door.door_action(frame,self.task,track=track))


    def test_real_near_door_anchor_can_be_below_previous_105_pixel_floor(self):
        # The real frame has OCR y=98 (game client coordinates), off center.
        x, y = 892, 98
        self.frame[49:92,x-20:x] = 220
        self.frame[49:92,x:x+20] = (50,50,180)
        word = SimpleNamespace(name='战斗',x=x-340,y=y-65,width=40,height=24)
        self.task.ocr.side_effect = [[], [], [word]]
        self.assertEqual(hotel_door.door_action(self.frame,self.task),('靠近战斗门','w'))

    def test_walk_tracks_larger_scale_jump_up_to_two_steps(self):
        import cv2
        self.tracking_hud()
        self.task.ocr.return_value = [self.marker(960)]
        cv2.putText(self.frame, 'AB', (943,268), cv2.FONT_HERSHEY_SIMPLEX, .65, (255,255,255), 2)
        track = hotel_door.DoorTrack()
        action = hotel_door.door_action(self.frame,self.task,track=track)
        self.assertEqual(action, ('靠近战斗门', 'w'))
        self.assertEqual(len(track.labels), 20)
        for scale in (1.16, 1.32, 1.48, 1.64, 1.80):
            fresh = self.frame.copy()
            fresh[:,320:] = 0
            text = cv2.resize(self.frame[250:274,937:983], None, fx=scale, fy=scale)
            start = 960-text.shape[1]//2
            fresh[250:250+text.shape[0],start:start+text.shape[1]] = text
            fresh[200:220,940:980] = self.frame[200:220,940:980]
            self.assertEqual(track.follow(fresh,walking=True),action)

    def test_aim_x_shifts_left_as_door_approaches_to_clear_left_panel(self):
        far = hotel_door.aim_x_for(280)
        mid = hotel_door.aim_x_for(180)
        near = hotel_door.aim_x_for(80)
        portal = hotel_door.aim_x_for(None, portal_width=308)
        self.assertEqual(far, 932)
        self.assertLess(mid, far)
        self.assertLess(near, mid)
        self.assertLessEqual(portal, 780)
        self.assertGreaterEqual(portal, 750)

    def draw_opening(self, cx, y, width):
        left = cx - width//2
        self.frame[y:y+9, left:left+width] = (55,135,185)
        self.frame[y+2*width:y+2*width+25, left:left+width] = (60,142,195)

    def test_double_panel_without_brown_edges_can_follow_original_exit(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack(compensate=True)
        track.lock(self.frame,691,56,'战斗门')
        self.draw_opening(732, 120, 320)
        self.assertEqual(track.follow_portal(self.frame), ('靠近战斗门','w'))
        self.assertEqual(track.follow(self.frame, walking=True), ('靠近战斗门','w'))
        self.frame[290:325,:310] = 0
        self.assertIsNone(track.follow_portal(self.frame))

    def test_portal_strafe_is_separate_from_forward_motion(self):
        track = hotel_door.DoorTrack(compensate=True)
        track.kind = '战斗门'
        for x, key in ((615, 'a'), (825, 'd')):
            track.portal = (x,718,220)
            self.assertEqual(track._portal_direction(), ('横移对准门洞', key))
            self.assertIsNone(track._portal_direction(walking=True))
        track.portal = (720,718,220)
        self.assertEqual(track._portal_direction(), ('靠近战斗门','w'))
        track.portal = (785,718,220)
        self.assertEqual(track._portal_direction(walking=True), ('靠近战斗门','w'))

    def test_split_threshold_restarts_after_stop_and_hands_off_before_label_loss(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack(compensate=True)
        track.lock(self.frame, 766, 55, '战斗门')
        track.close_approach = True
        self.frame[650:753,742:812] = (60,142,195)
        self.frame[676:700,659:671] = (60,142,195)
        self.assertIsNone(track.follow_portal(self.frame))  # 无门沿
        self.frame[370:750,819:823] = 45
        action = ('靠近战斗门', 'w')
        self.assertEqual(track.follow_portal(self.frame), action)
        self.assertEqual(track.portal, (738,650,210))
        self.assertEqual(track.follow_portal(self.frame), action)
        self.assertEqual(track.follow(self.frame, walking=True), action)
        self.assertTrue(track.crossing)
        track.lock(self.frame, 766, 55, '战斗门')
        with patch.object(track, '_locate', return_value=(1,766,55,1)), patch.object(
                hotel_door, '_marker', return_value=True):
            self.assertEqual(track.follow(self.frame, walking=True), action)
            self.assertTrue(track.crossing)
        self.frame[676:700,659:671] = 0
        self.assertIsNone(track.follow_portal(self.frame))  # 无左侧亮缝

    def test_stall_requires_static_textured_sides_and_threshold(self):
        from src.daily_flow.modules.hotel import _PortalMotion
        motion = _PortalMotion()
        portal = (760,650,210)
        self.assertFalse(motion.stalled(self.frame, portal, 0))
        self.assertFalse(motion.stalled(self.frame, portal, 1.2))
        self.frame[370:600,::8] = 160
        self.assertFalse(motion.stalled(self.frame, portal, 2.4))
        self.assertFalse(motion.stalled(self.frame, (760,690,210), 3.6))
        self.assertFalse(motion.stalled(self.frame, (760,690,210), 4.1))
        self.assertTrue(motion.stalled(self.frame, (760,690,210), 4.8))
        track = hotel_door.DoorTrack(compensate=True)
        track.kind = '战斗门'
        track.portal = portal
        self.assertEqual(track._portal_direction()[1], 'w')
        track.correct_stall = True
        self.assertEqual(track._portal_direction()[1], 'd')
        track.portal = (720,650,210)
        self.assertEqual(track._portal_direction()[1], 'w')

    def test_aligned_floor_glow_crosses_after_marker_leaves_top(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack(compensate=True)
        track.lock(self.frame,775,58,'战斗门')
        track.close_approach = True
        self.frame[667:800,722:827] = (60,142,195)
        with patch.object(track,'_locate',return_value=None), patch.object(hotel_door,'monotonic',return_value=10):
            self.assertEqual(track.follow(self.frame,walking=True), ('靠近战斗门','w'))
            self.assertEqual(track.portal, (774,667,210))
            self.assertTrue(track.crossing)
            track.begin_crossing()
            rival = self.frame.copy()
            rival[667:800,1122:1227] = (60,142,195)
            self.assertIsNone(track.follow(rival, walking=True))
            self.assertEqual(track.reason, '门槛不唯一')
        self.frame[610:980] = 0
        with patch.object(hotel_door,'monotonic',return_value=10.7):
            self.assertIsNone(track.follow(self.frame,walking=True))
            changed = self.frame.copy()
            changed[290:325,:310] = 0
            self.assertIsNone(track.follow(changed,walking=True))
        with patch.object(hotel_door,'monotonic',return_value=10.86):
            self.assertIsNone(track.follow(self.frame,walking=True))

    def test_floor_glow_requires_near_lock_dark_sides_and_single_target(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack(compensate=True)
        track.lock(self.frame,775,58,'战斗门')
        self.frame[667:800,722:827] = (60,142,195)
        self.assertIsNone(track.follow_portal(self.frame))
        track.close_approach = True
        self.frame[667:800,832:882] = 150
        self.assertIsNone(track.follow_portal(self.frame))
        self.frame[667:800,832:882] = 0
        self.frame[667:800,1100:1205] = (60,142,195)
        self.assertIsNone(track.follow_portal(self.frame))
        self.frame[667:800,1100:1205] = 0
        self.assertEqual(track.follow_portal(self.frame), ('靠近战斗门','w'))
        self.assertFalse(track.crossing)
        self.assertEqual(track.follow(self.frame,walking=True), ('靠近战斗门','w'))
        self.assertTrue(track.crossing)

    def test_fragmented_light_needs_tall_edge_and_two_separate_patches(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack(compensate=True)
        track.lock(self.frame,683,59,'战斗门')
        track.close_approach = True
        self.frame[336:610,505:515] = (38,90,132)
        self.frame[769:807,565:578] = (60,142,195)
        self.assertIsNone(track.follow_portal(self.frame))
        self.frame[816:852,626:639] = (60,142,195)
        self.assertEqual(track.follow_portal(self.frame), ('横移对准门洞','a'))
        self.assertIsNone(track.follow(self.frame,walking=True))
        self.task.ocr.return_value = []
        with patch.object(track, '_locate', side_effect=AssertionError('门槛坐标不能用作门标')):
            self.assertIsNone(hotel_door.door_action(self.frame,self.task,verified_prompt=True,track=track))
        self.frame[336:610,505:515] = 0
        self.assertIsNone(track.follow_portal(self.frame))

    def test_walking_marker_hands_off_to_threshold_without_extending_deadline(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack(compensate=True)
        track.lock(self.frame,721,55,'战斗门')
        track.close_approach = True
        self.frame[394:486,572:582] = (38,90,132)
        self.frame[656:754,738:777] = (60,142,195)
        with patch.object(track,'_locate',return_value=None), patch.object(hotel_door,'monotonic',return_value=1):
            self.assertEqual(track.follow(self.frame,walking=True), ('靠近战斗门','w'))
            self.assertEqual(track.portal,(677,656,200))
        with patch.object(hotel_door,'monotonic',return_value=3.3):
            self.assertIsNone(track.follow(self.frame,walking=True))
        track.portal = None
        track.x, track.y = 721,55
        self.frame[394:486,1040:1050] = (38,90,132)
        self.frame[656:754,1206:1245] = (60,142,195)
        with patch.object(track,'_locate',return_value=None):
            self.assertIsNone(track.follow(self.frame,walking=True))
        self.frame[290:325,:310] = 0
        self.assertIsNone(track.follow(self.frame,walking=True))

    def test_lit_floor_below_threshold_is_not_a_door_panel(self):
        self.frame[394:486,572:582] = (38,90,132)
        self.frame[656:754,738:777] = (60,142,195)
        self.frame[625:810,512:562] = 150
        self.assertEqual(list(hotel_door._threshold_openings(self.frame)), [(677,656,200)])
        self.frame[445:625,512:562] = 150
        self.assertEqual(list(hotel_door._threshold_openings(self.frame)), [])

    def test_split_door_occluded_top_and_floor_at_room_two(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack(compensate=True)
        track.lock(self.frame,719,63,'战斗门')
        self.frame[379:517,550:558] = (38,90,132)
        self.frame[706:814,646:676] = (60,142,195)
        self.frame[718:839,714:773] = (60,142,195)
        self.assertIsNone(track.follow_portal(self.frame))  # 未靠近时不能只凭地面金光起步
        track.close_approach = True
        track.portal = (675,182,183)
        track.x, track.y = track.portal[:2]
        for _ in range(3):
            self.assertEqual(track.follow_portal(self.frame), ('靠近战斗门','w'))
        self.assertEqual(track.portal, (663,718,219))
        self.assertEqual(track.follow(self.frame, walking=True), ('靠近战斗门','w'))
        self.frame[379:517,550:558] = 0
        self.assertIsNone(track.follow(self.frame, walking=True))
        self.assertIsNone(track.follow_portal(self.frame))
        self.frame[379:517,550:558] = (38,90,132)
        self.frame[445:805,778:828] = 140
        self.assertIsNone(track.follow_portal(self.frame))
        self.frame[445:805,778:828] = 0
        self.frame[610:980] = 0
        self.assertIsNone(track.follow_portal(self.frame))

    def test_wrong_or_ambiguous_portal_never_takes_over(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack(compensate=True)
        track.lock(self.frame,691,56,'补给门')
        self.draw_opening(1130,120,270)
        self.assertIsNone(track.follow_portal(self.frame))
        self.draw_opening(710,120,270)
        self.assertIsNone(track.follow_portal(self.frame))
        self.assertEqual(track.x,691)

    def test_left_battle_label_survives_pre_turn_recheck(self):
        self.tracking_hud()
        word = self.marker(336)
        word.x = 336-240-20
        self.task.ocr.side_effect = lambda frame,**kw: [word] if frame.shape[:2] == (360,380) else []
        track = hotel_door.DoorTrack(compensate=True)
        for _ in range(2):
            self.assertEqual(hotel_door.door_action(self.frame,self.task,verified_prompt=True,track=track),
                             ('对准战斗门','left'))
        self.assertEqual(track.follow(self.frame), ('对准战斗门','left'))

    def test_left_curtain_needs_independent_marks_and_unique_base(self):
        self.frame[444:455,299:373] = (60,142,195)
        self.assertIsNone(hotel_door.left_curtain(self.frame))
        for y in (349,380,420):
            self.frame[y:y+12,330:336] = (60,142,195)
        self.assertEqual(hotel_door.left_curtain(self.frame), (336,444))
        self.frame[:,499:573] = self.frame[:,299:373]
        self.assertIsNone(hotel_door.left_curtain(self.frame))

    def test_left_supply_curtain_needs_label_and_stable_room(self):
        import cv2
        self.tracking_hud()
        self.frame[290:325,:310] = 0
        self.frame[450:457,370:425] = (60,142,195)
        cv2.putText(self.frame,'S', (385,290), cv2.FONT_HERSHEY_SIMPLEX,.65,(255,255,255),2)
        self.task.ocr.side_effect = lambda frame, **kw: (
            [SimpleNamespace(name='补给商店',x=30,y=130,width=80,height=24)]
            if frame.shape[:2] == (360,1560) else [])
        track = hotel_door.DoorTrack(compensate=True)
        track.prompt_missing = True
        self.assertIsNone(hotel_door.door_action(self.frame,self.task,verified_prompt=True,track=track))
        for y in (360,392,426):
            self.frame[y:y+17,385:390] = (60,142,195)
        for _ in range(2):
            self.assertEqual(hotel_door.door_action(self.frame,self.task,verified_prompt=True,track=track),
                             ('对准补给门','left'))
        self.frame[145:185,:180] = 0
        self.assertIsNone(track.follow(self.frame))

    def test_other_exit_requires_matching_text_and_visible_door(self):
        import cv2
        for label, kind in [('随机事件','事件门'),('首领战斗','首领门'),('补给商店','补给门')]:
            with self.subTest(label=label):
                self.frame[:] = 0
                self.tracking_hud()
                self.task.ocr.side_effect = lambda frame, **kw: (
                    [SimpleNamespace(name=label,x=600,y=110,width=80,height=24)]
                    if frame.shape[1] == 1560 and frame.shape[0] == 360 else [])
                cv2.putText(self.frame,'S', (950,268), cv2.FONT_HERSHEY_SIMPLEX,.65,(255,255,255),2)
                track = hotel_door.DoorTrack()
                self.assertIsNone(hotel_door.door_action(self.frame,self.task,track=track))
                self.draw_opening(960,294,98)
                if kind == '补给门':
                    merchant = hotel_door.DoorTrack()
                    merchant.in_shop_room = True
                    self.assertIsNone(hotel_door.door_action(self.frame,self.task,track=merchant))
                    self.assertEqual(merchant.door_counts, (0,0))
                for _ in range(2):
                    self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track),
                                     ('靠近'+kind, 'w'))
                self.frame[460:] = 0
                self.assertIsNone(track.follow(self.frame,walking=True))

    def test_two_distinct_supply_doors_lock_nearest_even_if_order_changes(self):
        self.tracking_hud()
        self.draw_opening(956, 310, 90)
        self.draw_opening(1340, 310, 90)
        words = [self.marker(x,'补给商店') for x in (1340,956)]
        self.task.ocr.side_effect = lambda frame,**kw: words if frame.shape[0]==360 else []
        track = hotel_door.DoorTrack()
        for _ in range(2):
            self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track), ('靠近补给门','w'))
            self.assertEqual(track.x,956)
            words.reverse()

    def test_follow_portal_detects_glowing_near_door_and_steers_right_past_panel(self):
        self.tracking_hud()
        # 构造贴脸右侧金色光幕（中心 1130，宽 300）：顶部亮沿 + 双侧木框 + 底部金色光雾
        self.frame[72:96, 980:1280] = (60, 110, 155)
        self.frame[120:260, 950:980] = self.frame[120:260, 1280:1310] = (20, 45, 115)
        self.frame[480:820, 1000:1260] = (80, 145, 190)
        portal = hotel_door.find_near_portal(self.frame)
        self.assertIsNotNone(portal)
        self.assertAlmostEqual(portal[0], 1130, delta=15)
        track = hotel_door.DoorTrack()
        # 光幕偏右 (1130 vs target ~765) -> 应要求向右转对准光幕
        self.assertEqual(track.follow_portal(self.frame), ('对准近门光幕', 'right_small'))
        # 把整扇光幕左移到人物正前方 (~765) -> 应直接下发前进 'w'
        centered = self.frame.copy()
        centered[:, 320:] = np.roll(centered[:, 320:], -365, axis=1)
        self.assertEqual(track.follow_portal(centered), ('靠近战斗门', 'w'))
        self.assertIsNone(track.follow_portal(np.maximum(centered, self.frame)))

    def test_iv_glyph_and_room_evidence_iv_vs_v(self):
        gold = (167, 229, 241)
        white_hud = (200, 210, 215)
        f = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        f[248:265, 236:239] = white_hud
        for i in range(10):
            top = 248 + (i // 2)
            f[top:top + 8, 244 + i] = white_hud
            f[top:top + 8, 263 - i] = white_hud
        self.assertTrue(hotel_door._iv_glyph(f))
        f[248:265, 236:239] = 30
        self.assertFalse(hotel_door._iv_glyph(f))
        f[245:268, 232:266] = (240, 240, 240)
        self.assertFalse(hotel_door._iv_glyph(f))
        # room_evidence: IV glyph + IIV noise resolves to IV; V with IV glyph returns None
        f[245:268, 232:266] = 30
        f[248:265, 236:239] = gold
        for i in range(10):
            top = 248 + (i // 2)
            f[top:top + 8, 244 + i] = gold
            f[top:top + 8, 263 - i] = gold
        words = {
            (30, 108, 395, 281): ('1/12', '进度', '100', '辉煌岁月层级难度IIV'),
            (28, 235, 410, 280): ('辉煌岁月层级难度V',),
            (30, 240, 290, 275): ('辉煌岁月层级难度IIV',),
        }
        with patch.object(hotel_door, '_read', side_effect=lambda _f, _t, *r: words.get(r, ())):
            self.assertEqual(hotel_door.room_evidence(f, self.task), ((1, 12), 'IV'))
        words[(30, 108, 395, 281)] = ('1/12', '进度', '100', '辉煌岁月层级难度V')
        words[(30, 240, 290, 275)] = ('辉煌岁月层级难度V',)
        with patch.object(hotel_door, '_read', side_effect=lambda _f, _t, *r: words.get(r, ())):
            self.assertEqual(hotel_door.room_evidence(f, self.task), ((1, 12), None))
        f[245:268, 232:266] = 30
        with patch.object(hotel_door, '_read', side_effect=lambda _f, _t, *r: words.get(r, ())):
            self.assertEqual(hotel_door.room_evidence(f, self.task), ((1, 12), 'V'))

    def test_skin_tone_rejected_in_floor_portals_and_threshold_openings(self):
        skin = (95, 125, 175)  # BGR: r-g=50, g-b=30 (pinkish skin, g-b < r-g)
        gold = (60, 142, 195)  # BGR: r-g=53, g-b=82 (yellow-gold, g-b >= r-g)
        for color, expected in ((skin, False), (gold, True)):
            with self.subTest(color=color):
                f = np.full((1080, 1920, 3), 25, dtype=np.uint8)
                f[700:785, 730:910] = color
                if expected:
                    self.assertTrue(list(hotel_door._floor_portals(f)))
                    self.assertTrue(list(hotel_door._threshold_openings(f, floor_only=True)))
                else:
                    self.assertEqual(list(hotel_door._floor_portals(f)), [])
                    self.assertEqual(list(hotel_door._threshold_openings(f, floor_only=True)), [])

    def test_in_doorway_threshold_bottom_and_slanted_right_edge(self):
        gold = (60, 142, 195)
        skin = (95, 125, 175)
        f = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        f[100:450, 420:900] = 75
        f[780:1080, 320:620] = gold
        self.assertEqual(hotel_door._in_doorway_threshold(f), (720, 920, 420))
        f2 = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        f2[100:450, 420:900] = 75
        for row in range(20, 300):
            col = 760 + (row // 8)
            f2[row, col:col + 10] = gold
        f2[10:90, 520:640] = gold
        self.assertEqual(hotel_door._in_doorway_threshold(f2), (720, 920, 420))
        f3 = f2.copy()
        f3[20:300, 720:980] = 30
        for row in range(20, 300):
            col = 760 + (row // 8)
            f3[row, col:col + 10] = skin
        self.assertIsNone(hotel_door._in_doorway_threshold(f3))
        f4 = f2.copy()
        f4[200:750, 100:350] = 80
        self.assertIsNone(hotel_door._in_doorway_threshold(f4))

    def test_follow_portal_and_follow_allow_610_and_upper_doorway_fallback(self):
        track = hotel_door.DoorTrack(compensate=True)
        track.kind = '战斗门'
        track.close_approach = True
        hud_frame = self.frame.copy()
        rng = np.random.RandomState(0)
        for box in ((30, 108, 395, 281), (20, 280, 510, 335)):
            x1, y1, x2, y2 = box
            hud_frame[y1:y2, x1:x2] = rng.randint(40, 220, (y2 - y1, x2 - x1, 3), dtype=np.uint8)
        track.hud = tuple(line[4:-4, 4:-4] for line in track._hud(hud_frame))
        with (patch.object(hotel_door, 'find_near_portal', return_value=None),
              patch.object(hotel_door, '_lit_portal', return_value=None),
              patch.object(hotel_door, '_in_doorway_threshold', return_value=(720, 920, 420))):
            for portal in ((715, 680, 410), (691, 26, 284)):
                with self.subTest(portal=portal):
                    track.portal = portal
                    track.x, track.y = portal[:2]
                    self.assertEqual(track.follow_portal(hud_frame), ('靠近战斗门', 'w'))
        track.portal = (691, 26, 284)
        track.x, track.y = 691, 26
        track.portal_until = hotel_door.monotonic() + 5.0
        with (patch.object(hotel_door, '_portal', return_value=None),
              patch.object(hotel_door, '_lit_portal', return_value=None),
              patch.object(hotel_door, '_gold_openings', return_value=()),
              patch.object(track, '_continue_threshold', return_value=None),
              patch.object(hotel_door, '_in_doorway_threshold', return_value=(720, 920, 420))):
            self.assertEqual(track.follow(hud_frame, walking=True), ('靠近战斗门', 'w'))

    def test_portal_aim_and_strafe_preserve_portal_until(self):
        self.assertEqual(hotel_door.portal_aim((705, 15, 284), compensate=True), 775)
        self.assertEqual(hotel_door.portal_aim((705, 15, 200), compensate=True),
                         hotel_door.aim_x_for(65))
        track = hotel_door.DoorTrack(compensate=True)
        track.kind = '战斗门'
        track.portal = (857, 655, 276)
        track.portal_until = 0.0
        self.assertEqual(track._portal_direction(walking=False), ('横移对准门洞', 'd'))
        self.assertGreater(track.portal_until, hotel_door.monotonic())

    def test_close_top_lintel_portal_keeps_walking_without_whip(self):
        # 复现 06:59:47-49 3/12 补给门：门洞 (768,610) 与门楣 (734,157,175)/(717,120,213) 切换时
        # 轻微偏移不应触发 left_small 甩进左开门扇；明显偏移 (680,94,246) 仍温和微调。
        track = hotel_door.DoorTrack(compensate=True)
        track.kind = '补给门'
        track.portal = (734, 157, 175)
        self.assertEqual(track._portal_direction(walking=False), ('靠近补给门', 'w'))
        track.portal = (717, 120, 213)
        self.assertEqual(track._portal_direction(walking=False), ('靠近补给门', 'w'))
        track.portal = (680, 94, 246)
        self.assertEqual(track._portal_direction(walking=False), ('对准近门光幕', 'left_small'))

    def test_grappled_battle_door_requires_marker_and_gold_below(self):
        f = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        f[105:130, 840:860] = (200, 200, 200)
        f[115:135, 842:858] = (120, 90, 190)
        self.assertIsNone(hotel_door._grappled_battle_door(f, 851, 149))
        f[340:420, 810:890] = (60, 142, 195)
        self.assertEqual(hotel_door._grappled_battle_door(f, 851, 149), (851, 149))

    def test_single_edge_with_split_floor_mist_picks_farthest_span(self):
        self.frame[336:430, 327:331] = (38, 90, 132)
        self.frame[778:924, 384:558] = (60, 142, 195)
        self.frame[788:875, 527:619] = (60, 142, 195)
        self.frame[769:856, 711:782] = (60, 142, 195)
        self.frame[778:924, 334:379] = 150
        self.assertEqual(list(hotel_door._threshold_openings(self.frame)), [(555, 769, 453)])
        self.assertEqual(hotel_door.find_near_portal(self.frame, threshold=True), (555, 769, 453))
        self.frame[336:430, 1180:1184] = (38, 90, 132)
        self.frame[769:856, 1280:1360] = (60, 142, 195)
        self.assertIsNone(hotel_door.find_near_portal(self.frame, threshold=True))

    def test_pinched_floor_glow_merges_with_small_close_kernel(self):
        self.frame[681:748, 752:792] = (60, 142, 195)
        self.frame[682:755, 794:846] = (60, 142, 195)
        self.frame[748:772, 752:846] = (60, 142, 195)
        self.frame[681:772, 792:794] = 0
        corner = ((np.arange(752, 792)[None, :] < 760)
                  & (np.arange(681, 772)[:, None] > 730))
        self.frame[681:772, 752:792][corner] = 0
        self.assertEqual(list(hotel_door._threshold_openings(self.frame, floor_only=True)), [(799, 681, 210)])

    def test_open_double_doorway_handoff_and_in_doorway_left_jamb(self):
        gold = (55, 115, 165)
        skin = (95, 125, 175)
        base = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        base[105:130, 570:735] = gold
        base[105:330, 565:585] = gold
        base[130:400, 585:735] = 50
        self.assertEqual(list(hotel_door._open_double_doorways(base)), [(650, 650, 210)])
        self.assertEqual(list(hotel_door._threshold_openings(base)), [(650, 650, 210)])
        self.assertEqual(hotel_door.find_near_portal(base, threshold=True), (650, 650, 210))
        self.assertEqual(list(hotel_door._threshold_openings(base, floor_only=True)), [])

        # Handoff from clipped top-edge battle label (728, 21) via follow / follow_portal
        hud_frame = base.copy()
        rng = np.random.RandomState(7)
        for box in ((30, 108, 395, 281), (20, 280, 510, 335)):
            x1, y1, x2, y2 = box
            hud_frame[y1:y2, x1:x2] = rng.randint(40, 220, (y2 - y1, x2 - x1, 3), dtype=np.uint8)
        track = hotel_door.DoorTrack(compensate=True)
        track.kind = '战斗门'
        track.x, track.y = 728, 21
        track.scale = 1
        track.close_approach = True
        track.hud = tuple(line[4:-4, 4:-4] for line in track._hud(hud_frame))
        with patch.object(track, '_locate', return_value=None):
            self.assertEqual(track.follow(hud_frame, walking=True), ('靠近战斗门', 'w'))
        track.portal = None
        track.x, track.y = 728, 21
        self.assertEqual(track.follow_portal(hud_frame), ('横移对准门洞', 'a'))

        shifted = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        shifted[105:130, 609:774] = gold
        shifted[105:330, 604:624] = gold
        shifted[130:400, 624:774] = 50
        for box in ((30, 108, 395, 281), (20, 280, 510, 335)):
            x1, y1, x2, y2 = box
            shifted[y1:y2, x1:x2] = hud_frame[y1:y2, x1:x2]
        track.portal = None
        track.x, track.y = 747, 26
        self.assertEqual(track.follow_portal(shifted), ('靠近战斗门', 'w'))

        # Negative rejections for _open_double_doorways
        bright_panel = base.copy()
        bright_panel[150:600, 440:555] = 150
        self.assertEqual(list(hotel_door._open_double_doorways(bright_panel)), [])

        reddish = base.copy()
        reddish[105:130, 570:735] = skin
        reddish[105:330, 565:585] = skin
        self.assertEqual(list(hotel_door._open_double_doorways(reddish)), [])

        no_jamb = base.copy()
        no_jamb[130:330, 565:585] = 30
        self.assertEqual(list(hotel_door._open_double_doorways(no_jamb)), [])

        # High arch below a bright skylight (ly=31 < 40) must be rejected; dark overhead stays valid.
        high_dark = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        high_dark[31:60, 590:930] = gold
        high_dark[31:260, 585:605] = gold
        high_dark[60:340, 605:930] = 35
        self.assertEqual(list(hotel_door._open_double_doorways(high_dark)), [(757, 650, 385)])

        high_skylight = high_dark.copy()
        high_skylight[0:26, 604:918] = (210, 225, 235)
        self.assertEqual(list(hotel_door._open_double_doorways(high_skylight)), [])

        touching_skylight = high_dark.copy()
        touching_skylight[0:26, 604:918] = (140, 175, 200)
        self.assertEqual(list(hotel_door._open_double_doorways(touching_skylight)), [])

        two_doors = base.copy()
        two_doors[105:130, 970:1135] = gold
        two_doors[105:330, 965:985] = gold
        two_doors[130:400, 985:1135] = 50
        self.assertIsNone(hotel_door.find_near_portal(two_doors, threshold=True))

        # _in_doorway_threshold left-jamb fallback when lintel scrolls above y=0
        jamb = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        jamb[0:300, 500:520] = gold
        jamb[100:500, 540:780] = 65
        self.assertEqual(hotel_door._in_doorway_threshold(jamb), (720, 920, 420))

        no_strong = jamb.copy()
        no_strong[0:150, 500:520] = (60, 80, 110)
        self.assertIsNone(hotel_door._in_doorway_threshold(no_strong))

        bright_right = jamb.copy()
        bright_right[100:650, 810:990] = 150
        self.assertIsNone(hotel_door._in_doorway_threshold(bright_right))

    def test_four_char_label_wide_template_and_top_edge_y_zero_lock(self):
        import cv2
        self.tracking_hud()
        track = hotel_door.DoorTrack(compensate=True)
        # Top-edge lock (y=3 < 54) must not crash with negative slice bounds
        cv2.putText(self.frame, 'BT', (994, 20), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 2)
        track.lock(self.frame, 1009, 3, '战斗门')
        self.assertEqual(track.mark_y_offset, 3)
        self.assertGreater(track.mark.shape[0], 20)
        self.assertEqual(track.half_w, 34)

        # Four-char label uses wider template (half_w=52)
        f = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        cv2.putText(f, 'SHOP', (1062, 495), cv2.FONT_HERSHEY_SIMPLEX, .7, (255, 255, 255), 2)
        track.lock(f, 1100, 476, '补给门')
        self.assertEqual(track.half_w, 52)
        self.assertIsNotNone(track._locate(f, 80))

        # Ignore a 0.74 noise peak when winner is ~1.0, still reject rival within 0.12 of winner
        rng = np.random.RandomState(3)
        bg = rng.randint(15, 35, (1080, 1920, 3), dtype=np.uint8)
        tpl = np.full((24, 52), 20, dtype=np.uint8)
        cv2.putText(tpl, 'AB', (8, 19), cv2.FONT_HERSHEY_SIMPLEX, .7, 240, 2)
        bg[220:244, 934:986] = tpl[:, :, None]
        track2 = hotel_door.DoorTrack(compensate=True)
        track2.lock(bg, 960, 220, '补给门')
        # Add a weaker 0.74-like partial match far away
        fake_tpl = np.clip(tpl.astype(np.float32) * 0.6, 0, 255).astype(np.uint8)
        bg[220:244, 700:752] = fake_tpl[:, :, None]
        with patch.object(cv2, 'matchTemplate', side_effect=lambda area, t, m: (
                np.where((np.arange(area.shape[0] - t.shape[0] + 1)[:, None] == 20)
                         & (np.arange(area.shape[1] - t.shape[1] + 1)[None, :] == 200), 0.98,
                         np.where((np.arange(area.shape[0] - t.shape[0] + 1)[:, None] == 20)
                                  & (np.arange(area.shape[1] - t.shape[1] + 1)[None, :] == 40), 0.74, 0.1)).astype(np.float32))):
            res = track2._locate(bg, 200)
            self.assertIsNotNone(res)
            self.assertAlmostEqual(res[0], 0.98, places=2)
        with patch.object(cv2, 'matchTemplate', side_effect=lambda area, t, m: (
                np.where((np.arange(area.shape[0] - t.shape[0] + 1)[:, None] == 20)
                         & (np.arange(area.shape[1] - t.shape[1] + 1)[None, :] == 200), 0.95,
                         np.where((np.arange(area.shape[0] - t.shape[0] + 1)[:, None] == 20)
                                  & (np.arange(area.shape[1] - t.shape[1] + 1)[None, :] == 40), 0.88, 0.1)).astype(np.float32))):
            track2.reason = ''
            self.assertIsNone(track2._locate(bg, 200))
            self.assertEqual(track2.reason, '门标不唯一')

    def test_ocr_authoritative_resync_when_single_door_template_drifts(self):
        self.tracking_hud()
        self.frame[209:224, 942:960] = (200, 120, 80)
        self.frame[225:238, 942:960] = 210
        self.frame[211:220, 991:1002] = (155, 55, 120)
        track = hotel_door.DoorTrack(compensate=True)
        track.lock(self.frame, 951, 250, '补给门')
        track.review_choice = False
        word = SimpleNamespace(name='补给商店', x=951 - 320 - 40, y=250 - 140, width=80, height=24)
        self.task.ocr.side_effect = lambda frame, **kw: [word] if frame.shape[:2] == (360, 1560) else []
        def fail_follow(frame, **kw):
            track.reason = '门标不唯一'
            return None
        with patch.object(track, 'follow', side_effect=fail_follow):
            action = hotel_door.door_action(self.frame, self.task, verified_prompt=True, track=track)
        self.assertEqual(action, ('对准补给门', 'right_small'))
        self.assertEqual(track.door_stage, '同门模板重校准')

    def test_low_and_top_edge_door_labels_detected_with_compensate(self):
        self.tracking_hud()
        # Low door label (y=476)
        self.frame[435:452, 1085:1115] = (200, 120, 80)
        self.frame[453:468, 1085:1115] = 210
        self.frame[438:450, 1135:1150] = (155, 55, 120)
        low_word = SimpleNamespace(name='补给商店', x=1100 - 320 - 40, y=476 - 420, width=80, height=24)
        self.task.ocr.side_effect = lambda frame, **kw: [low_word] if frame.shape[:2] == (160, 1560) else []
        track_low = hotel_door.DoorTrack(compensate=True)
        self.assertEqual(hotel_door.door_action(self.frame, self.task, verified_prompt=True, track=track_low)[0], '对准补给门')
        self.assertEqual((track_low.x, track_low.y), (1100, 476))

        # Top-edge door label (y=3)
        self.frame[:] = 0
        self.tracking_hud()
        self.frame[230:255, 975:1045] = (60, 142, 195)
        self.frame[75:105, 990:1030] = (60, 142, 195)
        top_word = SimpleNamespace(name='战斗', x=1009 - 240 - 23, y=3, width=46, height=26)
        self.task.ocr.side_effect = lambda frame, **kw: [top_word] if frame.shape[:2] == (140, 1440) else []
        track_top = hotel_door.DoorTrack(compensate=True)
        with patch.object(hotel_door, '_curtain_under_label', return_value=True):
            action = hotel_door.door_action(self.frame, self.task, verified_prompt=True, track=track_top)
        self.assertIsNotNone(action)
        self.assertEqual((track_top.kind, track_top.x, track_top.y), ('战斗门', 1009, 3))

    def test_iv_glyph_gold_isolation_under_white_icon_and_negative_white_bar(self):
        gold = (167, 229, 241)
        white_icon = (254, 250, 254)
        f = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        # 白色世界图标盖在 IV 背景上
        f[245:268, 232:262] = white_icon
        f[250:266, 238:241] = gold
        for i in range(10):
            top = 250 + (i // 2)
            f[top:top + 8, 243 + i] = gold
            f[top:top + 8, 256 - i] = gold
        self.assertTrue(hotel_door._iv_glyph(f))
        words = {
            (30, 108, 395, 281): ('4/12', '进度', '650', '辉煌岁月层级难度'),
            (28, 235, 410, 280): ('辉煌岁月层级难度V',),
            (30, 240, 290, 275): ('辉煌岁月层级难度V',),
            (26, 235, 410, 280): ('辉煌岁月层级难度IV',),
        }
        with patch.object(hotel_door, '_read', side_effect=lambda _f, _t, *r: words.get(r, ())):
            self.assertEqual(hotel_door.room_evidence(f, self.task), ((4, 12), 'IV'))

        # 对抗用例：真实金色 V + 左侧白色竖线，绝不可误判为 IV
        f_v = np.full((1080, 1920, 3), 25, dtype=np.uint8)
        f_v[248:266, 236:239] = white_icon
        for i in range(10):
            top = 250 + (i // 2)
            f_v[top:top + 8, 243 + i] = gold
            f_v[top:top + 8, 256 - i] = gold
        self.assertFalse(hotel_door._iv_glyph(f_v))

    def test_room_prompt_accepts_dropped_one_and_second_line_reward_prompt(self):
        self.words[(30, 108, 395, 281)] = ('进度', '5/12', '850', '辉煌岁月层级难度IV')
        self.words[(20, 280, 510, 335)] = ('选择扇门进入下一房间',)
        self.assertTrue(hotel_door.room_prompt(self.frame, self.task, progress=(5, 12)))
        self.assertFalse(hotel_door.room_prompt(self.frame, self.task, progress=(12, 12)))

        # 第一行完全被遮挡，但第二行有通关可选奖励提示
        self.words[(20, 280, 510, 335)] = ('F钩索',)
        self.words[(65, 316, 380, 364)] = ('(可选)消耗精力换取奖励',)
        self.assertTrue(hotel_door.room_prompt(self.frame, self.task, progress=(5, 12)))
        self.assertFalse(hotel_door.room_prompt(self.frame, self.task, progress=(12, 12)))

        # 补给房第二行仅有「恢复生命值」而无选门第一行时仍不得误判
        self.words[(65, 316, 380, 364)] = ('恢复生命值',)
        self.assertFalse(hotel_door.room_prompt(self.frame, self.task, progress=(5, 12)))

    def test_door_action_sets_occluded_hint_for_reward_and_hard_door(self):
        self.tracking_hud()
        # 奖励在右、困难门在左 -> 建议向 'd' 侧移错开
        self.task.ocr.side_effect = lambda frame, **kw: (
            [
                SimpleNamespace(name='战斗·困难', x=1067 - 320, y=307 - 140, width=64, height=18),
                SimpleNamespace(name='住宿激励', x=1350 - 320, y=332 - 140, width=87, height=32),
            ]
            if frame.shape[:2] == (360, 1560) else []
        )
        track = hotel_door.DoorTrack(compensate=True)
        self.assertIsNone(hotel_door.door_action(self.frame, self.task, verified_prompt=True, track=track))
        self.assertEqual(track.occluded_hint, 'd')

        # 奖励在左、困难门在右 -> 建议向 'a' 侧移错开
        self.task.ocr.side_effect = lambda frame, **kw: (
            [
                SimpleNamespace(name='住宿激励', x=980 - 320, y=332 - 140, width=87, height=32),
                SimpleNamespace(name='战斗·困难', x=1310 - 320, y=307 - 140, width=64, height=18),
            ]
            if frame.shape[:2] == (360, 1560) else []
        )
        track2 = hotel_door.DoorTrack(compensate=True)
        self.assertIsNone(hotel_door.door_action(self.frame, self.task, verified_prompt=True, track=track2))
        self.assertEqual(track2.occluded_hint, 'a')

    def test_open_single_leaf_doorway_cool_corridor_handoff(self):
        def make_doorway(*, x1=586, x2=794, side_bgr=(18, 28, 55), inter_bgr=(50, 54, 56),
                         top_bgr=(24, 30, 38), with_mist=True):
            f = np.full((1080, 1920, 3), (40, 65, 98), dtype=np.uint8)
            f[150:600, max(0, x1 - 160):x1] = side_bgr
            f[150:600, x2:min(1920, x2 + 60)] = side_bgr
            f[0:90, x1:x2] = top_bgr
            f[150:560, x1:x2] = inter_bgr
            if with_mist:
                # 门框内沿金色流光
                f[480:640, x1 - 6:x1 + 6] = (60, 165, 220)
                f[520:660, x2 - 6:x2 + 6] = (70, 150, 200)
                f[110:150, x2 - 40:x2 - 4] = (80, 120, 155)
            return f

        door = make_doorway()
        self.assertEqual(hotel_door._in_doorway_threshold(door), (690, 650, 228))
        # Negative: cool sides (not warm wooden frame/leaf)
        self.assertIsNone(hotel_door._in_doorway_threshold(make_doorway(side_bgr=(40, 42, 45))))
        # Negative: bright interior or bright lintel
        self.assertIsNone(hotel_door._in_doorway_threshold(make_doorway(inter_bgr=(130, 132, 135))))
        self.assertIsNone(hotel_door._in_doorway_threshold(make_doorway(top_bgr=(90, 95, 100))))
        # Negative: missing golden/warm mist around inner edges
        self.assertIsNone(hotel_door._in_doorway_threshold(make_doorway(with_mist=False)))
        # Negative: two distinct candidate doorways
        two = make_doorway(x1=420, x2=620)
        two[150:600, 960:1120] = (18, 28, 55)
        two[150:600, 1320:1380] = (18, 28, 55)
        two[0:90, 1120:1320] = (24, 30, 38)
        two[150:560, 1120:1320] = (50, 54, 56)
        two[480:640, 1114:1126] = (60, 165, 220)
        two[520:660, 1314:1326] = (70, 150, 200)
        self.assertIsNone(hotel_door._in_doorway_threshold(two))

        # Full handoff from close portal=(797, 610, 210) -> follow_portal & follow(walking=True)
        track = hotel_door.DoorTrack(compensate=True)
        track.kind = '战斗门'
        track.close_approach = True
        track.portal = (797, 610, 210)
        track.portal_until = hotel_door.monotonic() + 2.5
        track.x, track.y = 797, 610
        with (patch.object(track, '_hud_matches', return_value=True),
              patch.object(hotel_door, 'find_near_portal', return_value=None),
              patch.object(hotel_door, '_lit_portal', return_value=None),
              patch.object(hotel_door, '_threshold_openings', return_value=[])):
            self.assertEqual(track.follow_portal(door), ('靠近战斗门', 'w'))
            self.assertEqual(track.portal, (690, 650, 228))
            self.assertEqual(track.follow(door, walking=True), ('靠近战斗门', 'w'))

    def test_wide_floor_portal_and_walking_continuation(self):
        # 复现 2/12 贴近宽敞双开门时门槛金雾宽度达到 ~486px（超过旧上限 395px）
        f = np.full((1080, 1920, 3), 45, dtype=np.uint8)
        f[805:950, 505:991] = (40, 165, 225)
        f[958:1005, 460:1036] = 65
        f[500:650, 688:808] = 55
        f[655:805, 470:500] = 50
        f[655:805, 996:1026] = 50
        self.assertEqual(list(hotel_door._floor_portals(f)), [(748, 805, 486)])
        self.assertEqual(hotel_door.find_near_portal(f, threshold=True), (748, 805, 486))

        track = hotel_door.DoorTrack(compensate=True)
        track.kind = '战斗门'
        track.close_approach = True
        track.portal = (880, 719, 329)
        track.portal_until = hotel_door.monotonic() + 2.5
        track.x, track.y = 880, 719
        with (patch.object(track, '_hud_matches', return_value=True),
              patch.object(hotel_door, '_threshold_openings', return_value=[])):
            self.assertEqual(track.follow_portal(f), ('靠近战斗门', 'w'))
            self.assertEqual(track.portal, (748, 805, 486))
            # 持键 walking=True 也必须能继续命中 _floor_portals
            self.assertEqual(track.follow(f, walking=True), ('靠近战斗门', 'w'))

        # 从停机现场 resume_threshold 也能直接接管前进
        fresh = hotel_door.DoorTrack(compensate=True)
        with patch.object(fresh, '_hud_matches', return_value=True):
            self.assertEqual(fresh.resume_threshold(f, self.task), ('靠近光幕', 'w'))
            self.assertEqual(fresh.portal, (748, 805, 486))

        # 过宽（>560px）亮地面仍应拒绝
        too_wide = np.full((1080, 1920, 3), 45, dtype=np.uint8)
        too_wide[805:950, 420:1040] = (40, 165, 225)
        too_wide[958:1005, 375:1085] = 65
        too_wide[500:650, 670:790] = 55
        too_wide[655:805, 385:415] = 50
        too_wide[655:805, 1045:1075] = 50
        self.assertEqual(list(hotel_door._floor_portals(too_wide)), [])

    def test_distant_boss_door_requires_crown_paired_lamps_and_threshold_bar(self):
        f = np.full((1080, 1920, 3), 35, dtype=np.uint8)
        x, y = 888, 242
        # 首领冠徽（浅色 + 紫红中心）
        f[y - 40:y - 22, x - 14:x + 14] = (205, 200, 215)
        f[y - 35:y - 24, x - 8:x + 8] = (140, 110, 185)
        # 门侧一对对称壁灯（距 204px，远小于近景 _lit_portal 要求的 440px）
        f[y + 20:y + 36, x - 110:x - 94] = (150, 210, 245)
        f[y + 22:y + 38, x + 94:x + 110] = (150, 210, 245)
        # 门底同轴门槛金带
        f[y + 143:y + 156, x - 31:x + 31] = (90, 165, 220)
        self.assertTrue(hotel_door._boss_portal_under_label(f, x, y))
        self.assertTrue(hotel_door._marker(f, x, y, '首领门'))
        # 缺少门槛金带时拒绝
        no_bar = f.copy()
        no_bar[y + 143:y + 156, x - 31:x + 31] = 35
        self.assertFalse(hotel_door._boss_portal_under_label(no_bar, x, y))
        self.assertFalse(hotel_door._marker(no_bar, x, y, '首领门'))
        # 缺少对称壁灯时拒绝
        no_lamp = f.copy()
        no_lamp[y + 22:y + 38, x + 94:x + 110] = 35
        self.assertFalse(hotel_door._boss_portal_under_label(no_lamp, x, y))
        # 偏离门轴时拒绝
        self.assertFalse(hotel_door._boss_portal_under_label(f, x + 80, y))

    def test_far_boss_door_accepts_narrow_threshold_bar_with_paired_lamps(self):
        # 复现 11/12 远景首领门（37_room11_boss_label_flicker）：灯距 143px、门槛金带宽 21px
        f = np.full((1080, 1920, 3), 35, dtype=np.uint8)
        x, y = 1011, 253
        f[y - 40:y - 22, x - 14:x + 14] = (205, 200, 215)
        f[y - 35:y - 24, x - 8:x + 8] = (140, 110, 185)
        f[y + 22:y + 33, x - 77:x - 64] = (150, 210, 245)
        f[y + 26:y + 36, x + 66:x + 79] = (150, 210, 245)
        f[y + 129:y + 135, x - 6:x + 15] = (90, 165, 220)
        self.assertTrue(hotel_door._boss_portal_under_label(f, x, y))
        self.assertTrue(hotel_door._marker(f, x, y, '首领门'))
        # 过细金条 (<18px) 仍拒绝
        thin = f.copy()
        thin[y + 129:y + 135, x - 6:x + 15] = 35
        thin[y + 129:y + 135, x - 2:x + 12] = (90, 165, 220)
        self.assertFalse(hotel_door._boss_portal_under_label(thin, x, y))
        # 缺少一侧壁灯仍拒绝
        one_lamp = f.copy()
        one_lamp[y + 26:y + 36, x + 66:x + 79] = 35
        self.assertFalse(hotel_door._boss_portal_under_label(one_lamp, x, y))

    def test_close_boss_door_scales_threshold_bar_band_with_lamp_span(self):
        # 复现 11/12 走近首领门（38_room11_boss_close_silent）：灯距 380px、门槛金带位于 y+275..317
        f = np.full((1080, 1920, 3), 35, dtype=np.uint8)
        x, y = 850, 166
        f[y - 40:y - 22, x - 14:x + 14] = (205, 200, 215)
        f[y - 35:y - 24, x - 8:x + 8] = (140, 110, 185)
        f[y + 5:y + 35, 636:671] = (150, 210, 245)
        f[y + 33:y + 58, 1018:1048] = (150, 210, 245)
        f[y + 275:y + 298, x - 14:x + 51] = (90, 165, 220)
        self.assertTrue(hotel_door._boss_portal_under_label(f, x, y))
        self.assertTrue(hotel_door._marker(f, x, y, '首领门'))
        # 窄灯距（143px）不应匹配下方过远（y+275）的地板金条（防止误判精英门前蛋糕闪光）
        far_lamps = np.full((1080, 1920, 3), 35, dtype=np.uint8)
        far_lamps[y - 40:y - 22, x - 14:x + 14] = (205, 200, 215)
        far_lamps[y - 35:y - 24, x - 8:x + 8] = (140, 110, 185)
        far_lamps[y + 22:y + 33, x - 77:x - 64] = (150, 210, 245)
        far_lamps[y + 26:y + 36, x + 66:x + 79] = (150, 210, 245)
        far_lamps[y + 275:y + 298, x - 14:x + 51] = (90, 165, 220)
        self.assertFalse(hotel_door._boss_portal_under_label(far_lamps, x, y))
        # 复现 11/12 宽透视首领门（67_room11_boss_label_unverified）：span=409、两灯高差 34px（<=max(30, 0.11*409)=44）
        angled = np.full((1080, 1920, 3), 35, dtype=np.uint8)
        ax, ay = 930, 285
        angled[ay - 40:ay - 22, ax - 14:ax + 14] = (205, 200, 215)
        angled[ay - 35:ay - 24, ax - 8:ax + 8] = (140, 110, 185)
        angled[320:348, 695:723] = (150, 210, 245)
        angled[286:314, 1104:1132] = (150, 210, 245)
        angled[585:612, 857:985] = (90, 165, 220)
        self.assertTrue(hotel_door._boss_portal_under_label(angled, ax, ay))
        self.assertTrue(hotel_door._marker(angled, ax, ay, '首领门'))
        # 过度错位（dy=60 > 44）仍拒绝
        too_tilted = angled.copy()
        too_tilted[320:348, 695:723] = 35
        too_tilted[346:374, 695:723] = (150, 210, 245)
        self.assertFalse(hotel_door._boss_portal_under_label(too_tilted, ax, ay))

    def test_lit_portal_allows_angled_close_wall_sconces(self):
        # 复现 11/12 贴近首领门时斜视角下两侧壁灯高差 58px（>42px，<=68px）
        f = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        f[105:153, 345:414] = (140, 200, 240)
        f[47:108, 1034:1096] = (140, 200, 240)
        f[120:360, 320:460] = (90, 150, 210)
        f[120:360, 1000:1140] = (90, 150, 210)
        f[500:640, 650:800] = (90, 150, 210)
        self.assertEqual(hotel_door._lit_portal(f, 745), (722, 94, 229))
        # 超出 68px 高差仍应拒绝
        f_bad = f.copy()
        f_bad[47:108, 1034:1096] = 40
        f_bad[10:60, 1034:1096] = (140, 200, 240)
        self.assertIsNone(hotel_door._lit_portal(f_bad, 745))

    def test_close_golden_threshold_handles_nose_to_door_shifted_opening(self):
        # 复现 4/12 贴脸宽金雾门槛（右偏至 571..1156，宽度 ~585px，明亮内厅）
        f = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        f[200:700, 571:1156] = 95
        f[861:1006, 571:1156] = (45, 175, 230)
        self.assertEqual(hotel_door._close_golden_threshold(f), (863, 861, 420))
        self.assertEqual(hotel_door._in_doorway_threshold(f), (863, 861, 420))
        # 亮侧墙拒绝
        bright_side = f.copy()
        bright_side[250:700, 1166:1276] = 120
        self.assertIsNone(hotel_door._close_golden_threshold(bright_side))
        # 偏暖橙肤色（r-g > g-b）拒绝
        skin = f.copy()
        skin[861:1006, 571:1156] = (45, 115, 230)
        self.assertIsNone(hotel_door._close_golden_threshold(skin))
        # 暗墙（门槛上方非门洞）拒绝
        dark_mid = f.copy()
        dark_mid[200:700, 571:1156] = 35
        self.assertIsNone(hotel_door._close_golden_threshold(dark_mid))

    def test_close_approach_allows_slight_parallax_between_top_label_and_portal(self):
        # 复现 8/12 近门斜视角下顶边门标「战斗」x=755 与门槛中心 x=843 偏差 88px（>80px，<=130px）
        self.tracking_hud()
        track = hotel_door.DoorTrack(compensate=True)
        track.kind = '战斗门'
        track.close_approach = True
        track.portal = (843, 630, 170)
        track.x, track.y = 843, 630
        top_word = SimpleNamespace(name='战斗', x=755 - 320 - 20, y=30 - 18, width=40, height=24)
        self.task.ocr.side_effect = lambda frame, **kw: [top_word] if frame.shape[:2] == (165, 1560) else []
        with (patch.object(hotel_door, '_marker', return_value=True),
              patch.object(track, 'follow_portal', return_value=('横移对准门洞', 'd')) as fp):
            action = hotel_door.door_action(self.frame, self.task, verified_prompt=True, track=track)
        self.assertEqual(action, ('横移对准门洞', 'd'))
        self.assertEqual(track.door_stage, '同轴门标复核门洞')
        fp.assert_called_once()
        # 偏差过大（>130px）仍拒绝
        far_word = SimpleNamespace(name='战斗', x=680 - 320 - 20, y=30 - 18, width=40, height=24)
        self.task.ocr.side_effect = lambda frame, **kw: [far_word] if frame.shape[:2] == (165, 1560) else []
        with (patch.object(hotel_door, '_marker', return_value=True),
              patch.object(track, 'follow_portal', return_value=('横移对准门洞', 'd')) as fp2):
            self.assertIsNone(hotel_door.door_action(self.frame, self.task, verified_prompt=True, track=track))
            fp2.assert_not_called()

    def test_allow_curtain_false_skips_resume_threshold(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack(compensate=True, allow_curtain=False)
        with patch.object(track, 'resume_threshold', return_value=('靠近光幕', 'w')) as rt:
            self.assertIsNone(hotel_door.door_action(self.frame, self.task, verified_prompt=True, track=track))
            rt.assert_not_called()

    def test_supply_marker_accepts_open_double_door_with_lit_interior(self):
        # 复现 9/12 近景敞开补给商店双开门（48_room9_supply_door_icon / 29）：门内暖色地毯使暗芯比例≈0.57
        f = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        x, y = 842, 99
        f[y - 34:y - 10, x - 13:x + 13] = (200, 165, 115)
        f[y - 34:y - 24, x - 13:x + 13] = (210, 210, 210)
        # 门槛金带（w=224, h=37, v=464 in y+35:965 -> y_abs=598..635）
        f[598:635, x - 112:x + 112] = (70, 155, 220)
        # 门内下半部亮色地毯/餐桌（约 42% 行 >=90 -> dark≈0.57，仍在 >0.50 内）
        f[500:593, x - 112:x + 112] = 120
        self.assertTrue(hotel_door._supply_marker(f, x, y))
        self.assertTrue(hotel_door._marker(f, x, y, '补给门'))
        # 门内过亮（dark≈0.45 <=0.50）仍拒绝
        bright = f.copy()
        bright[472:593, x - 112:x + 112] = 120
        self.assertFalse(hotel_door._supply_marker(bright, x, y))
        # 门槛下方非暗边（below=0.0 <=0.55）仍拒绝
        bright_floor = f.copy()
        bright_floor[640:655, x - 112:x + 112] = 130
        self.assertFalse(hotel_door._supply_marker(bright_floor, x, y))
        # 复现 3/12 斜视角左开木门遮挡左缘光雾（75_room3_supply_pause）：w=95, off=34px (<=0.45*95=42.75)
        angled = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        ax, ay = 749, 156
        angled[ay - 34:ay - 10, ax - 13:ax + 13] = (200, 165, 115)
        angled[ay - 34:ay - 24, ax - 13:ax + 13] = (210, 210, 210)
        angled[497:518, ax - 13:ax + 82] = (70, 155, 220)
        self.assertTrue(hotel_door._supply_marker(angled, ax, ay))
        # 偏离过远（off=55px > 42.75）仍拒绝
        too_far = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        too_far[ay - 34:ay - 10, ax - 13:ax + 13] = (200, 165, 115)
        too_far[ay - 34:ay - 24, ax - 13:ax + 13] = (210, 210, 210)
        too_far[497:518, ax + 8:ax + 103] = (70, 155, 220)
        self.assertFalse(hotel_door._supply_marker(too_far, ax, ay))

    def test_follow_portal_falls_back_to_in_doorway_threshold_when_portal_unset(self):
        # 复现 10/12 近门贴近战斗门（49_room10_battle_door_lost）：portal=None 但 y=114<120 且 close_approach=True
        track = hotel_door.DoorTrack(compensate=True)
        track.kind = '战斗门'
        track.close_approach = True
        track.portal = None
        track.x, track.y = 844, 114
        with (patch.object(hotel_door, 'find_near_portal', return_value=None),
              patch.object(hotel_door, '_lit_portal', return_value=None),
              patch.object(hotel_door, '_in_doorway_threshold', return_value=(720, 920, 420))):
            self.assertEqual(track.follow_portal(self.frame), ('靠近战斗门', 'w'))
        # 门标仍高于中景（y=200>=120）时不触发近门兜底
        track2 = hotel_door.DoorTrack(compensate=True)
        track2.kind = '战斗门'
        track2.close_approach = True
        track2.portal = None
        track2.x, track2.y = 844, 200
        with (patch.object(hotel_door, 'find_near_portal', return_value=None),
              patch.object(hotel_door, '_lit_portal', return_value=None),
              patch.object(hotel_door, '_in_doorway_threshold', return_value=(720, 920, 420)) as idt):
            self.assertIsNone(track2.follow_portal(self.frame))
            idt.assert_not_called()
        # 偏差 >220px 仍拒绝
        track3 = hotel_door.DoorTrack(compensate=True)
        track3.kind = '战斗门'
        track3.close_approach = True
        track3.portal = None
        track3.x, track3.y = 1050, 114
        with (patch.object(hotel_door, 'find_near_portal', return_value=None),
              patch.object(hotel_door, '_lit_portal', return_value=None),
              patch.object(hotel_door, '_in_doorway_threshold', return_value=(720, 920, 420))):
            self.assertIsNone(track3.follow_portal(self.frame))

        # 复现 11/12 首领门内 (95_room11_boss_portal_offset)：左侧门槛碎片 (519,672) 偏离锁定门 x=794 时，
        # 回退 _in_doorway_threshold (720,920,420)；第 2 帧在 (720,920,420) 也不得被 201px 外的左侧碎片拽走。
        boss_track = hotel_door.DoorTrack(compensate=True)
        boss_track.kind = '首领门'
        boss_track.close_approach = True
        boss_track.portal = (794, 138, 210)
        boss_track.x, boss_track.y = 794, 138
        with (patch.object(boss_track, '_hud_matches', return_value=True),
              patch.object(hotel_door, 'find_near_portal', return_value=(519, 672, 220)),
              patch.object(hotel_door, '_in_doorway_threshold', return_value=(720, 920, 420))):
            self.assertEqual(boss_track.follow_portal(self.frame), ('靠近首领门', 'w'))
            self.assertEqual(boss_track.portal, (720, 920, 420))
            self.assertEqual(boss_track.follow_portal(self.frame), ('靠近首领门', 'w'))
            self.assertEqual(boss_track.portal, (720, 920, 420))
        # 无门槛回退或回退中心 >220px 时仍拒绝
        bad_track = hotel_door.DoorTrack(compensate=True)
        bad_track.kind = '首领门'
        bad_track.close_approach = True
        bad_track.portal = (794, 138, 210)
        bad_track.x, bad_track.y = 794, 138
        with (patch.object(hotel_door, 'find_near_portal', return_value=(519, 672, 220)),
              patch.object(hotel_door, '_in_doorway_threshold', return_value=(400, 920, 420))):
            self.assertIsNone(bad_track.follow_portal(self.frame))
            self.assertEqual(bad_track.reason, '光幕偏离原锁定门')

    def test_opening_under_label_accepts_far_ballroom_event_door(self):
        # 复现 2/12 远景大厅随机事件门（52_finale2_room2_door_unverified）：门楣位于门标下方 171px（>160px，<=185px）
        with patch.object(hotel_door, '_gold_openings', return_value=[(1279, 557, 92)]):
            self.assertTrue(hotel_door._opening_under_label(self.frame, 1282, 386))
            self.assertTrue(hotel_door._marker(self.frame, 1282, 386, '事件门'))
        # 过远（dy=210 >185）仍拒绝
        with patch.object(hotel_door, '_gold_openings', return_value=[(1279, 596, 92)]):
            self.assertFalse(hotel_door._opening_under_label(self.frame, 1282, 386))

    def test_curtain_under_label_accepts_centered_event_door_threshold(self):
        # 复现 2/12 中景随机事件门（53_room2_event_door_closer / 52）：
        # 外侧浅灰石柱排除红毯分支，专测 lines 分支：同轴厚金门槛、暗芯 >0.85、三段金纹含中段亮芯 (>=0.015)
        f = np.full((1080, 1920, 3), 85, dtype=np.uint8)
        x, y = 906, 375
        bar_y = y + 18 + 168
        f[bar_y - 155:bar_y, x - 42:x + 43] = 35
        f[bar_y:bar_y + 10, x - 42:x + 43] = (70, 155, 220)
        # 上/中/下三段少量金纹（上/下段 ≈0.005，中段 ≈0.028）
        f[bar_y - 140:bar_y - 135, x - 2:x + 3] = (70, 155, 220)
        f[bar_y - 82:bar_y - 68, x - 4:x + 5] = (70, 155, 220)
        f[bar_y - 24:bar_y - 19, x - 2:x + 3] = (70, 155, 220)
        self.assertTrue(hotel_door._curtain_under_label(f, x, y))
        self.assertTrue(hotel_door._marker(f, x, y, '事件门'))
        # 偏离门轴 (>15px) 时拒绝
        self.assertFalse(hotel_door._curtain_under_label(f, x + 22, y))
        # 缺少中段亮芯时拒绝
        no_mid = f.copy()
        no_mid[bar_y - 82:bar_y - 68, x - 4:x + 5] = 35
        self.assertFalse(hotel_door._curtain_under_label(no_mid, x, y))
        # 门内不够暗时拒绝
        lit = f.copy()
        lit[bar_y - 145:bar_y - 10, x - 42:x + 43] = np.where(
            lit[bar_y - 145:bar_y - 10, x - 42:x + 43] == 35, 110, lit[bar_y - 145:bar_y - 10, x - 42:x + 43]
        )
        self.assertFalse(hotel_door._curtain_under_label(lit, x, y))

    def test_casino_floor_and_thin_trim_rejected_by_floor_portals_and_in_doorway(self):
        # 复现 9/12 赌场大厅误判（60_room9_floor_curtain_reflection）：
        # (1) 细拱线（中位宽度 5px）+ 低对比墙面不得触发 _in_doorway_threshold 左框分支
        thin = np.full((1080, 1920, 3), 32, dtype=np.uint8)
        thin[0:300, 500:505] = (55, 115, 165)
        thin[100:500, 540:780] = 36
        self.assertIsNone(hotel_door._in_doorway_threshold(thin))
        # 足够宽但与两侧暗板无亮度对比的墙面同样拒绝
        low_contrast = np.full((1080, 1920, 3), 32, dtype=np.uint8)
        low_contrast[0:300, 500:520] = (55, 115, 165)
        low_contrast[100:500, 540:780] = 36
        self.assertIsNone(hotel_door._in_doorway_threshold(low_contrast))
        # (2) 弱饱和暖色赌场木地板（strong/raw ≈ 0.10, strong_fill ≈ 0.05）不得触发 _floor_portals
        casino = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        casino[471:548, 422:912] = (90, 125, 145)   # 弱暖色木地板 (r-b=55 <= 75)
        casino[471:501, 422:487] = (45, 155, 195)   # 仅局部强金光 (strong=1950, fill=0.05, ratio=0.05)
        self.assertEqual(list(hotel_door._floor_portals(casino)), [])

    def test_wide_close_portal_keeps_height_204_and_ignores_overlapping_subfragment(self):
        # 复现 10/12 贴近宽门洞（61_room10_wide_portal_drift）：h=204、强金雾占比 0.29
        f = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        f[728:932, 320:828] = (40, 165, 225)
        f[760:860, 480:660] = 40  # 人物剪影遮断中间，留足 >0.29 强金雾
        self.assertEqual(list(hotel_door._floor_portals(f)), [(574, 728, 508)])
        # 若 _threshold_openings 同时检出同门右侧碎片 (731, 782, 210)，不得当作第二扇门返回 None
        with (patch.object(hotel_door, '_portal', return_value=None),
              patch.object(hotel_door, '_gold_openings', return_value=[]),
              patch.object(hotel_door, '_floor_portals', return_value=[(574, 728, 508)]),
              patch.object(hotel_door, '_threshold_openings', return_value=[(731, 782, 210)])):
            self.assertEqual(hotel_door.find_near_portal(f, threshold=True), (574, 728, 508))
        # 非重叠的第二扇门仍须拒绝
        with (patch.object(hotel_door, '_portal', return_value=None),
              patch.object(hotel_door, '_gold_openings', return_value=[]),
              patch.object(hotel_door, '_floor_portals', return_value=[(574, 728, 508)]),
              patch.object(hotel_door, '_threshold_openings', return_value=[(1150, 782, 210)])):
            self.assertIsNone(hotel_door.find_near_portal(f, threshold=True))

    def test_room_prompt_ignores_door_label_just_below_prompt_line(self):
        # 复现 9/12 扫视时「补给商店」紧贴「选择一扇门进入下一房间」下方
        self.words[(20, 280, 510, 335)] = ('选择一扇门进入下一房间', '补给商店')
        self.words[(65, 284, 340, 332)] = ('选择一扇门进入下一房间', '补给商店')
        self.words[(65, 284, 340, 322)] = ('选择一扇门进入下一房间',)
        self.assertTrue(hotel_door.room_prompt(self.frame, self.task, progress=(9, 12)))
        self.assertFalse(hotel_door.room_prompt(self.frame, self.task, progress=(12, 12)))

    def test_room_prompt_ignores_trailing_grapple_f_right_of_line(self):
        # 复现 1/12 浮动 [F] 钩索贴在「房间」右侧（72_room1_post_concierge_stop）
        self.words[(20, 280, 510, 335)] = ('选择一扇门进入下一房间F',)
        self.words[(65, 284, 340, 332)] = ('选择一扇门进入下一房间F',)
        self.words[(65, 284, 340, 322)] = ('选择一扇门进入下一房间F',)
        self.words[(65, 284, 304, 322)] = ('选择一扇门进入下一房间',)
        self.assertTrue(hotel_door.room_prompt(self.frame, self.task, progress=(1, 12)))
        self.assertFalse(hotel_door.room_prompt(self.frame, self.task, progress=(12, 12)))
        # 非 F 尾缀不触发右收窄
        self.words[(65, 284, 340, 322)] = ('选择一扇门进入下一房间X',)
        self.assertFalse(hotel_door.room_prompt(self.frame, self.task, progress=(1, 12)))

    def test_overlapping_threshold_openings_merge_while_distinct_doors_stay_ambiguous(self):
        # 复现 5/12 贴近金门时 _threshold_openings 产出 4 个高度重叠候选，合并后取最宽唯一门洞
        f = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        track = hotel_door.DoorTrack(compensate=True)
        track.kind = '战斗门'
        track.close_approach = True
        track.portal = (852, 610, 210)
        track.x, track.y = 852, 610
        overlapped = [(831, 702, 316), (852, 702, 201), (697, 702, 426), (718, 702, 384)]
        with (patch.object(track, '_hud_matches', return_value=True),
              patch.object(hotel_door, 'find_near_portal', return_value=(697, 702, 426))):
            self.assertEqual(track.follow_portal(f), ('靠近战斗门', 'w'))
            self.assertEqual(track.portal, (697, 702, 426))
        # 验证独立异位双门（无重叠）不会误合并
        with (patch.object(hotel_door, '_threshold_openings', return_value=[(500, 702, 220), (1100, 702, 220)]),
              patch.object(hotel_door, '_floor_portals', return_value=[]),
              patch.object(hotel_door, '_gold_openings', return_value=[]),
              patch.object(hotel_door, '_portal', return_value=None)):
            self.assertIsNone(hotel_door.find_near_portal(f, threshold=True))

    def test_partial_ocr_fragments_require_doorway_and_never_poison_seen(self):
        # B1: 局部残片须过视觉门洞复核；失败时不得进入 seen，避免误报「候选门标未复核」
        f = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        make_box = lambda name, x, y, w=60, h=24: SimpleNamespace(
            name=name, x=x, y=y, width=w, height=h, center=lambda: (x + w // 2, y + h // 2)
        )
        groups = {k: [] for k in hotel_door._DOOR_PRIORITY}
        seen = set()
        task_bad = SimpleNamespace(ocr=lambda **kw: [
            make_box('商店', 800, 220),
            make_box('战斗·困难', 600, 220),
            make_box('随机', 1000, 220),
            make_box('恢复', 1100, 220),
        ])
        hotel_door._read_doors(f, task_bad, 320, 140, 1880, groups, seen=seen)
        self.assertEqual(seen, set())
        self.assertTrue(all(not v for v in groups.values()))

        # 验证通过的残片加入 groups，仍不污染 seen
        task_ok = SimpleNamespace(ocr=lambda **kw: [
            make_box('补给商', 800, 220),
            make_box('英战斗', 980, 220),
            make_box('首领战', 1160, 220),
            make_box('随机事', 1340, 220),
        ])
        with (patch.object(hotel_door, '_supply_marker', return_value=True),
              patch.object(hotel_door, '_battle_marker', return_value=True),
              patch.object(hotel_door, '_opening_under_label', return_value=True),
              patch.object(hotel_door, '_marker', return_value=True)):
            hotel_door._read_doors(f, task_ok, 320, 140, 1880, groups, seen=seen)
        self.assertEqual(seen, set())
        self.assertEqual(groups['补给门'], [(830, 220)])
        self.assertEqual(groups['精英门'], [(1010, 220)])
        self.assertEqual(groups['首领门'], [(1190, 220)])
        self.assertEqual(groups['事件门'], [(1370, 220)])

        # 商人 NPC（_supply_marker=False 或无门洞）不得误放行「补给商」
        groups_npc = {k: [] for k in hotel_door._DOOR_PRIORITY}
        with (patch.object(hotel_door, '_supply_marker', return_value=True),
              patch.object(hotel_door, '_opening_under_label', return_value=False),
              patch.object(hotel_door, '_curtain_under_label', return_value=False),
              patch.object(hotel_door, '_supply_threshold_bar', return_value=False)):
            hotel_door._read_doors(f, SimpleNamespace(ocr=lambda **kw: [make_box('补给商', 800, 220)]),
                                   320, 140, 1880, groups_npc, seen=seen)
        self.assertEqual(groups_npc['补给门'], [])

    def test_classify_blue_badge_separates_supply_event_hard_and_incentive(self):
        # B2: 实心对称天平 -> 补给门；对称圆章但蓝内纹非对称 -> 事件门；斜向 X 剑 / 扁平徽章 -> None
        # 1. 对称白底菱形 + 对称蓝天平
        b_sup = np.zeros((28, 28), dtype=bool)
        w_sup = np.zeros((28, 28), dtype=bool)
        w_sup[4:24, 4:24] = True
        b_sup[6:22, 12:16] = True
        b_sup[10:18, 6:10] = True
        b_sup[10:18, 18:22] = True
        self.assertEqual(hotel_door._classify_blue_badge(b_sup, w_sup), '补给门')

        # 2. 对称白底圆章 + 非对称蓝内纹 -> 事件门
        b_evt = np.zeros((28, 28), dtype=bool)
        w_evt = np.zeros((28, 28), dtype=bool)
        w_evt[3:25, 3:25] = True
        b_evt[5:22, 5:14] = True
        b_evt[15:23, 18:23] = True
        self.assertEqual(hotel_door._classify_blue_badge(b_evt, w_evt), '事件门')

        # 3. 战斗·困难斜向 X 剑（非对称 + 蓝多于白） -> None
        b_hard = np.zeros((25, 22), dtype=bool)
        w_hard = np.zeros((25, 22), dtype=bool)
        for i in range(20):
            b_hard[i:i + 4, max(0, 18 - i):min(22, 22 - i)] = True
            if i < 12:
                w_hard[12 + i // 2:15 + i // 2, 10 + i // 2:min(22, 14 + i // 2)] = True
        self.assertIsNone(hotel_door._classify_blue_badge(b_hard, w_hard))

        # 4. 住宿激励扁平蓝标（aspect > 1.35） -> None
        b_gift = np.ones((22, 50), dtype=bool)
        w_gift = np.zeros((22, 50), dtype=bool)
        w_gift[19:, :] = True
        self.assertIsNone(hotel_door._classify_blue_badge(b_gift, w_gift))

    def test_scan_icon_doors_filters_hints_duplicates_and_npcs(self):
        # B2: 红芯白刃图标无 OCR 时可补回；hints / 已识别门标附近不重复添加；蓝徽无门洞拒绝 NPC
        f = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        cx, cy = 960, 220
        f[cy - 10:cy + 10, cx - 10:cx + 10] = (110, 80, 190)   # 紫红芯
        f[cy - 12:cy - 2, cx - 18:cx + 18] = (210, 215, 220)  # 浅色双刃
        groups = {k: [] for k in hotel_door._DOOR_PRIORITY}
        with (patch.object(hotel_door, '_opening_under_label', return_value=True),
              patch.object(hotel_door, '_curtain_under_label', return_value=False),
              patch.object(hotel_door, '_lit_portal', return_value=None),
              patch.object(hotel_door, '_boss_portal_under_label', return_value=False)):
            hotel_door._scan_icon_doors(f, groups, hints=())
        self.assertEqual(len(groups['战斗门']), 1)

        # 有 boss portal 且无 opening/curtain 时判为首领门
        groups_boss = {k: [] for k in hotel_door._DOOR_PRIORITY}
        with (patch.object(hotel_door, '_opening_under_label', return_value=False),
              patch.object(hotel_door, '_curtain_under_label', return_value=False),
              patch.object(hotel_door, '_lit_portal', return_value=None),
              patch.object(hotel_door, '_boss_portal_under_label', return_value=True)):
            hotel_door._scan_icon_doors(f, groups_boss, hints=())
        self.assertEqual(len(groups_boss['首领门']), 1)

        # 位于 hints（如 战斗·困难 / 住宿激励）附近时跳过
        groups_hint = {k: [] for k in hotel_door._DOOR_PRIORITY}
        with (patch.object(hotel_door, '_opening_under_label', return_value=True),
              patch.object(hotel_door, '_curtain_under_label', return_value=False),
              patch.object(hotel_door, '_lit_portal', return_value=None),
              patch.object(hotel_door, '_boss_portal_under_label', return_value=False)):
            hotel_door._scan_icon_doors(f, groups_hint, hints=[('战斗·困难', cx, cy + 18)])
        self.assertEqual(groups_hint['战斗门'], [])

        # 蓝色白底徽标（补给商人 NPC）：无门洞/门槛光带时即便 _lit_portal 为真也必须拒绝
        f_npc = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        f_npc[180:204, 700:724] = (230, 230, 230)
        f_npc[185:199, 709:715] = (210, 130, 60)
        f_npc[189:195, 703:707] = (210, 130, 60)
        f_npc[189:195, 717:721] = (210, 130, 60)
        groups_npc = {k: [] for k in hotel_door._DOOR_PRIORITY}
        with (patch.object(hotel_door, '_opening_under_label', return_value=False),
              patch.object(hotel_door, '_curtain_under_label', return_value=False),
              patch.object(hotel_door, '_supply_threshold_bar', return_value=False),
              patch.object(hotel_door, '_lit_portal', return_value=(712, 240, 210))):
            hotel_door._scan_icon_doors(f_npc, groups_npc, hints=())
        self.assertEqual(groups_npc['补给门'], [])
        self.assertEqual(groups_npc['事件门'], [])

    def test_door_track_locate_falls_back_to_icon_when_text_sliced(self):
        # B3: 走近门时文字被木框切碎，DoorTrack._locate 应回退到上方图标模板继续锁定原门
        f = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        cx, ty = 960, 220
        # 图标（独特的非对称十字+方块，确保 std>=15 且无伪峰）
        f[ty - 40:ty - 16, cx - 12:cx + 12] = 180
        f[ty - 34:ty - 22, cx - 6:cx + 6] = 40
        f[ty - 40:ty - 34, cx - 12:cx - 6] = 240
        # 文字行
        f[ty + 4:ty + 18, cx - 22:cx + 22:4] = 230
        track = hotel_door.DoorTrack(compensate=True)
        track.lock(f, cx, ty, '战斗门')
        self.assertTrue(track.icon_labels)
        self.assertGreater(track.icon_dy, 0)

        # 新帧：文字行完全被门框遮没，图标向右平移 12px
        moved = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        dx = 12
        moved[ty - 40:ty - 16, cx + dx - 12:cx + dx + 12] = 180
        moved[ty - 34:ty - 22, cx + dx - 6:cx + dx + 6] = 40
        moved[ty - 40:ty - 34, cx + dx - 12:cx + dx - 6] = 240
        hit = track._locate(moved, reach=60)
        self.assertIsNotNone(hit)
        score, hx, hy, idx = hit
        self.assertGreaterEqual(score, 0.72)
        self.assertLessEqual(abs(hx - (cx + dx)), 3)
        self.assertLessEqual(abs(hy - ty), 5)

        # 同帧出现第二个相同图标时必须拒绝（门标不唯一）
        dup = moved.copy()
        dup[ty - 40:ty - 16, cx - 60:cx - 36] = moved[ty - 40:ty - 16, cx + dx - 12:cx + dx + 12]
        self.assertIsNone(track._locate(dup, reach=100))
        self.assertEqual(track.reason, '门标不唯一')
