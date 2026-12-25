"""希尔伯特旅馆独立实验入口。"""
from time import monotonic

from src import task_settings
from src.tasks.CombatTask import TIMEOUT, CombatTask
from src.daily_flow.modules import combat, hotel_difficulty, hotel_roster, hotel_special, hotel_strategy, hotel_policy
from src.daily_flow.modules.hotel import run_hotel


class HotelTask(CombatTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '希尔伯特旅馆（实验）'
        self.description = '实验功能。从大世界、主菜单或旅馆大厅开始，不购买、不重新挑战。按住 F10 停止。'
        self.instructions = ('实验功能，自动选人默认关闭。请从大世界、主菜单或旅馆大厅开始，避免从选人页接手时登记到错误难度。'
                             '按设置选择辉煌岁月难度，优先走战斗门，并按主控与流派智能选择催化剂、'
                             '礼宾卡和免费纪念品。跳过补给商人，已进店则退出，不购买。识别到退房结算页后退出，不重新挑战。'
                             '运行中会自动切回游戏前台并接管键鼠，按 F10 停止。')
        for option in (combat.SINGLE, combat.OPTIONAL['dodge'], '大招 Q', '技能 E'):
            self.default_config.pop(option, None)
        hotel_difficulty.configure(self)
        hotel_roster.configure(self)
        hotel_policy.configure(self)
        # 旅馆沿用专用的闪避开关和识别适配；普攻、格挡、闪避默认开启，开场锁敌默认关闭。
        self.default_config[combat.HOTEL_DODGE] = True
        self.default_config[hotel_strategy.CFG_SMART_CARDS] = True
        self.default_config[combat.OPTIONAL['parry']] = True
        self.default_config[hotel_special.CFG_CLAIM_REWARD] = False
        self.default_config[hotel_special.CFG_REWARD_MODE] = hotel_special.REWARD_MODES[0]
        self.config_type[hotel_special.CFG_REWARD_MODE] = {
            'type': 'drop_down',
            'options': list(hotel_special.REWARD_MODES),
        }
        self.default_config['总超时（秒）'] = 1800
        self.config_type['总超时（秒）'] = {'min': 60, 'max': 5400}
        self._hotel_deadline = None
        self.arrange_settings()

    def arrange_settings(self):
        descriptions = getattr(self, 'config_description', {})
        moved = {key: descriptions[key] for key in (
            hotel_roster.CFG_LINEUP, hotel_roster.CFG_AUTO_REGISTER, hotel_policy.TRACK, hotel_policy.WISHLIST)
            if key in descriptions}
        task_settings.arrange(
            self, [hotel_difficulty.MODE, hotel_roster.CFG_AUTO_ROSTER, hotel_policy.MODE],
            [hotel_roster.CFG_LINEUP, hotel_roster.CFG_ELEMENT, hotel_roster.CFG_STYLE,
             hotel_roster.CFG_AUTO_REGISTER, hotel_strategy.CFG_SMART_CARDS, hotel_policy.TRACK,
             hotel_policy.WISHLIST, combat.ATTACK, combat.LOCK_ONCE, combat.OPTIONAL['parry'],
             combat.HOTEL_DODGE, hotel_special.CFG_CLAIM_REWARD, hotel_special.CFG_REWARD_MODE, TIMEOUT],
            descriptions={
                **combat.DESCRIPTIONS,
                hotel_difficulty.MODE: '按登记页已解锁的档位选择。',
                hotel_roster.CFG_AUTO_ROSTER: '实验功能；缺少头像模板时请手动选人。',
                hotel_policy.MODE: '牌名不全或不在现行表时选中间。',
                hotel_roster.CFG_LINEUP: '按 1~4 号位填写角色名，留空则自动选人。',
                hotel_roster.CFG_AUTO_REGISTER: '关闭后选完人停在「选择角色」页。',
                hotel_policy.TRACK: '输出优先时按此流派匹配。',
                hotel_policy.WISHLIST: '逗号分隔，优先于流派和通用策略。',
                combat.HOTEL_DODGE: '核对战斗中的中央 Shift 和闪避提示。',
                hotel_special.CFG_CLAIM_REWARD: '默认关闭；开启后在 12F 弹窗消耗精力领取一次，绝不点放弃。',
                hotel_special.CFG_REWARD_MODE: '单倍消耗 60 精力，双倍消耗 120 精力；精力不足时安全关闭弹窗。',
            },
            tips={
                **combat.TIPS, **moved,
                hotel_difficulty.MODE: '最高-X 最低降到难度 I。',
                combat.HOTEL_DODGE: combat.TIPS[combat.OPTIONAL['dodge']],
            })

    def run(self):
        # WGC 可能在任务排队期间换过交互实例，首次输入前重新标记绑定。
        self.executor.interaction.on_run()
        return super().run()

    def check_exit_policy(self):
        super().check_exit_policy()
        if self._hotel_deadline is not None and monotonic() >= self._hotel_deadline:
            raise RuntimeError('旅馆任务达到总超时')

    def run_flow(self, native, lease, journal):
        self._hotel_deadline = monotonic() + int(self.config['总超时（秒）'])
        try:
            return run_hotel(self, native, lease, journal)
        finally:
            self._hotel_deadline = None
