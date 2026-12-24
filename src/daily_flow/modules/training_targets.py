"""按所选历练定位目标。地图只接受直达入口。"""
from src.daily_flow.modules.training_catalog import GROUPS, category, list_target
from src.daily_flow.modules.training_vision import Scene, _balance, _read

TARGET = '历练目标'
OFF = '不刷'
EXERCISE = '实战锻炼'

# 不按某个账号的传送状态筛选。周本的 60 精力编队页不套用普通副本结算。
TARGETS = tuple(name for group, names in GROUPS.items() if group != '重案回顾' for name in names)
_MAP_TEMPLATES = {EXERCISE:'map', '燃烧实验':'flame_map', '重力实验':'gravity_map',
                  '狼王的狩猎':'wolf_map', '乱党的骚动':'riot_map'}


def indirect(hit):
    return bool((hit('training_notice', 878, 360, 1046, 476, .86)
                 and hit('training_indirect', 655, 463, 1265, 591, .86))
                or (hit('training_track', 1664, 940, 1842, 1032, .85)
                    and hit('training_nearby', 1396, 940, 1595, 1032, .85)))


def direct(frame, hit):
    # 「前往 / 追踪」与「快速移动」在同一底栏。只接受完整的一枚长按钮。
    if indirect(hit):
        return None
    button = hit('training_travel', 1490, 932, 1793, 1035, .76)
    if (button and hit('training_direct_left', 1385, 943, 1496, 1040, .78)
            and hit('training_direct_right', 1755, 942, 1888, 1040, .78)
            and (frame[975:1000, 1460:1540, :3].min(axis=2) > 153).mean() > .80):
        return button


def _gate_label(items, target, group):
    titles = []
    groups = []
    for w in items:
        text = w.text.strip().replace(' ', '')
        if text == target:
            titles.append(w)
        elif text == group:
            groups.append(w)
    if not titles or not groups:
        return False
    if not all(hasattr(w, 'x') and hasattr(w, 'y') for w in (*titles, *groups)):
        return tuple(w.text.strip().replace(' ', '') for w in items) == (target, group)
    return any(
        abs(t.x - g.x) <= 0.05 and 0.005 <= g.y - t.y <= 0.08
        for t in titles for g in groups
    )


def recognize(frame, task, hit, target):
    if target not in TARGETS or indirect(hit):
        return Scene()

    def words(box):
        if not callable(getattr(task, 'ocr', None)):
            return ()
        return tuple(w.text.strip().replace(' ', '') for w in _read(task,frame,box))

    if hit('training_heading', 560,182,784,290,.90):
        step = list_target(frame, hit, target)
        if step:
            return Scene(*step, _balance(task,frame,1571))
        return Scene()

    if hit('training_travel_cost', 1482,851,1779,962,.76):
        point = direct(frame, hit)
        if point:
            marker = _MAP_TEMPLATES.get(target)
            title = marker and hit('training_'+marker,1362,14,1646,114,.85)
            if title or words((1412,33,1614,92)) == (target,):
                return Scene('travel',point)
        return Scene()

    if hit('hud_h',310,25,365,88,.75) or (hit('hud_h',310,25,365,88,.68) and hit('hud_tab',1780,1008,1895,1069,.80)):
        # 传送后只允许朝正前方的同名、同分类标记短距离接近。
        if target == EXERCISE and any(
                hit('training_'+key,580,160,1120,473,.72)
                for key in ('gate','gate_med','gate_mid','gate_walk','gate_near','portal1','portal2')):
            return Scene('gate_walk')
        if callable(getattr(task, 'ocr', None)) and _gate_label(_read(task, frame, (580,160,1120,464)), target, category(target)):
            return Scene('gate_walk')
    return Scene()
