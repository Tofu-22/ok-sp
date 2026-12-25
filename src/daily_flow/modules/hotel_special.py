"""旅馆特殊页与免费纪念品选择，识别补给商店和退房出口，不购买或领取奖励。"""
from src.daily_flow.ocr import read_region_words as _read

MODAL_TITLE = (466, 262, 626, 326)
BATTLE_TITLE = (815, 207, 1104, 279)
SUMMARY_TITLE = (835, 29, 1078, 86)
ROOM_TITLE = (101, 45, 259, 94)
CHOICE_COST = (1550, 888, 1880, 951)
CHOICE_LABEL = (1660, 955, 1790, 1019)
# 实录按钮金底在 y=960..1015。让指针留在下一页灰按钮检测区下方、文字裁区左侧。
CHOICE_CONFIRM = (1610, 1008)
SHOP_PAGE = '已识别商店，未购买'
SHOP_BUY = (1580, 965, 1743, 1015)
SHOP_EXIT = ('退出补给商店', 'esc')
SOUVENIR_STOP = '未确认免费纪念品选择状态，未选择或确认，请手动处理'

MODALS = {
    '住宿激励': '住宿激励可能消耗 60/120 精力，未领取或放弃，请手动处理',
    '客房寻珍': '这是终止结算确认，未提交，请手动处理',
}


def stop_reason(frame, task) -> str | None:
    """基于实录标题裁区的精确匹配；仅读取，未知画面不猜测。"""
    shape = getattr(frame, 'shape', ())
    if len(shape) != 3 or shape[:2] != (1080, 1920) or shape[2] < 3:
        return None
    if not callable(getattr(task, 'ocr', None)):
        return None

    modal = _read(frame, task, *MODAL_TITLE)
    modal_text = ''.join(modal)
    if reason := MODALS.get(modal_text):
        # 房内世界标签「住宿激励」可能飘过 MODAL_TITLE 区域，须同步核对弹窗副标题。
        if modal_text != '住宿激励' or '消耗精力获得住宿激励' in ''.join(_read(frame, task, *REWARD_SUBTITLE_BOX)):
            return reason
    if ''.join(_read(frame, task, *BATTLE_TITLE)) == '战斗失败':
        return '旅馆战斗失败，未终止结算或重新挑战'
    if ''.join(_read(frame, task, *SUMMARY_TITLE)) == '住宿中止':
        return '住宿中止，不视为通关，未退出或重新挑战'
    title = _read(frame, task, *ROOM_TITLE)
    if ''.join(title) in ('商店', '补给商店') and ''.join(_read(frame, task, *SHOP_BUY)) in ('购买','F购买'):
        if modal:
            return '商店有弹窗，未购买或退出'
        return SHOP_PAGE
    if ''.join(title) == '纪念品选择':
        return SOUVENIR_STOP
    return None


def hotel_shop_identity(frame, task):
    """从商店内启动时，通用商店标题和购买按钮不足以确认旅馆。"""
    if ''.join(_read(frame, task, *ROOM_TITLE)) == '补给商店':
        return True
    words = task.ocr(frame=frame[:, :, :3], x=40/1920, y=20/1080,
                     to_x=1880/1920, to_y=940/1080, threshold=.8)
    labels = {str(getattr(word, 'name', '')).strip() for word in words or ()}
    return ('入住招待券' in labels or '希尔伯特旅馆' in labels
            or len(labels & {'催化剂', '礼宾卡', '纪念品'}) >= 2)


SUMMARY_EXIT = ('退出退房结算', (716, 989))


def summary_exit(frame, task, room=None):
    """只点通关结算页左侧退出，避开右侧重新挑战和奖励区。"""
    if getattr(frame, 'shape', ())[:2] != (1080,1920):
        return None
    if ''.join(_read(frame,task,*SUMMARY_TITLE)) != '退房离店':
        return None
    counter = ''.join(_read(frame,task,962,79,1060,131)).split('/')
    if (len(counter)!=2 or counter[0]!=counter[1] or not counter[0].isdecimal()
            or not 1<=len(counter[0])<=2 or int(counter[0])<1):
        return None
    if room and tuple(map(int,counter)) != room:
        return None
    if (not _read(frame,task,*MODAL_TITLE)
            and ''.join(_read(frame,task,730,952,861,1026))=='退出'
            and ''.join(_read(frame,task,1050,952,1220,1026))=='重新挑战'):
        return SUMMARY_EXIT
    return None


def checkout_prompt(frame, task):
    if getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return False
    text = ''.join(_read(frame, task, 72, 287, 365, 328))
    return text == '交互后结算本局' or (
        text.startswith('交互后结算本局') and all(ch in '住宿激励退房离店' for ch in text[7:])
    )


def checkout_marker(frame):
    """退房蓝色门柱的中心偏差和宽度；多个候选时不移动。"""
    import cv2
    import numpy as np
    b,g,r = cv2.split(frame[55:975,160:1760,:3])
    mask = ((b>90)&(cv2.subtract(b,r)>38)&(cv2.subtract(b,g)>10)).astype('uint8')
    connected = cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((7,7),np.uint8))
    candidates = []
    for x,y,w,h,n in cv2.connectedComponentsWithStats(connected)[2][1:]:
        x,y,w,h,n = map(int,(x,y,w,h,n))
        if not (26<=w<=420 and 1.45*w<=h<=5.5*w and n>=1750):
            continue
        # 门扇打开后人物会遮住下半部分；顶部拱形和贯通的侧框仍可见。
        body = connected[y:y+h,x:x+w]
        opened = (w>=130 and body[:h//4].mean()>.38
                  and max(body[:,:w//5].any(1).mean(),body[:,-w//5:].any(1).mean())>.8)
        # 侧视角/远距离下退房蓝门呈窄竖光柱（旁侧住宿激励悬浮体拉宽外接框，或高宽比可达 ~4.2）。
        pillar = (w>=26 and body.any(axis=1).mean()>=.85 and body.mean(axis=0).max()>=.75)
        # 蓝柱飘到左侧 HUD 后方时，白色任务文字横穿柱身会拉低列覆盖率，须收紧在左侧高细柱。
        hud_pillar = (x + 160 + w // 2 < 420 and 26 <= w <= 65 and h >= 3.0 * w
                      and body.any(axis=1).mean() >= .95 and body.mean(axis=0).max() >= .50)
        if n>=w*h*.48 or opened or pillar or hud_pillar:
            candidates.append((x+160+w//2,y+55,w))
    return candidates[0] if len(candidates)==1 else None


CFG_CLAIM_REWARD = '领取住宿激励（消耗精力）'
CFG_REWARD_MODE = '住宿激励倍数'
REWARD_MODES = ('单倍', '双倍')
REWARD_SINGLE_BTN = (968, 761)
REWARD_DOUBLE_BTN = (1310, 761)
REWARD_CLOSE_BTN = (1448, 290)
REWARD_SINGLE_BOX = (818, 733, 1119, 789)
REWARD_DOUBLE_BOX = (1158, 733, 1462, 789)
REWARD_STAMINA_BOX = (1700, 28, 1890, 90)
REWARD_SUBTITLE_BOX = (820, 520, 1100, 575)
REWARD_CLAIM_SINGLE = ('领取住宿激励·单倍', REWARD_SINGLE_BTN)
REWARD_CLAIM_DOUBLE = ('领取住宿激励·双倍', REWARD_DOUBLE_BTN)
REWARD_CLOSE = ('关闭住宿激励', REWARD_CLOSE_BTN)


def parse_stamina_balance(words) -> int | None:
    """从右上角精力栏（如 '78/240'）读取当前可用精力数值。"""
    import re
    text = ''.join(words or ())
    match = re.search(r'(\d{1,4})/(\d{2,4})', text)
    if not match:
        return None
    cur, cap = int(match.group(1)), int(match.group(2))
    return cur if 0 <= cur <= 9999 and 10 <= cap <= 9999 else None


def reward_modal_action(frame, task):
    """仅当用户显式开启「领取住宿激励（消耗精力）」时处理住宿激励弹窗；绝不点击「放弃」。"""
    cfg = getattr(task, 'config', None) or {}
    if cfg.get(CFG_CLAIM_REWARD, False) is not True:
        return None
    if getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return None
    if ''.join(_read(frame, task, *MODAL_TITLE)) != '住宿激励':
        return None
    if '消耗精力获得住宿激励' not in ''.join(_read(frame, task, *REWARD_SUBTITLE_BOX)):
        return None
    stamina = parse_stamina_balance(_read(frame, task, *REWARD_STAMINA_BOX))
    if stamina is None:
        return None
    mode = cfg.get(CFG_REWARD_MODE, REWARD_MODES[0])
    if mode == REWARD_MODES[1]:
        cost, box, label_kw, action = 120, REWARD_DOUBLE_BOX, '双倍领取', REWARD_CLAIM_DOUBLE
    else:
        cost, box, label_kw, action = 60, REWARD_SINGLE_BOX, '单倍领取', REWARD_CLAIM_SINGLE
    if stamina < cost:
        return REWARD_CLOSE
    btn_text = ''.join(_read(frame, task, *box))
    if label_kw not in btn_text or str(cost) not in btn_text:
        return None
    x1, y1, x2, y2 = box
    patch = frame[y1:y2, x1:x2, :3]
    if patch.size == 0:
        return None
    gold = (
        (patch[:, :, 2] > 180)
        & (patch[:, :, 1] > 165)
        & (patch[:, :, 2].astype('int16') - patch[:, :, 0].astype('int16') > 35)
    )
    if float(gold.mean()) < 0.45:
        return None
    return action


def checkout_offset(marker):
    x,_,width = marker
    return x - max(710, 960-round(width*1.05))


def checkout_action(frame, task, *, tracked=False, want_reward=False):
    if not checkout_prompt(frame,task):
        return None
    label = ''.join(_read(frame,task,1050,537,1300,590))
    key = ''.join(_read(frame,task,920,540,970,585))
    if key or label:
        if (key=='F' and label=='退房离店'
                and ''.join(_read(frame,task,870,505,1310,610))=='F退房离店'):
            return '退房离店','f'
        if want_reward and key == 'F' and '领取奖励' in label:
            return '打开住宿激励', 'f'
        return None
    marker = checkout_marker(frame)
    if not marker:
        # 仅在未锁定且末房任务仍然明确时环视。锁定后不因人物遮挡甩镜头。
        return None if tracked else ('寻找退房离店','checkout_scan')
    x,y,width = marker
    if not tracked:
        title = ''.join(_read(frame,task,x-130,max(0,y-170),x+130,y))
        # 钩索会覆盖门名最后一个字。此处只允许靠近已核对的蓝门，
        # 按 F 仍须在中央交互条完整读到「F退房离店」（或开启领奖时的「F领取奖励」）。
        allowed_titles = ('退房离店', '住宿激励') if want_reward else ('退房离店',)
        if (not any(t in title for t in allowed_titles)
                and title not in ('退房离F钩索','退房离钩索')):
            return None
    offset = checkout_offset(marker)
    if abs(offset) > (160 if width < 110 else 85):
        if width>=135 and abs(offset)<=320:
            return '横移对准退房点','checkout_a' if offset<0 else 'checkout_d'
        return '对准退房离店','checkout_left' if offset<0 else 'checkout_right'
    return '靠近退房离店','checkout_walk'


def event_target(frame, task):
    """只按当前任务提示接近蓝色目标，不把事件门或商人当交互点。"""
    if getattr(frame, 'shape', ())[:2] != (1080,1920):
        return None
    if ''.join(_read(frame,task,72,287,365,328)) != '与目标交互后进行随机事件':
        return None
    key = ''.join(_read(frame,task,920,540,970,585))
    option = ''.join(_read(frame,task,1050,537,1300,590))
    if key or option:
        if key == 'F' and option == '开启事件' and ''.join(_read(frame,task,870,505,1310,610)) == 'F开启事件':
            return '电话开启随机事件','f'
        return None
    marker = phone_marker(frame)
    if marker is None:
        return None
    offset,width = marker
    if width>=40 and 90<abs(offset)<=360:
        return '横移靠近电话', 'phone_a' if offset<0 else 'phone_d'
    if abs(offset) > 90:
        return '对准事件电话', 'phone_left' if offset < 0 else 'phone_right'
    return '靠近随机事件','event_step'


def battle_start_marker(frame):
    """「与目标交互后开启战斗」时，唯一粉白发光沙漏相对前进线的偏差和宽度。"""
    import cv2
    import numpy as np
    if frame is None or getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return None
    sub = frame[100:680, 200:1720, :3].astype(np.int16)
    b, g, r = cv2.split(sub)
    # 粉白发光沙漏：R 高、G/B 均衡偏粉，避开暖红地毯与金黄壁灯。
    pink = ((r > 185) & (b > 110) & (g > 110) & (r - g > 30)
            & (r - b > 20) & (r - b < 90) & (np.abs(b - g) <= 22)).astype('uint8')
    groups = cv2.morphologyEx(pink, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
    targets = []
    for x, y, w, h, n in cv2.connectedComponentsWithStats(groups)[2][1:]:
        x, y, w, h, n = map(int, (x, y, w, h, n))
        if 25 <= w <= 260 and 55 <= h <= 360 and n >= 800 and h >= 1.15 * w:
            targets.append((200 + x + w // 2, w))
    if len(targets) != 1:
        return None
    center, width = targets[0]
    return center - max(740, min(920, 960 - round(width * 0.6))), width


def battle_start_target(frame, task):
    """仅当明确提示「与目标交互后开启战斗」且中央交互条未出现时，接近唯一粉色沙漏。"""
    if getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return None
    if ''.join(_read(frame, task, 72, 287, 365, 328)) != '与目标交互后开启战斗':
        return None
    if _read(frame, task, 920, 540, 970, 585) or _read(frame, task, 1050, 537, 1300, 590):
        return None
    marker = battle_start_marker(frame)
    if marker is None:
        return '寻找战斗沙漏', 'battle_scan'
    offset, width = marker
    if width >= 40 and 90 < abs(offset) <= 360:
        return '横移靠近战斗沙漏', 'battle_a' if offset < 0 else 'battle_d'
    if abs(offset) > 90:
        return '对准战斗沙漏', 'battle_left' if offset < 0 else 'battle_right'
    return '靠近开启战斗', 'battle_step'


EVENT_CONTINUE = ('关闭事件增益展示', (960, 950))


def event_continue(frame, task, *, hud_visible=False):
    """仅由电话事件免费选牌确认后的短窗口调用，点击下方空白一次。"""
    if getattr(frame, 'shape', ())[:2] != (1080,1920):
        return None
    if any(_read(frame,task,*box) for box in (MODAL_TITLE, CHOICE_COST, CHOICE_LABEL)):
        return None
    if ''.join(_read(frame,task,*ROOM_TITLE)) in ('纪念品选择','礼宾卡选择','催化剂选择','商店','补给商店'):
        return None
    if ''.join(_read(frame,task,*SUMMARY_TITLE)) in ('退房离店','住宿中止','战斗失败'):
        return None
    bottom = ''.join(_read(frame,task,560,840,1360,1060))
    if any(word in bottom for word in ('购买','确认','消耗','领取','放弃','退出','挑战','兑换')):
        return None
    if any(word in bottom for word in ('点击空白','点击任意','点击屏幕','点击继续','轻触空白')):
        return EVENT_CONTINUE
    # 部分展示不写继续提示。只在 HUD 隐去、中央有内容且落点为空时补点。
    if hud_visible or _read(frame,task,72,287,365,328):
        return None
    title = ''.join(_read(frame,task,825,199,1100,275))
    if title not in ('已获得','获得增益','获得礼宾卡','获得催化剂','获得纪念品','获得效果'):
        return None
    # 留出鼠标悬停时的光标位置，落点左右不能有文字或按钮。
    for x in (840,1000):
        patch = frame[925:975,x:x+80,:3]
        if patch.mean()>125 or (patch.min(axis=2)>170).mean()>.02:
            return None
    return EVENT_CONTINUE


CARD_GAIN_DISMISS = ('关闭获得卡牌展示', (960, 950))
CARD_GAIN_HEADER = (850, 28, 1080, 96)
REWARD_GAIN_HEADER = (825, 199, 1100, 275)
CARD_GAIN_BOTTOM = (560, 840, 1360, 1060)
_CARD_GAIN_HEADERS = frozenset({
    '获得礼宾卡', '获得催化剂', '获得纪念品', '获得增益', '获得效果', '已获得',
    '礼宾卡升级', '催化剂升级', '纪念品升级', '卡牌升级', '已升级', '已强化',
})
_CARD_GAIN_FORBIDDEN = (
    '购买', '确认', '消耗', '领取', '放弃', '退出', '挑战', '兑换',
    '精力', '银币', '招待券', '终止', '失败', '中止',
)
_DISMISS_PROMPTS = ('点击空白', '点击任意', '点击屏幕', '点击继续', '轻触空白')


def card_gain_dismiss(frame, task):
    """识别战后/选卡后的单卡获得或升级展示页（顶栏「获得礼宾卡」/奖励「已获得」/催化剂「Bonus」+ 底栏「点击空白处关闭」），仅点下方空白。"""
    if getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return None
    if any(_read(frame, task, *box) for box in (MODAL_TITLE, CHOICE_COST, CHOICE_LABEL)):
        return None
    room_title = ''.join(_read(frame, task, *ROOM_TITLE))
    if room_title in ('商店', '补给商店'):
        return None
    if ''.join(_read(frame, task, *SUMMARY_TITLE)) in ('退房离店', '住宿中止', '战斗失败'):
        return None
    bottom = ''.join(_read(frame, task, *CARD_GAIN_BOTTOM))
    if not bottom or any(word in bottom for word in _CARD_GAIN_FORBIDDEN):
        return None
    if not any(word in bottom for word in _DISMISS_PROMPTS):
        return None
    if room_title in ('纪念品选择', '礼宾卡选择', '催化剂选择'):
        # 选卡后原位弹出的单卡 Bonus/升级展示（左/右两翼全暗，无确认按钮与费用）。
        lf = frame[300:700, 320:680, :3]
        rf = frame[300:700, 1240:1600, :3]
        if (lf.size == 0 or rf.size == 0
                or lf.mean() > 65 or rf.mean() > 65
                or (lf.min(axis=2) > 150).mean() > 0.01
                or (rf.min(axis=2) > 150).mean() > 0.01):
            return None
        center = frame[240:760, 790:1130, :3]
        if center.size == 0 or center.mean() < 60:
            return None
    else:
        raw_header = ''.join(_read(frame, task, *CARD_GAIN_HEADER))
        if any(word in raw_header for word in _CARD_GAIN_FORBIDDEN):
            return None
        header_zh = ''.join(ch for ch in raw_header if '\u4e00' <= ch <= '\u9fff')
        if header_zh not in _CARD_GAIN_HEADERS:
            raw_lower = ''.join(_read(frame, task, *REWARD_GAIN_HEADER))
            if any(word in raw_lower for word in _CARD_GAIN_FORBIDDEN):
                return None
            lower_zh = ''.join(ch for ch in raw_lower if '\u4e00' <= ch <= '\u9fff')
            if lower_zh not in _CARD_GAIN_HEADERS:
                return None
    # 确保点击落点 (960, 950) 处于暗色空白背景，避开按钮和卡片主体。
    x, y = CARD_GAIN_DISMISS[1]
    patch = frame[y - 25:y + 25, x - 40:x + 40, :3]
    if patch.size == 0 or patch.mean() > 90 or (patch.min(axis=2) > 150).mean() > 0.02:
        return None
    return CARD_GAIN_DISMISS


REFORGE_CONFIRM = ('确认催化剂重塑', 'f')
REFORGE_HEADER = (820, 28, 1120, 96)


def reforge_confirm(frame, task):
    """识别免费的「催化剂重塑」确认页（无中文弹窗、无费用、金色 [F] 确认），按 F 确认。"""
    if getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return None
    if ''.join(_read(frame, task, *ROOM_TITLE)) != '催化剂重塑':
        return None
    if _has_modal(frame, task) or _read(frame, task, *CHOICE_COST):
        return None
    header = ''.join(_read(frame, task, *REFORGE_HEADER))
    if any(word in header for word in _CARD_GAIN_FORBIDDEN):
        return None
    label = ''.join(_read(frame, task, *CHOICE_LABEL))
    if label != 'F确认' and not (label == '确认' and _keycap_f(frame, task)):
        return None
    wings = [frame[972:1005, x:r, :3] for x, r in ((1580, 1670), (1764, 1848))]
    for part in wings:
        b, g, r = part.mean(axis=(0, 1))
        if g <= 170 or r <= b + 8 or (part.max(axis=2) < 150).sum() >= 20:
            return None
    x, y = CHOICE_CONFIRM
    if frame[y - 5:y + 6, x - 6:x + 7, :3].min() < 150:
        return None
    key = frame[976:1000, 1677:1703, :3].min(axis=2)
    cx, cy, cr, cb = CHOICE_COST
    if .50 < (key < 98).mean() < .90 and frame[cy:cb, cx:cr, :3].max() < 120:
        return REFORGE_CONFIRM
    return None


_DIALOGUE_FORBIDDEN = ('消耗', '支付', '购买', '扣除', '花费', '兑换', '银币', '招待券', '精力', '终止', '放弃')


def phone_dialogue(frame, task, room):
    """处理本房接通电话后的对白；未知免费事件安全推进，涉及付费/数值选项留给玩家。"""
    if not room or getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return None
    counter = _read(frame, task, 36, 88, 213, 185)
    if sorted(counter) != sorted(('进度', f'{room[0]}/{room[1]}')):
        return None
    speaker = ''.join(_read(frame, task, 565, 816, 840, 868))
    line = ''.join(_read(frame, task, 570, 864, 1390, 990))
    if not speaker or not line or any(w in line for w in ('消耗','支付','购买','扣除','花费','兑换')):
        return None
    advance = (960, 1004)
    if speaker == '地狱厨神' and '食肉者狂欢' in line and '减脂沙拉' in line and '您的选择是' in line:
        # 同一句对白先显示介绍，再显示选项。先核对完整选项区，禁止凭序号猜测。
        rows = ''.join(_read(frame, task, 1000, 400, 1820, 878)).replace('減','减')
        if rows in ('', '米'):
            return '电话对白·显示套餐选项', advance
        if rows == '食肉者狂欢减脂沙拉':
            first = ''.join(_read(frame, task, 1280, 488, 1710, 554))
            second = ''.join(_read(frame, task, 1280, 555, 1710, 630)).replace('減','减')
            if (first, second) == ('食肉者狂欢','减脂沙拉'):
                return '电话对白·食肉者狂欢', (1430, 521)
        return None
    if speaker == '希尔伯特旅馆' and '客房的座机响了' in line:
        return '电话对白·接听', advance
    if speaker == '地狱厨神' and '准备了两种套餐' in line:
        return '电话对白·午餐介绍', advance
    if '我需要充足的能量' in line and '食肉者狂欢' in line:
        return '电话对白·答复', advance
    if speaker == '地狱厨神' and '双份的肉汁' in line:
        return '电话对白·备餐', advance
    if speaker == '希尔伯特旅馆' and '香气扑鼻的烤肉' in line:
        return '电话对白·用餐', advance
    if speaker != '地狱厨神':
        if _read(frame, task, *MODAL_TITLE):
            return None
        if any(w in speaker + line for w in _DIALOGUE_FORBIDDEN):
            return None
        rows = ''.join(_read(frame, task, 1000, 400, 1820, 878))
        if rows in ('', '米'):
            return f'电话对白·继续·{line[:10]}', advance
        if any(w in rows for w in _DIALOGUE_FORBIDDEN) or any(ch.isdigit() for ch in rows):
            return None
        first = ''.join(_read(frame, task, 1280, 488, 1710, 554))
        if (first and any('\u4e00' <= ch <= '\u9fff' for ch in first)
                and not any(w in first for w in _DIALOGUE_FORBIDDEN)
                and not any(ch.isdigit() for ch in first)):
            return f'电话对白·选项·{first[:8]}', (1430, 521)
    return None


def phone_marker(frame):
    """唯一蓝白图标相对角色前进线的偏差，接近后向左补偿越肩视角。"""
    import cv2
    b,g,r = cv2.split(frame[100:520,200:1700,:3].astype('int16'))
    mask = ((b>135)&(b-r>30)&(b>g)).astype('uint8')
    groups = cv2.morphologyEx(mask,cv2.MORPH_CLOSE,cv2.getStructuringElement(cv2.MORPH_RECT,(7,7)))
    targets = [(int(x+w//2)+200,int(w)) for x,y,w,h,n in cv2.connectedComponentsWithStats(groups)[2][1:]
               if 18<=w<=78 and 14<=h<=75 and .75*h<=w<=1.65*h and n>=150
               and (r[y:y+h,x:x+w]>145).sum()>90]
    if len(targets)!=1:
        return None
    center,width = targets[0]
    return center - max(710,min(845,935-4*width)),width


def _has_modal(frame, task) -> bool:
    """过滤牌面装饰纹样被 4K OCR 误读为短 ASCII 噪点（如 'itt'）的情况。"""
    text = ''.join(_read(frame, task, *MODAL_TITLE))
    return any('\u4e00' <= ch <= '\u9fff' for ch in text)


def _keycap_f(frame, task) -> bool:
    """确认金色确认按钮左侧暗底 F 键帽，兼容 4K 缩放后 2x 放大 OCR 漏读孤立字母。"""
    if ''.join(_read(frame, task, 1670, 968, 1712, 1008)) == 'F':
        return True
    from unicodedata import normalize
    words = task.ocr(frame=frame[968:1008, 1670:1712, :3], threshold=.6, log=False, screenshot=False)
    if not isinstance(words, (list, tuple)):
        return False
    text = ''.join(
        ''.join(normalize('NFKC', name).split())
        for w in words
        if isinstance((name := getattr(w, 'name', None)), str)
    )
    return text == 'F'


def choice_button(frame, task, kind: str) -> str | None:
    """三类选卡共用同一按钮。灰色只能选卡，金色必须读全 F 和确认。"""
    if (''.join(_read(frame, task, *ROOM_TITLE)) != kind + '选择'
            or _has_modal(frame, task)
            or _read(frame, task, *CHOICE_COST)):
        return None
    wings = [frame[972:1005, x:r, :3] for x, r in ((1580, 1670), (1764, 1848))]
    label = ''.join(_read(frame, task, *CHOICE_LABEL))
    if label == '确认' and all((part > 100).sum() < 20 for part in wings):
        return '选择'
    # 鼠标盖住“确认”时可能只读到 F；即使卡面高亮也不能提交。
    if label != 'F确认' and not (label == '确认' and _keycap_f(frame, task)):
        return None
    for part in wings:
        b, g, r = part.mean(axis=(0, 1))
        if g <= 170 or r <= b + 8 or (part.max(axis=2) < 150).sum() >= 20:
            return None
    # 悬停时局部金色会变白，落点周围应仍为连续亮底。
    x, y = CHOICE_CONFIRM
    if frame[y-5:y+6, x-6:x+7, :3].min() < 150:
        return None
    key = frame[976:1000, 1677:1703, :3].min(axis=2)
    # 费用栏实录为空暗底，额外图标或 OCR 漏掉的价格也阻止确认。
    x, y, r, b = CHOICE_COST
    if .50 < (key < 98).mean() < .90 and frame[y:b, x:r, :3].max() < 120:
        return '确认'
    return None


SOUVENIR_CENTERS = ((516, 580), (965, 580), (1413, 580))


def souvenir_names(frame, task) -> tuple[str, str, str] | None:
    """读取三张免费纪念品的卡名文本。"""
    if not callable(getattr(task, 'ocr', None)):
        return None
    return tuple(''.join(_read(frame, task, x - 126, 390, x + 126, 485)) for x, _ in SOUVENIR_CENTERS)


def free_souvenir(frame, task, *, selected_x=None, team=None, preferred_tags=(), picked_tags=(), smart=None) -> tuple[str, tuple[int, int]] | None:
    """核实免费三选一页。

    默认兼容原版选择第一张；开启智能选卡或提供当前队伍时，自动规避负面纪念品并按流派打分，
    仅在目标卡高亮且其余两卡未高亮、同时 F 确认按钮有效时确认。
    """
    from src.daily_flow.modules.hotel_strategy import CFG_SMART_CARDS, choose_card_index, remember_selection

    shape = getattr(frame, 'shape', ())
    if (len(shape) != 3 or shape[:2] != (1080, 1920) or shape[2] < 3
            or not hasattr(frame, '__array_interface__') or not callable(getattr(task, 'ocr', None))):
        return None

    def light(x, y, r, b):
        return frame[y:b, x:r, :3].min(axis=2)

    # 三列说明纸面和键帽都已就位，排除进场和单卡飞出动画。
    for x, _ in SOUVENIR_CENTERS:
        key = light(x-24, 774, x+24, 804)
        if (not 55 <= (key > 120).sum() <= 340 or (key < 75).mean() < .20
                or (light(x-100, 530, x+100, 630) > 165).mean() < .60):
            return None
    if ''.join(_read(frame, task, 1345, 29, 1479, 87)) != '查看纪念品':
        return None

    target_idx = 0
    names = None
    strategy = None
    cfg = getattr(task, 'config', None) or {}
    active_team = team if team is not None else getattr(task, '_hotel_team', None)
    use_smart = smart if smart is not None else cfg.get(CFG_SMART_CARDS, active_team is not None)
    if selected_x is not None:
        columns = tuple(x for x, _ in SOUVENIR_CENTERS)
        if selected_x not in columns:
            return None
        target_idx = columns.index(selected_x)
    elif use_smart:
        names = souvenir_names(frame, task)
        if names:
            pref = preferred_tags or getattr(task, '_hotel_preferred_tags', ())
            picked = picked_tags or getattr(task, '_hotel_picked_tags', ())
            choice = choose_card_index('纪念品', names, team=active_team, preferred_tags=pref,
                                       picked_tags=picked, fallback_index=0)
            target_idx = choice.index
            if choice.used_strategy:
                strategy = choice

    # 金色稀有度本身也会亮边，不能单看卡面颜色；同时核对按钮能否确认。
    def lit_edge(x, r=None):
        edge = light(x, 270, x+32 if r is None else r, 403)
        # 细白光在缩放后只剩几列。核对沿纵向延伸的高光，排除局部金纹。
        return ((edge > 179).sum() > 700 or
                ((edge > 179).any(axis=1).sum() >= 110 and (edge > 220).sum(axis=0).max() >= 55))
    edges = [lit_edge(*span) for span in ((338,), (654,), (784,), (1111,), (1237,), (1560, 1609))]
    other_edges = [v for i, v in enumerate(edges) if i // 2 != target_idx]
    if any(other_edges):
        return None
    target_edges = edges[target_idx * 2:target_idx * 2 + 2]
    button = choice_button(frame, task, '纪念品')
    if selected_x is None and button == '选择' and not any(target_edges):
        point = SOUVENIR_CENTERS[target_idx]
        remember_selection(task, '纪念品', point[0], names, target_idx)
        info_set = getattr(task, 'info_set', None)
        if strategy is not None and callable(info_set):
            info_set('旅馆选卡策略', strategy.reason)
        return '选择纪念品', point
    if button == '确认' and all(target_edges):
        return '确认纪念品', CHOICE_CONFIRM
    return None
