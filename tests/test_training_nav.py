from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.daily_flow.modules.training_nav import prepare
from src.daily_flow.modules.training_run import ALLOW, RATE, SINGLE, Scene


class TrainingNavTest(unittest.TestCase):
    def run_path(self, pages, enabled=True):
        self.sent = []
        task = SimpleNamespace(config={ALLOW:enabled, RATE:SINGLE}, sleep=lambda _: None, info_set=Mock())
        scenes = iter(pages)
        current = next(scenes)
        def send(key, point, guard):
            nonlocal current
            guard()
            self.sent.append(key)
            current = next(scenes)
        driver = SimpleNamespace(send_reward_esc=lambda check:send('esc',None,check),
                                 send_reward_point=send)
        with patch('src.daily_flow.battle_mode.ensure_simple'):
            prepare(task,driver,SimpleNamespace(assert_valid=Mock()),SimpleNamespace(assert_clear=Mock()),
                    lambda:current,lambda:None)

    def test_stable_world_or_menu_to_training(self):
        menu = Scene('menu', (559,481))
        training = Scene('list', (872,458), 240)
        self.run_path([Scene('world'),menu,Scene('roam',(669,240)),training])
        self.assertEqual(self.sent,['esc','roam_entry','training_tab'])
        self.run_path([menu,training])
        self.assertEqual(self.sent,['roam_entry'])
        self.run_path([Scene('battle')],False)
        self.assertEqual(self.sent,[])

    def test_not_allowed_from_menu_sends_nothing(self):
        with self.assertRaises(RuntimeError):
            self.run_path([Scene('menu',(559,481))],False)
        self.assertEqual(self.sent,[])

    def test_4k_downscaled_thresholds(self):
        import numpy as np
        from src.daily_flow.modules.training_nav import navigation_scene
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        frame[225:255, 251:295, :3] = 160
        frame[225:255, 540:600, :3] = 30
        scores = {'roam': (0.9499, (398, 239)), 'training_nav_tab': (0.872, (669, 239)), 'foot': (0.9933, (285, 813))}
        def hit(name, x, y, r, b, threshold=.90):
            item = scores.get(name)
            return item[1] if item and item[0] >= threshold else None
        self.assertEqual(navigation_scene(frame, None, None, hit), Scene('roam', (669, 239)))
        scores['training_nav_tab'] = (0.75, (669, 239))
        self.assertEqual(navigation_scene(frame, None, None, hit), Scene())
        scores = {'hud_h': (0.80, (335, 53))}
        from src.daily_flow.modules.reward_ui import HOME
        with patch('src.daily_flow.modules.training_nav.read_pc', return_value=SimpleNamespace(page=HOME)):
            self.assertEqual(navigation_scene(frame, None, None, hit), Scene('world'))
        scores = {'hud_h': (0.72, (335, 53))}
        with patch('src.daily_flow.modules.training_nav.read_pc', return_value=SimpleNamespace(page=HOME)):
            self.assertEqual(navigation_scene(frame, None, None, hit), Scene())
