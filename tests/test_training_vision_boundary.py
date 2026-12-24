from pathlib import Path
import subprocess
import sys
import unittest


class TrainingVisionBoundaryTest(unittest.TestCase):
    def test_target_recognition_does_not_load_training_runner(self):
        root = Path(__file__).resolve().parents[1]
        code = """
import sys
from src.daily_flow.modules import training_targets
from src.daily_flow.modules.training_vision import Scene

runner = 'src.daily_flow.modules.training_run'
assert runner not in sys.modules

def hit(name, *args):
    return (1, 1) if name in ('hud_h', 'training_gate') else None

assert training_targets.recognize(None, None, hit, training_targets.EXERCISE) == Scene('gate_walk')
assert training_targets.recognize(None, None, hit, training_targets.OFF) == Scene()
assert runner not in sys.modules
"""
        result = subprocess.run([sys.executable, '-c', code], cwd=root,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_gate_near_matches_high_y_coordinate_at_4k_margin(self):
        from src.daily_flow.modules import training_targets
        from src.daily_flow.modules.training_vision import Scene

        def hit(name, x, y, r, b, threshold=.9):
            if name == 'hud_h':
                return (322, 40)
            if name == 'training_gate_near' and x <= 702 < r and y <= 219 < b and threshold <= .76:
                return (702, 219)
            return None

        self.assertEqual(
            training_targets.recognize(None, None, hit, training_targets.EXERCISE),
            Scene('gate_walk'),
        )

    def test_gate_label_ignores_background_sign_but_requires_vertical_pair(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from src.daily import Word
        from src.daily_flow.modules import training_targets
        from src.daily_flow.modules.training_vision import Scene

        def hit(name, x, y, r, b, threshold=.9):
            return (335, 54) if name == 'hud_h' else None

        task = SimpleNamespace(ocr=lambda **kw: [])
        # 1) 背景招牌 03Edicya 混入框内，但实战锻炼/日常筹备纵向对齐 -> 识别为 gate_walk。
        items = [Word('实战锻炼', 0.422, 0.275), Word('03Edicya', 0.520, 0.264), Word('日常筹备', 0.422, 0.305)]
        with patch.object(training_targets, '_read', return_value=items):
            self.assertEqual(training_targets.recognize(None, task, hit, training_targets.EXERCISE), Scene('gate_walk'))

        # 2) 横向错位或分类在标题上方 -> 拒绝。
        for bad in (
            [Word('实战锻炼', 0.422, 0.275), Word('日常筹备', 0.500, 0.305)],
            [Word('日常筹备', 0.422, 0.275), Word('实战锻炼', 0.422, 0.305)],
        ):
            with patch.object(training_targets, '_read', return_value=bad):
                self.assertEqual(training_targets.recognize(None, task, hit, training_targets.EXERCISE), Scene())

    def test_low_contrast_reward_edge_requires_three_shapes_and_arrow(self):
        import numpy as np
        from src.daily_flow.modules.training_reward_vision import observe_reward_marker
        from src.daily_flow.modules.training_vision import Scene

        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

        def make_edge_hit(scores):
            def edge_hit(name, x, y, r, b, th=.9):
                val = scores.get(name)
                if val is None:
                    return None
                score, pt = val
                if score >= th and x <= pt[0] < r and y <= pt[1] < b:
                    return pt
                return None
            return edge_hit

        base = {
            'hud_h': (0.78, (335, 54)),
            'hud_alt': (0.82, (1835, 105)),
            'training_reward_side': (0.64, (1661, 514)),
            'training_mark_close': (0.59, (1660, 514)),
            'training_mark': (0.55, (1662, 514)),
            'training_reward_arrow': (0.60, (1692, 511)),
        }
        ev = {}
        self.assertEqual(
            observe_reward_marker(frame, lambda *a, **k: None, make_edge_hit(base), ev),
            Scene('reward_right_edge', reward_edge=(1662, 514)),
        )
        self.assertEqual(ev.get('edge_right_low'), (1662, 514))

        # 缺少箭头 -> 拒绝
        no_arrow = dict(base)
        del no_arrow['training_reward_arrow']
        self.assertEqual(
            observe_reward_marker(frame, lambda *a, **k: None, make_edge_hit(no_arrow)),
            Scene(),
        )

        # 任一形态模板错位超过 6px -> 拒绝
        shifted = dict(base, training_mark=(0.55, (1670, 514)))
        self.assertEqual(
            observe_reward_marker(frame, lambda *a, **k: None, make_edge_hit(shifted)),
            Scene(),
        )

        # 任一形态模板低于阈值 -> 拒绝
        too_low = dict(base, training_mark_close=(0.52, (1660, 514)))
        self.assertEqual(
            observe_reward_marker(frame, lambda *a, **k: None, make_edge_hit(too_low)),
            Scene(),
        )
