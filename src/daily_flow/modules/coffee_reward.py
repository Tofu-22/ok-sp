"""咖啡工坊结算。仅在本轮预算和授权范围内允许一次提交。"""
# Two/three-button layouts and red cost check adapted from
# silverpalace-auto/coffee/coffee.py (cb9afc49).
# Copyright (c) 2026 Gloaming02 MIT — licenses/silverpalace-auto-MIT.txt
from dataclasses import dataclass
import re

from src.daily_flow.contracts import ActionPlan
from src.daily_flow.ocr import read_region_words as _read
from src.daily_flow.reward_budget import claim_allowed
from src.daily_flow.window_retry import WindowRetry, read_guarded

COST = 20
AMOUNT = 20000


@dataclass(frozen=True)
class Reward:
    state: str
    energy: int
    cost: int
    point: tuple[int, int] | None
    amount: int
    two_buttons: bool = False


def _layout(frame, task, hit):
    if frame is None or frame.shape[:2] != (1080, 1920):
        return None
    if (frame[390:724:6, 540:1290:6, :3].min(axis=2) > 208).mean() > .79:
        return None
    if not hit('coffee_complete', 839, 151, 1080, 244, .82):
        return None
    if not hit('coffee_stars', 960, 216, 1138, 300, .83):
        # 速刷可能仅一星，仍必须看清标题和经营评分。按钮和费用另行独立确认。
        if not task or _read(frame, task, 820, 150, 1130, 316) != ('营业完成', '经营评分'):
            return None
    # 两种布局一起搜索，出现两个领取目标时由 unique_hit 拒绝。
    claim = hit('coffee_claim', 1110, 945, 1496, 1040, .74)
    paid = hit('coffee_paid', 853, 520, 1067, 652, .85)
    if bool(claim) == bool(paid):
        return None
    skip = hit('coffee_skip', 520, 945, 752, 1040, .85)
    if claim and 1270 <= claim[0] <= 1320:
        again = hit('coffee_again', 853, 946, 1067, 1039, .84)
        if again and skip:
            return 'three', claim, again, None
        return None
    if claim:
        if (1180 <= claim[0] <= 1240 and not hit('coffee_again', 853, 946, 1067, 1039, .84)
                and (_read(frame, task, 560, 956, 820, 1022) in (('跳过',), ('跳过并退出',), ('退出',))
                     or _read(frame, task, 490, 956, 745, 1022) in (('跳过',), ('跳过并退出',), ('退出',)))):
            return 'two', claim, None, None
        return None
    # “跳过并退出”也会匹配“退出”，必须排除跳过并核对两个按钮。
    exit_point = hit('coffee_exit', 616, 945, 795, 1040, .85)
    again = hit('coffee_again', 1110, 946, 1310, 1039, .84)
    if exit_point and again and not skip:
        return 'paid', None, again, exit_point


def result_view(frame, task, hit):
    layout = _layout(frame, task, hit)
    if layout:
        kind, _, again, exit_point = layout
        return {'page': 'result', 'won': True, 'again': again, 'next': None, 'last': None,
                'exit': exit_point, 'layout': kind}


def read_reward(frame, task, hit):
    """只支持能确认的 20 行程、1/1 和 20000 奖励。不得按营业模式推定单价。"""
    layout = _layout(frame, task, hit)
    if not layout:
        return None
    kind, claim, _, _ = layout
    words = _read(frame, task, 1735, 29, 1843, 91)
    found = len(words) == 1 and re.fullmatch(r'([0-9]{1,3})/300', words[0])
    if not found or int(found[1]) > 300:
        return None
    energy = int(found[1])
    if claim:
        if energy < COST or not 968 <= claim[1] <= 1010:
            return None
        dx = 0 if kind == 'three' else claim[0]-1298
        cost = frame[925:952, 1332+dx:1362+dx, :3]
        if ((cost[:, :, 2] > 150) & (cost[:, :, 1] < 100)).sum() > 30:
            return None
        # 分行取字，避开右侧指针与 1/1 上方的宝箱花纹。
        if (_read(frame, task, 1190+dx, 900, 1384+dx, 953) != ('消耗:', '20')
                or _read(frame, task, 1228+dx, 958, 1346+dx, 1012) != ('领取奖励',)):
            return None
        if _read(frame, task, 895, 574, 1026, 657) != ('1/1', '耗费空闲行程'):
            return None
        if _read(frame, task, 895, 705, 1034, 768) != (str(AMOUNT),):
            return None
        return Reward('ready', energy, COST, claim, 0, kind == 'two')
    if (_read(frame, task, 864, 372, 1054, 450) != ('获得道具',)
            or _read(frame, task, 899, 534, 1026, 648) != (str(AMOUNT),)):
        return None
    return Reward('paid', energy, 0, None, AMOUNT)


def verified(before, after):
    """核对领取前后界面和行程差额。仅说明显示获得道具，不等于已核对库存。"""
    return bool(before and after and before.state == 'ready' and before.point
                and before.cost == COST and before.amount == 0 and after.state == 'paid'
                and after.point is None and after.cost == 0 and after.amount == AMOUNT
                and 0 <= after.energy < before.energy <= 300
                and before.energy - after.energy == before.cost)


def claim_once(task, native, lease, journal, read, guard, budget) -> int:
    """read 每次使用新的游戏帧。只返回已核验的消耗，结果不明时停机并保留记录。"""
    if not claim_allowed(task.config, budget, COST):
        return 0
    scope = journal.coffee_reward() if hasattr(journal, 'coffee_reward') else journal
    retry = WindowRetry(task)

    def check():
        lease.assert_valid()
        guard()

    def observe():
        return read_guarded(retry, check, read)

    scope.assert_clear()
    before = observe()
    if (not before or before.state != 'ready' or before.cost != COST
            or not COST <= before.energy <= 300 or before.amount != 0 or not before.point):
        return 0
    x, y = before.point
    in_button = 1180 <= x <= 1240 if before.two_buttons else 1270 <= x <= 1320
    if not in_button or not 968 <= y <= 1010:
        return 0
    task.sleep(.12)
    if observe() != before or observe() != before:
        return 0
    if not claim_allowed(task.config, budget, COST):
        return 0
    plan = ActionPlan('coffee', 'coffee_reward', 'result', 'coffee_claim',
                      f'空闲行程 {before.energy} → {before.energy-COST}，获得道具 {AMOUNT}', mutating=True)
    token = scope.begin(plan)
    if not token:
        raise RuntimeError('咖啡工坊领奖记录缺失，未提交')
    try:
        def input_guard():
            check()
            if not claim_allowed(task.config, budget, COST):
                raise RuntimeError('咖啡领取次数或剩余行程无效')

        input_guard()
        native.click_client('coffee_claim', before.point, input_guard)
        previous = None
        for _ in range(26):
            task.sleep(.15)
            after = observe()
            if verified(before, after):
                if after == previous:
                    scope.confirm(token, plan.expected_effect)
                    return COST
                previous = after
            else:
                previous = None
        raise RuntimeError('未确认连续两帧一致的到账画面')
    except Exception as error:
        scope.mark_uncertain(token, '咖啡工坊领奖未核验：' + type(error).__name__)
        raise RuntimeError('咖啡工坊领奖结果不明，保留待核验记录，不重试') from error
