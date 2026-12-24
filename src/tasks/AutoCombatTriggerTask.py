"""常驻自动战斗触发任务。探索、任务、boss 或限时副本进入战斗后松手即自动接管。"""
from time import monotonic

from ok import TriggerTask
from ok.task.exceptions import FinishedException, TaskDisabledException
from ok.ui.qt.kit import icon

from src import task_settings
from src.daily_flow.actions import LeaseBusy, acquire_window_lease
from src.daily_flow.modules import combat
from src.daily_flow.modules.combat import (
    ATTACK,
    OPTIONAL,
    Player,
    _manual_override_active,
    frame_hit,
    prompt_regions,
    run_combat,
)
from src.daily_flow.window_retry import INTERRUPTIONS, WindowTemporarilyBlocked

TIMEOUT = '总超时（秒）'
ANY_COMBAT = '任意战斗模式（含大世界/任务）'
IDLE_DELAY = '脱手接管延迟（秒）'
BG_INPUT = '优先后台输入（PostMessage，实验）'

_DESCRIPTIONS = {
    **combat.DESCRIPTIONS,
    ANY_COMBAT: '开启后可识别无倒计时的大世界、剧情与任务战斗。',
    IDLE_DELAY: '松开移动/系统键后等待接管的时间（后台模式下忽略切窗）。',
    BG_INPUT: '已实机验证：后台 PostMessage 普攻/化解/闪避全程不抢鼠标、不抢焦点。',
}
_TIPS = {
    **combat.TIPS,
    ANY_COMBAT: '要求右侧 E 键锚点以及「化解」「锁定」或中央提示至少命中一项，避免大世界冲刺误触。',
    IDLE_DELAY: '手动操作时自动让权松键；松手超过该时长后自动恢复接管。',
    BG_INPUT: '默认开启。关闭时改用弹性前台键鼠：鼠标晃动自动归位、切窗自动暂停等待恢复。',
}


def _f10_pressed():
    try:
        import win32api
        return bool(win32api.GetAsyncKeyState(0x79) & 0x8000)
    except Exception:
        return False


def _normalize_frame(raw):
    import cv2
    if raw is None or len(raw.shape) != 3 or raw.shape[2] < 3:
        return None
    h, w = raw.shape[:2]
    if (h, w) == (1080, 1920):
        return raw
    if h == 0 or abs(w / h - 16 / 9) > 0.015:
        return None
    return cv2.resize(raw[:, :, :3], (1920, 1080), interpolation=cv2.INTER_AREA)


class AutoCombatTriggerTask(TriggerTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '常驻自动战斗（F10 开关）'
        self.description = '快捷键：按 F10 一键开启/关闭常驻监听（也可停止运行中的任务）。进战松手自动接管，手动操作自动让权，脱战回到待机。'
        self.instructions = (
            '【快捷键开关】无需切回助手窗口，随时按一下 F10 即可开启或关闭常驻自动战斗；'
            '若其他手动任务正在运行，按 F10 会先停止该任务。\n'
            '开启后探索或做任务遇到战斗时只需松开移动键，助手会自动接管普攻、化解与闪避；'
            '切窗口、按住移动键或轻碰鼠标都不会终止监听，恢复后自动继续。'
        )
        self.trigger_interval = 0.25
        self._last_manual = 0.0
        self._last_status = ''
        self._hotkey_grace_until = 0.0
        self._in_combat = False
        self._last_reconnect_try = 0.0
        self._player = None
        self._player_key = None
        self.default_config.update({
            ATTACK: True,
            OPTIONAL['parry']: True,
            OPTIONAL['dodge']: True,
            ANY_COMBAT: True,
            IDLE_DELAY: 0.35,
            BG_INPUT: True,
            '大招 Q': False,
            '技能 E': False,
            TIMEOUT: 600,
        })
        self.config_type[TIMEOUT] = {'min': 10, 'max': 900}
        self.config_type[IDLE_DELAY] = {'min': 0.0, 'max': 5.0}
        self.arrange_settings()

    def arrange_settings(self):
        task_settings.arrange(
            self,
            [ATTACK, OPTIONAL['parry'], OPTIONAL['dodge'], ANY_COMBAT],
            [IDLE_DELAY, BG_INPUT, '大招 Q', '技能 E', TIMEOUT],
            descriptions=_DESCRIPTIONS,
            tips=_TIPS,
        )

    def load_config(self):
        task_settings.load(self, super().load_config, self.migrate_config)

    def migrate_config(self, raw, config):
        return task_settings.rename(raw, config, combat.RENAMED)

    def _ensure_executor_running(self):
        executor = getattr(self, 'executor', None)
        if executor is None:
            return
        exit_event = getattr(executor, 'exit_event', None)
        if exit_event is not None and exit_event.is_set():
            return
        if (getattr(executor, 'paused', False) or getattr(executor, 'thread', None) is None) and callable(
                getattr(executor, 'start', None)):
            try:
                executor.start()
            except Exception:
                pass

    def on_create(self):
        parent_on_create = getattr(super(), 'on_create', None)
        if callable(parent_on_create):
            parent_on_create()
        if getattr(self, 'enabled', False):
            self._ensure_executor_running()

    def enable(self):
        self._hotkey_grace_until = monotonic() + 0.65
        parent_enable = getattr(super(), 'enable', None)
        if callable(parent_enable):
            parent_enable()
        else:
            self.enabled = True
        self._ensure_executor_running()
        self._set_status('待机监听中（按 F10 关闭）')

    def _set_status(self, text):
        if text != self._last_status:
            self._last_status = text
            self.info_set('监听状态', text)

    def _get_player(self, features, frame):
        any_combat = self.config.get(ANY_COMBAT, True) is True
        parry_on = self.config.get(OPTIONAL['parry']) is True
        dodge_on = self.config.get(OPTIONAL['dodge']) is True
        key = (any_combat, parry_on, dodge_on)
        if self._player is None or self._player_key != key:
            if not features.check_size(frame):
                return None
            prompts_cfg = prompt_regions(features, self.config)
            self._player = Player(prompts_cfg, any_combat=any_combat)
            self._player_key = key
        return self._player

    def _is_game_foreground(self):
        try:
            import win32gui
            hwnd_window = getattr(getattr(self.executor, 'method', None), 'hwnd_window', None)
            hwnd = getattr(hwnd_window, 'hwnd', 0)
            return bool(hwnd) and win32gui.GetForegroundWindow() == hwnd
        except Exception:
            return False

    def _cleanup_native(self, native):
        if native is None:
            return
        on_destroy = getattr(native, 'on_destroy', None)
        if callable(on_destroy):
            try:
                on_destroy()
            except Exception:
                pass
            return
        monitors = getattr(getattr(native, 'hwnd_window', None), 'visible_monitors', None)
        if monitors is not None and native in monitors:
            monitors.remove(native)

    def run(self):
        try:
            in_grace = monotonic() < getattr(self, '_hotkey_grace_until', 0.0)
            if not in_grace and _f10_pressed():
                self._set_status('已关闭（按 F10 开启）')
                self.disable()
                raise TaskDisabledException()

            executor = self.executor
            raw = getattr(executor, 'frame', None)
            frame = _normalize_frame(raw)
            if frame is None:
                now_ts = monotonic()
                if now_ts - getattr(self, '_last_reconnect_try', 0.0) >= 2.0:
                    self._last_reconnect_try = now_ts
                    try:
                        from src.windows import _schedule_auto_connect
                        _schedule_auto_connect()
                    except Exception:
                        pass
                self._set_status('待机监听中（等待游戏画面 · 按 F10 关闭）')
                return False

            features = executor.feature_set
            player = self._get_player(features, frame)
            if player is None:
                self._set_status('待机监听中（按 F10 关闭）')
                return False

            hit = frame_hit(frame, features)
            state = player.step(frame, self, hit)
            if state['page'] != 'combat':
                self._last_manual = 0.0
                self._set_status('待机监听中（按 F10 关闭）')
                return False

            use_bg = self.config.get(BG_INPUT, True) is True
            idle_delay = max(0.0, float(self.config.get(IDLE_DELAY, 0.35)))
            now = monotonic()
            game_fg = self._is_game_foreground()
            hwnd = getattr(getattr(getattr(executor, 'method', None), 'hwnd_window', None), 'hwnd', 0)
            dummy_native = type('_Probe', (), {'is_background': use_bg, 'is_child_session': False, 'target': hwnd})()
            waiting_focus = not use_bg and not game_fg
            waiting_keys = game_fg and _manual_override_active(dummy_native)
            if waiting_focus or waiting_keys:
                self._last_manual = now
                self._set_status('战斗中 · 等待切回游戏' if waiting_focus else '战斗中 · 等待松手接管')
                return False

            if self._last_manual > 0 and now - self._last_manual < idle_delay:
                self._set_status('战斗中 · 等待松手接管')
                return False

            try:
                lease = acquire_window_lease()
            except LeaseBusy:
                self._set_status('其他任务运行中，暂不接管')
                return False

            native = None
            INTERRUPTIONS.clear()
            self._in_combat = True
            try:
                native = executor.interaction.foreground_input(
                    allow_pending=True,
                    no_steal_focus=True,
                    background=use_bg,
                    refresh=True,
                )
                self._set_status('正在自动战斗（按 F10 关闭）')
                result = run_combat(
                    self,
                    native,
                    lease,
                    journal=None,
                    any_combat=self.config.get(ANY_COMBAT, True) is True,
                    idle_delay=idle_delay,
                    lost_timeout=2.0,
                    allow_manual_skills=True,
                )
                self._last_manual = 0.0
                self._set_status(f'本场结束，返回待机（{result}）')
                return True
            except (TaskDisabledException, FinishedException):
                raise
            except WindowTemporarilyBlocked:
                self._last_manual = monotonic()
                self._set_status('战斗中 · 等待切回游戏')
                return False
            except Exception as error:
                if INTERRUPTIONS.hard_stop is not None or _f10_pressed():
                    self._set_status('已关闭（按 F10 开启）')
                    self.disable()
                    return False
                self.log_warning(f'常驻自动战斗本轮异常，已返回待机监听：{error}', screenshot=False)
                self._last_manual = monotonic()
                self._set_status('待机监听中（上轮中断已恢复）')
                return False
            finally:
                self._in_combat = False
                self._cleanup_native(native)
                lease.release()
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as error:
            self.log_warning(f'常驻自动战斗监听异常，保持开启：{error}', screenshot=False)
            self._set_status('待机监听中')
            return False
