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
