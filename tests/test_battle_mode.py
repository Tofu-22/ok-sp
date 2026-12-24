import unittest
from unittest.mock import patch, Mock

from src.daily_flow.battle_mode import classify, switch_mode


class BattleModeTest(unittest.TestCase):
    def test_dropdown_requires_current_and_both_confirmations(self):
        seen = {'title','battle_title','mode_row','classic_current','classic_selected',
                'simple_option','checked_upper','empty_lower','close'}
        def hit(name,*args):
            return (1630,708) if name.removeprefix('settings_') in seen else None
        self.assertEqual(classify(hit), ('pick_simple',(1630,708)))
        for key in ('checked_upper','empty_lower','classic_current','simple_option','classic_selected',
                    'mode_row', 'title', 'close'):
            seen.remove(key)
            self.assertIsNone(classify(hit), key)
            seen.add(key)
        seen.add('simple')
        self.assertIsNone(classify(hit))

    def simulate(self,path,**options):
        actions = []
        screens = iter((p,None) for p in path)
        current = next(screens)
        def send(key, _):
            nonlocal current
            actions.append(key)
            current = next(screens)
        switch_mode(lambda: current, send, lambda t:None, **options)
        return actions

    def test_switch_once_preserve_menu_and_battle(self):
        self.assertEqual(self.simulate(['world','menu','settings','classic','pick_simple','simple','menu']),
                         ['world','menu','settings','classic','pick_simple','simple'])
        self.assertEqual(self.simulate(['menu','settings','simple','menu','world'],return_world=True),
                         ['menu','settings','simple','menu'])
        self.assertEqual(self.simulate(['in_combat'], allow_combat=True), [])
        self.assertEqual(self.simulate(['fold','simple','world']), ['fold','simple'])

    def test_moved_target_or_unknown_never_retries(self):
        send = Mock()
        screens = iter([('classic',(1630,547)),('classic',(1630,547)),('simple',(1846,60))])
        with self.assertRaises(RuntimeError):
            switch_mode(lambda:next(screens),send,lambda t:None)
        send.assert_not_called()
        screens = iter([('pick_simple',(1630,708))]*3)
        now=[0.]
        with patch('src.daily_flow.battle_mode.monotonic',side_effect=lambda:now[0]), self.assertRaises(RuntimeError):
            switch_mode(lambda:next(screens,None),send,lambda t:now.__setitem__(0,now[0]+t))
        send.assert_called_once_with('pick_simple',(1630,708))

    def test_in_combat_4k_fallback_requires_lock_hint_when_simple_hud_is_low(self):
        has_lock = [False]

        def hit(name, x, y, r, b, threshold=.9):
            if name == 'settings_simple_hud':
                return (1789, 508) if threshold <= .64 else None
            if name == 'combat_e_key':
                return (1768, 897)
            if name == 'combat_shift':
                return (1811, 635)
            if name == 'combat_lock_hint':
                return (1819, 550) if has_lock[0] else None
            return None

        self.assertIsNone(classify(hit))
        has_lock[0] = True
        self.assertEqual(classify(hit), ('in_combat', None))
