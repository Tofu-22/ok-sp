"""独立手动入口。支持大世界/任务/限时战斗，弹性前台与让权恢复。"""
from ok import BaseTask
from ok.task.exceptions import TaskDisabledException
from ok.ui.qt.kit import icon

from src import task_settings
from src.daily_flow.actions import acquire_window_lease
from src.daily_flow import battle_mode
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules import combat
from src.daily_flow.modules.combat import ATTACK, LOCK_ONCE, OPTIONAL, SINGLE, run_combat

TIMEOUT = '总超时（秒）'
ANY_COMBAT = '任意战斗模式（含大世界/任务）'
BG_INPUT = '优先后台输入（PostMessage，实验）'


class CombatTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '自动战斗'
        self.description = '支持限时与大世界/任务战斗，后台不抢鼠标焦点，切窗/按键自动让权。按 F10 停止。'
        self.instructions = ('进入战斗后运行。默认长按左键普攻，看到时缓中央的化解或闪避提示时按一次右键或 Shift；'
                             'Q/E 默认交给游戏处理。切窗、遮挡或手动操作时自动松键让权并在恢复后继续；'
                             '按 F10 可停止当前战斗，或在空闲时一键开关「常驻自动战斗」。')
        # 普攻、格挡、闪避默认开启；开场锁敌、无计时旧选项和 Q/E 默认关闭。
        self.default_config.update({ATTACK: True, OPTIONAL['parry']: True, OPTIONAL['dodge']: True,
                                    LOCK_ONCE: False, SINGLE: False,
                                    '大招 Q': False, '技能 E': False,
                                    TIMEOUT: 300})
        self.config_type[TIMEOUT] = {'min': 10, 'max': 900}
        if type(self) is CombatTask:  # 子类改完自身设置后再排；仅独立战斗任务添加以下两项。
            self.default_config.update({ANY_COMBAT: True, BG_INPUT: True})
            self.arrange_settings()

    def arrange_settings(self):
        task_settings.arrange(
            self, [ATTACK, OPTIONAL['parry'], OPTIONAL['dodge'], ANY_COMBAT],
            [LOCK_ONCE, SINGLE, BG_INPUT, '大招 Q', '技能 E', TIMEOUT],
            descriptions={
                **combat.DESCRIPTIONS,
                ANY_COMBAT: '开启后可识别无倒计时的大世界、剧情与任务战斗。',
                BG_INPUT: '后台 PostMessage 战斗，全程不抢鼠标、不抢焦点。',
            },
            tips=combat.TIPS)

    def load_config(self):
        task_settings.load(self, super().load_config, self.migrate_config)

    def migrate_config(self, raw, config):
        return task_settings.rename(raw, config, combat.RENAMED)

    def check_exit_policy(self):
        if (getattr(self, 'exit_after_task', False)
                or getattr(self.executor, 'exit_after_task', False)
                or self.config.get('Exit After Task')):
            self.log_warning('战斗任务不允许完成后退出游戏，请先关闭该设置。', screenshot=False)
            raise TaskDisabledException()

    def run(self):
        self.check_exit_policy()
        journal = ActionJournal()
        with acquire_window_lease() as lease:
            is_standalone = type(self) is CombatTask
            if not is_standalone:
                journal.assert_clear()
            use_bg = self.config.get(BG_INPUT, False) is True
            native = self.executor.interaction.foreground_input(
                allow_pending=is_standalone,
                background=use_bg,
            )
            try:
                result = self.run_flow(native, lease, journal)
                self.check_exit_policy()
                self.info_set('结果', result)
            finally:
                on_destroy = getattr(native, 'on_destroy', None)
                if callable(on_destroy):
                    on_destroy()
                else:
                    monitors = native.hwnd_window.visible_monitors
                    if native in monitors:
                        monitors.remove(native)

    def run_flow(self, native, lease, journal=None):
        if battle_mode.available():
            try:
                battle_mode.ensure_simple(self, native, lease, journal, combat=True)
            except Exception as error:
                self.info_set('操作模式', f'未自动切换简化模式，继续战斗：{error}')
        return run_combat(self, native, lease, journal,
                          any_combat=self.config.get(ANY_COMBAT, False) is True)
