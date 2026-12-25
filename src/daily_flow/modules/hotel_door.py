"""旅馆选门只读导航；只靠近已确认的房门，不触发钩索、购买或事件选项。"""
import re
from math import isfinite
from time import monotonic
from unicodedata import normalize

from src.daily_flow.ocr import read_region_words as _read

TURN_CENTER_PX = 36
_HARD = re.compile(r'辉煌岁月层级难度(III|II|IV|V)(?![IV])')
_IV_NOISE = re.compile(r'辉煌岁月层级难度(?:IIV|I{1,2}V|IV\S*)')
_EASY = '辉煌岁月层级难度I'
_NEXT_ROOM_PROMPT = re.compile(r'选择一?扇门进入下一?房间')
_REWARD_OPTIONAL_PROMPT = '消耗精力换取奖励'
_OCCLUDING_LABELS = frozenset({'住宿激励', '战斗·困难', '战斗困难'})


def parse_progress(words):
    """Read exactly one consistent hotel counter; enemy objectives are not counters."""
    if '辉煌岁月层级' not in ''.join(words):
        return None
    # 原生 OCR 可能先返回数值，也可能先返回「进度」。不把远处的目标计数配给它。
    values = set()
    for i, word in enumerate(words):
        match = re.fullmatch(r'(?:进度)?([1-9][0-9]*)/([1-9][0-9]*)', word)
        if not match:
            continue
        if not word.startswith('进度') and '进度' not in words[max(i-1, 0):i+2]:
            return None
        values.add(tuple(map(int, match.groups())))
    if len(values) != 1:
        return None
    current, total = values.pop()
    return (current, total) if current <= total else None


def single_tier_bar(frame):
    import numpy as np
    band = frame[248:265, 241:288, :3]
    # 半透明 HUD 后的亮柱会产生竖线。保留浅金色字形及白色高光。
    bright = ((band.min(axis=2) > 145) & (band[:,:,1] >= 205)).sum(axis=0)
    columns = np.flatnonzero(bright >= 11)
    return bool(1 <= len(columns) <= 5 and columns[-1]-columns[0] < 5
                and 249 <= 241+columns.mean() <= 255 and (bright[19:] < 5).all())


def _matches_iv_mask(mask):
    import numpy as np
    cols = mask.sum(axis=0)
    tall = np.flatnonzero(cols[:14] >= 13)
    if tall.size == 0:
        return False
    splits = np.where(np.diff(tall) > 1)[0] + 1
    runs = np.split(tall, splits)
    if len(runs) != 1:
        return False
    start, end = int(runs[0][0]), int(runs[0][-1])
    width = end - start + 1
    if not (2 <= start <= 10 and 1 <= width <= 4):
        return False
    gap_end = end + 1
    while gap_end < len(cols) and cols[gap_end] <= 2 and gap_end - (end + 1) < 4:
        gap_end += 1
    if not (1 <= gap_end - (end + 1) <= 4):
        return False
    v_cols = cols[gap_end:gap_end + 16]
    return bool(v_cols.size >= 8 and int(v_cols.max()) <= 12 and int((v_cols >= 6).sum()) >= 6)


def _iv_glyph(frame):
    """核对房间难度行 `IV` 的字形：优先用暖金色通道抗白色背景图标遮挡，低饱和画面再退回对比度掩码。"""
    import numpy as np
    if frame is None or getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return False
    band = frame[245:268, 232:266, :3]
    b = band[:, :, 0].astype(np.int16)
    g = band[:, :, 1].astype(np.int16)
    r = band[:, :, 2].astype(np.int16)
    gold = (r - b >= 18) & (g - b >= 10) & (r >= 120) & (g >= 110)
    if _matches_iv_mask(gold):
        return True
    # 已在暖金色通道提取到完整字形（例如真实 V）时，不退回纯白掩码，避免左侧白标伪造 I 竖线。
    if int(gold.sum()) >= 40:
        return False
    bg = np.median(g)
    rel = (
        ((g - bg >= 20) & (r >= b + 8) & (g >= 55))
        | ((band.min(axis=2) >= 170) & (g >= 188))
    )
    return _matches_iv_mask(rel)


def _read_gold_tier(frame, task):
    import numpy as np
    crop = frame[235:280, 26:410, :3]
    b = crop[:, :, 0].astype(np.int16)
    g = crop[:, :, 1].astype(np.int16)
    r = crop[:, :, 2].astype(np.int16)
    mask = (r - b >= 14) & (g - b >= 8) & (r >= 90) & (g >= 80)
    if int(mask.sum()) < 80:
        return ''
    cleaned = np.zeros((280, 410, 3), dtype=frame.dtype)
    cleaned[235:280, 26:410, :3] = np.where(mask[:, :, None], crop, 0)
    return ''.join(_read(cleaned, task, 26, 235, 410, 280))


def room_evidence(frame, task):
    if frame is None or frame.shape[:2] != (1080, 1920):
        return None, None
    words = _read(frame, task, 30, 108, 395, 281)
    progress = parse_progress(words)
    detail_text = ''
    if progress is None:
        # 背景亮线可使宽裁区丢失分子。只补缺失值，不覆盖冲突的完整计数。
        text = ''.join(words)
        if ('辉煌岁月层级' not in text or '进度' not in text or text.count('/') > 1
                or any(re.search(r'\d+/\d+', word) for word in words)):
            return None, None
        detail = _read(frame, task, 38,108,329,278)
        progress = parse_progress(detail)
        if not progress:
            return None, None
        counter = _read(frame, task, 40,110,162,217)
        expected = f'{progress[0]}/{progress[1]}'
        if sorted(counter) != sorted(('进度',expected)) and tuple(counter) != ('进度'+expected,):
            return None, None
        for word in words:
            if '/' in word:
                left,right = word.removeprefix('进度').split('/')
                if (left and left!=str(progress[0])) or (right and right!=str(progress[1])):
                    return None, None
        detail_text = ''.join(detail)
        if (hard := _HARD.search(detail_text)) and hard[1] != 'V':
            return progress, hard[1]

    def resolve_hard(tier, *texts):
        if tier != 'V':
            return tier
        if any((m := _HARD.search(t)) and m[1] == 'IV' for t in texts):
            return 'IV'
        has_iv_noise = any(_IV_NOISE.search(t) for t in texts)
        if _iv_glyph(frame):
            if has_iv_noise:
                return 'IV'
            gold_text = _read_gold_tier(frame, task)
            if ((m := _HARD.search(gold_text)) and m[1] == 'IV') or _IV_NOISE.search(gold_text):
                return 'IV'
            return None
        if has_iv_noise:
            return None
        return 'V'

    # 强制保留明确的高难度；不能因后面有其他文字而降为局部残缺读数 I。
    wide = ''.join(words)
    if (hard := _HARD.search(wide)) and hard[1] != 'V':
        return progress, hard[1]
    line = ''.join(_read(frame, task, 28, 235, 410, 280))
    if (hard := _HARD.search(line)) and hard[1] != 'V':
        return progress, hard[1]
    # 靠近门时两处宽裁区都可能只读到「难度」。窄裁区仅用于拦截，不能授权。
    tight = ''.join(_read(frame, task, 30, 240, 290, 275))
    if (hard := _HARD.fullmatch(tight)) and hard[1] != 'V':
        return progress, hard[1]
    texts = (detail_text, wide, line, tight) if detail_text else (wide, line, tight)
    if (any((m := _HARD.search(t)) and m[1] == 'V' for t in texts[:-1])
            or ((m := _HARD.fullmatch(tight)) and m[1] == 'V')):
        return progress, resolve_hard('V', *texts)
    if any(_IV_NOISE.search(t) for t in texts) and _iv_glyph(frame):
        return progress, 'IV'
    # 720p 时 OCR 经常漏掉孤立的 I。两处完整标题加独立竖线及两侧空白复核。
    easy_reads = (_EASY, _EASY[:-1], _EASY[:-1]+'1', _EASY[:-1]+'|', _EASY[:-1]+'「', _EASY[:-1]+'!')
    if (line in easy_reads and tight in easy_reads
            and wide.endswith(easy_reads) and single_tier_bar(frame)):
        return progress, 'I'
    # I 可能是 III 的残缺读数。只有两处明确为 I 且大块读数无冲突才允许接手。
    if line == _EASY and (wide.endswith(_EASY) or (
            wide.endswith(('辉煌岁月层级', '辉煌岁月层级难度'))
            and ''.join(_read(frame, task, 50, 238, 370, 276)) == _EASY)):
        return progress, 'I'
    return progress, None


def read_progress(frame, task):
    return room_evidence(frame, task)[0]


def room_prompt(frame, task, *, progress=None):
    """Require the current frame's hotel counter and explicit next-room / cleared-room UI."""
    if frame is None or frame.shape[:2] != (1080, 1920):
        return False
    words = _read(frame, task, 20, 280, 510, 335)
    joined = ''.join(words)
    matched = bool(_NEXT_ROOM_PROMPT.fullmatch(joined))
    if not matched:
        # 门名或浮动的 F 钩索会落进宽裁区；仅当宽裁区出现提示片段或门名时才用窄裁区复核第一行，
        # 避免单凭钩索误判通关。
        if _NEXT_ROOM_PROMPT.search(joined) or any(w in _DOOR_NAMES for w in words):
            tight = ''.join(_read(frame, task, 65, 284, 340, 332))
            matched = bool(_NEXT_ROOM_PROMPT.fullmatch(tight))
            if not matched:
                # 门名紧贴提示行下方时（如补给商店在 y≈320..345），收窄底边再做严格整行核对。
                tight_line = ''.join(_read(frame, task, 65, 284, 340, 322))
                matched = bool(_NEXT_ROOM_PROMPT.fullmatch(tight_line))
                if not matched and tight_line.endswith(('F', 'f')):
                    # 浮动 [F] 钩索贴在「房间」右侧（x>=305）时，收窄右边界再做严格整行核对。
                    tight_right = ''.join(_read(frame, task, 65, 284, 304, 322))
                    matched = bool(_NEXT_ROOM_PROMPT.fullmatch(tight_right))
    if not matched:
        # 第一行被亮色背景/图标遮挡时，结合第二行「(可选)消耗精力换取奖励」（仅通关选门后出现）交叉判定。
        second = ''.join(_read(frame, task, 65, 316, 380, 364))
        matched = _REWARD_OPTIONAL_PROMPT in second
    if not matched:
        return False
    progress = progress or read_progress(frame, task)
    return bool(progress and progress[0] < progress[1])


def _grappled_battle_door(frame, x, y):
    """[F] 钩索覆盖中远距离已锁定战斗门文字时，复核双剑红徽与正下方金色门槛。"""
    import cv2
    if frame is None or getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return None
    for dy in (0, -16, -32, 16):
        ny = y + dy
        if not 60 <= ny <= 170:
            continue
        for dx in (0, -24, 24):
            nx = x + dx
            if not 450 <= nx <= 1470:
                continue
            if not _battle_marker(frame, nx, ny):
                continue
            y1, y2 = ny + 180, min(960, ny + 310)
            if y2 - y1 < 60:
                continue
            b, g, r = cv2.split(frame[y1:y2, nx - 80:nx + 80, :3])
            gold = (r > 135) & (g > 100) & (cv2.subtract(r, b) > 38) & (cv2.subtract(g, b) > 15)
            if int(gold.sum()) >= 800:
                return nx, ny
    return None


def _battle_marker(frame, x, y):
    # 录像中“战斗”正上方为浅色双剑和红色中心。文字和图标须同时存在。
    patch = frame[max(0,y-55):y-5, x-30:x+30, :3].astype('int16')
    b, g, r = (patch[:, :, i] for i in range(3))
    pale = (patch.min(axis=2) > 155) & (patch.max(axis=2)-patch.min(axis=2) < 70)
    # 排除金色门框和暖色墙面；图标中心偏紫红。
    red = (r > g+15) & (r > b+15) & (r > 100) & (b >= g-4)
    return pale.sum() >= 50 and red.sum() >= 25


def _supply_threshold_bar(frame, x, y):
    # 钩索离屏后仍有天平和门槛。要求光带正对门名，中间为暗门洞，
    # 光带下方仍有暗边，避免把灯和仓库地板当成入口。
    import cv2
    import numpy as np
    if y + 35 >= 965 or x < 155 or x > 1920 - 155:
        return False
    area = frame[y+35:965,x-155:x+155,:3]
    b,g,r = cv2.split(area)
    gold = ((r>145)&(g>110)&(cv2.subtract(r,b)>50)&(cv2.subtract(g,b)>20)).astype('uint8')
    bars = cv2.morphologyEx(gold,cv2.MORPH_OPEN,np.ones((1,12),np.uint8))
    for u,v,w,h,n in cv2.connectedComponentsWithStats(bars)[2][1:]:
        u,v,w,h,n = map(int,(u,v,w,h,n))
        if (38 <= w <= 290 and 3 <= h <= .36*w and n >= 2*w
                and abs(u+w//2-155) <= max(22,.45*w) and 1.35*w <= v <= 4*w
                and v+h+15 < len(g) and (g[v-w:v-5,u:u+w]<90).mean()>.50
                and (g[v+h+5:v+h+15,u:u+w]<105).mean()>.55):
            return True
    return False


def _supply_marker(frame, x, y):
    # 第三房出口的蓝色天平旁有紫色菱形。房内商人也叫补给商店，但无此门标。
    patch = frame[max(0,y-52):y-3,x-22:x+22,:3].astype('int16')
    b,g,r = (patch[:,:,i] for i in range(3))
    icon = (b > 110) & (b > r+28) & (b > g+10)
    if icon.sum() < 60 or (patch.min(axis=2)>155).sum() < 65:
        return False
    if y < 55:
        return _lit_portal(frame,x) is not None
    # 钩索菱形与天平在不同深度，经过仓库中心时会换侧。
    for start in (x+32,x-85):
        side = frame[y-54:y+6,start:start+53,:3].astype('int16')
        b,g,r = (side[:,:,i] for i in range(3))
        purple = (b > 85) & (b > g+24) & (r > g+8)
        if purple.sum() >= 35:
            return True
    return _supply_threshold_bar(frame, x, y)


def _lit_portal(frame, x):
    """已知入口中轴附近，复核暗门扇两侧的灯、上沿亮度突变和脚下光雾。"""
    import cv2
    import numpy as np
    if not 480 <= x <= 1440:
        return None
    b,g,r = cv2.split(frame[:960,x-460:x+460,:3])
    gold = (r>135)&(g>100)&(cv2.subtract(r,b)>38)&(cv2.subtract(g,b)>15)
    if min(gold[95:390,:290].sum(),gold[95:390,630:].sum()) < 350:
        return None
    # 两盏壁灯同高且跨在门两侧。灯距随接近而增大，可估计门心和距离。
    lights = ((r[:420]>204)&(g[:420]>160)&(b[:420]>80)&(r[:420]>b[:420])).astype('uint8')
    lamps = [(int(u+w//2),int(v+h//2)) for u,v,w,h,n in cv2.connectedComponentsWithStats(lights)[2][1:]
             if 16 <= w <= 85 and 9 <= h <= 65 and n >= 145]
    pairs = [((l+rgt)//2,(y+z)//2,rgt-l) for l,y in lamps for rgt,z in lamps
             if 440<=rgt-l<=900 and abs(y-z)<=68 and abs((l+rgt)//2-460)<=80]
    if len(pairs)>1 and all(abs(px-pairs[0][0])<=22 and abs(py-pairs[0][1])<=40
                            for px,py,_ in pairs):
        pairs = [min(pairs,key=lambda p:p[1])]
    if len(pairs)==1:
        cx,cy,span = pairs[0]
        floor = gold[max(460,cy+int(.45*span)):940,cx-115:cx+115]
        dark = g[cy+60:cy+170,cx-40:cx+40]
        if (floor.sum(axis=1)>35).sum()>=12 and (dark<85).mean()>.65:
            return x+cx-460,cy,round(span/3)
    line = g[:450,415:520].mean(axis=1)
    rise = line[125:330]-line[113:318]
    top = int(rise.argmax())+125
    if rise.max()<22 or line[top:top+8].mean()<58 or line[top+50:top+110].mean()>72:
        return None
    rows = np.flatnonzero(gold[515:940,375:590].sum(axis=1)>38)
    if len(rows)<15 or rows[0]+515-top < 300:
        return None
    return x,top,210


def _gold_openings(frame, left, top, right, bottom, min_width, max_width):
    """双开门的门板可能遮住木框。核对金色上沿、暗门洞和同轴的底部光雾。"""
    import cv2
    import numpy as np
    area = frame[top:bottom, left:right, :3]
    if area.size == 0:
        return
    b,g,r = cv2.split(area)
    gold = ((r > 135) & (g > 100) & (cv2.subtract(r,b) > 38)
            & (cv2.subtract(g,b) > 15)).astype('uint8')
    joined = cv2.morphologyEx(gold, cv2.MORPH_CLOSE, np.ones((3, 9), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    for x,y,w,h,_ in stats[1:]:
        x,y,w,h = map(int,(x,y,w,h))
        if not min_width <= w <= max_width or not 2 <= h <= .45*w:
            continue
        if gold[y:y+h,x:x+w].any(axis=0).mean() < .70:
            continue
        lo,hi = x+w//6, x+w-w//6
        # 顶沿下方两侧都要有暗部，避免单个角色或灯柱误识别。
        mid = g[y+h:y+h+int(.7*w),lo:hi]
        if len(mid) < .6*w or any((p < 85).mean() < .65 for p in np.array_split(mid, 2, axis=1)):
            continue
        floor = gold[y+int(1.25*w):y+int(3.3*w),lo:hi]
        if len(floor) < 3 or (floor.mean(axis=1) > .34).sum() < max(3, w//30):
            continue
        yield left+x+w//2, top+y, w


def _curtain_under_label(frame, x, y):
    """仓库出口没有连续亮顶沿。核对门底横光带及上方分布在不同高度的光纹。"""
    import cv2
    import numpy as np
    area = frame[y+18:min(950,y+510), x-145:x+145,:3]
    if not area.size:
        return False
    b,g,r = cv2.split(area)
    mask = ((r>145) & (g>110) & (cv2.subtract(r,b)>50) & (cv2.subtract(g,b)>20)).astype('uint8')
    # 红毯延伸到门内时仅门底发光。核对同轴光带、其上暗芯和左右立柱。
    for u,v,w,h,n in cv2.connectedComponentsWithStats(mask)[2][1:]:
        u,v,w,h,n = map(int,(u,v,w,h,n))
        cx = u+w//2
        if not (60<=w<=205 and 8<=h<=.35*w and n>=5*w and 1.8*w<=v<=3.6*w
                and abs(cx-145)<=w*.26 and cx-w//2>=12 and cx+w//2+12<290):
            continue
        core = g[v-int(1.5*w):v-w//4,cx-w//4:cx+w//4]
        if (core<90).mean()>.75 and all((g[v-w:v,k:k+10]<75).mean()>.8
                                       for k in (u-12,u+w+2)):
            return True
    # 单侧门板遮住入口时，光幕上下沿和竖边连成一块，核对两端亮带与暗芯。
    glow = ((r>135)&(g>100)&(cv2.subtract(r,b)>38)&(cv2.subtract(g,b)>15)).astype('uint8')
    for u,v,w,h,n in cv2.connectedComponentsWithStats(glow)[2][1:]:
        u,v,w,h,n = map(int,(u,v,w,h,n))
        if not (38 <= w <= 245 and 1.55*w <= h <= 3.8*w and v <= 95
                and abs(u+w//2-145) <= max(24,w*.35) and n >= w*6):
            continue
        strip = glow[v:v+h,u:u+w]
        core = g[v+h//4:v+3*h//4,u+w//5:u+4*w//5]
        if ((core<85).mean()>.70 and all((part.sum(1)>.45*w).sum()>=3
                for part in (strip[:h//5],strip[-h//5:]))):
            return True
    # 仓库远门常有左右两盏灯，门底横带与两边灯分开，门内是暗底多段金纹。
    if 250 <= y <= 310:
        fog = frame[y+18:y+210,x-110:x+110,:3]
        bb,gg,rr = cv2.split(fog)
        warm = ((rr>135)&(gg>100)&(cv2.subtract(rr,bb)>38)&(cv2.subtract(gg,bb)>15)).astype('uint8')
        bars = cv2.morphologyEx(warm,cv2.MORPH_OPEN,np.ones((1,10),np.uint8))
        for u,v,w,h,n in cv2.connectedComponentsWithStats(bars)[2][1:]:
            u,v,w,h,n = map(int,(u,v,w,h,n))
            if not (35 <= w <= 85 and 2 <= h <= 12 and n >= 2*w
                    and 95 <= v <= 165 and abs(u+w//2-110) <= 22):
                continue
            marks = warm[v-80:v-5,u:u+w]
            if (all(.003 <= part.mean() < .35 for part in np.array_split(marks,3))
                    and (gg[v-80:v-5,u:u+w]<90).mean()>.55
                    and warm[v-95:v-45,10:70].sum()>40 and warm[v-95:v-45,155:215].sum()>40):
                return True
    lines = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((1,15),np.uint8))
    for u,v,w,h,n in cv2.connectedComponentsWithStats(lines)[2][1:]:
        u,v,w,h,n = map(int,(u,v,w,h,n))
        if not (40 <= w <= 185 and 3 <= h <= .24*w and n >= w*2
                and abs(u+w//2-145) <= max(18,w*.28) and 1.4*w <= v <= 4*w):
            continue
        top = max(0, v-round(w*1.8))
        marks = mask[top:v-5,u:u+w]
        parts = np.array_split(marks,3)
        dark = (g[top:v-5,u:u+w] < 95).mean()
        if all(.012 <= part.mean() <= .4 for part in parts) and dark > .50:
            return True
        if (n >= w*5 and abs(u+w//2-145) <= 15
                and marks.size and all(.003 <= part.mean() <= .4 for part in parts)
                and parts[1].mean() >= .015 and dark > .85):
            return True
    return False


def _opening_under_label(frame, x, y):
    return any(abs(cx-x) <= max(22, width//4) and cy-y <= 185
               for cx,cy,width in _gold_openings(frame, x-175, y+16, x+175, 1030, 40, 305))


_DOOR_NAMES = {'战斗':'战斗门', '精英战斗':'精英门', '菁英战斗':'精英门',
               '首领战斗':'首领门', '补给商店':'补给门', '随机事件':'事件门'}
_PARTIAL_DOOR_NAMES = {
    '补给商':'补给门', '给商店':'补给门', '补给':'补给门', '商店':'补给门',
    '英战斗':'精英门', '精英战':'精英门', '菁英战':'精英门', '精英':'精英门',
    '首领战':'首领门', '领战斗':'首领门', '首领':'首领门',
    '随机事':'事件门', '机事件':'事件门', '随机':'事件门', '事件':'事件门',
}
_PARTIAL_FORBIDDEN = ('困难', '激励', '恢复', '购买', '领取', '退房', '选择')


def _classify_blue_badge(bsub, wsub):
    """区分实心对称白底蓝徽（补给门天平 / 事件门圆章）与斜向 X 剑（困难门）或扁平激励徽章。"""
    import numpy as np
    h, w = bsub.shape
    if h < 18 or w < 18 or not (0.75 <= w / max(1, h) <= 1.35):
        return None
    bs, ws = int(bsub.sum()), int(wsub.sum())
    if bs < 55 or ws < 65 or ws < bs:
        return None
    sub = (bsub | wsub).astype(np.uint8)
    if float(sub.mean()) < 0.38:
        return None
    flip = np.fliplr(sub)
    iou_bw = float((sub & flip).sum()) / max(1, int((sub | flip).sum()))
    if iou_bw < 0.78:
        return None
    iou_b = float((bsub & np.fliplr(bsub)).sum()) / max(1, int((bsub | np.fliplr(bsub)).sum()))
    return '补给门' if iou_b >= 0.58 else '事件门'


def _scan_icon_doors(frame, groups, hints=(), *, in_shop_room=False):
    """纯图标 + 门洞主定位：补读因模型穿模、钩索或浮窗遮住门名的真实出口。"""
    import cv2
    import numpy as np
    if frame is None or getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return
    roi = frame[20:440, 300:1780, :3].astype(np.int16)
    b, g, r = roi[:, :, 0], roi[:, :, 1], roi[:, :, 2]

    def _blocked(cx, ty):
        if any(abs(cx - hx) <= 80 and abs(ty - hy) <= 60 for _, hx, hy in hints):
            return True
        return any(abs(cx - gx) <= 80 and abs(ty - gy) <= 60
                   for pts in groups.values() for gx, gy in pts)

    def _add(kind, cx, ty):
        positions = groups[kind]
        if not any(abs(cx - u) <= 18 and abs(ty - v) <= 20 for u, v in positions):
            positions.append((cx, ty))

    # 1. 红芯白刃徽标（战斗门 / 首领门）
    red = ((r > g + 15) & (r > b + 15) & (r > 100) & (b >= g - 4)).astype(np.uint8)
    red_dil = cv2.dilate(red, np.ones((7, 7), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(red_dil)
    for i in range(1, n):
        x, y, w, h, _ = map(int, stats[i])
        if not (16 <= w <= 85 and 16 <= h <= 85):
            continue
        cx, ty = 300 + x + w // 2, 20 + y + h + 8
        if _blocked(cx, ty) or not _battle_marker(frame, cx, ty):
            continue
        op = _opening_under_label(frame, cx, ty)
        cu = _curtain_under_label(frame, cx, ty)
        lp = _lit_portal(frame, cx) is not None
        bp = _boss_portal_under_label(frame, cx, ty)
        if not (op or cu or lp or bp):
            continue
        kind = '首领门' if (bp and not op and not cu) else '战斗门'
        _add(kind, cx, ty)

    # 2. 实心对称白底蓝徽（补给门 / 事件门）
    blue = (b > 110) & (b > r + 28) & (b > g + 10)
    white = (roi.min(axis=2) > 155) & (roi.max(axis=2) - roi.min(axis=2) < 60)
    bw = (blue | white).astype(np.uint8)
    bw_c = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(bw_c)
    for i in range(1, n):
        x, y, w, h, _ = map(int, stats[i])
        if not (18 <= w <= 75 and 18 <= h <= 75):
            continue
        kind = _classify_blue_badge(blue[y:y + h, x:x + w], white[y:y + h, x:x + w])
        if kind is None:
            continue
        cx, ty = 300 + x + w // 2, 20 + y + h + 8
        if _blocked(cx, ty):
            continue
        # 蓝白徽标绝不用 _lit_portal，避免餐厅壁灯误放行补给商人 NPC；也不认紫色钩索。
        op = _opening_under_label(frame, cx, ty)
        cu = _curtain_under_label(frame, cx, ty)
        bar = _supply_threshold_bar(frame, cx, ty)
        if not (op or cu or bar):
            continue
        _add(kind, cx, ty)


# Normal battle is always preferred. Otherwise preserve the pre-existing
# elite/boss/shop/event order rather than inventing a new route preference.
_DOOR_PRIORITY = ('战斗门', '精英门', '首领门', '补给门', '事件门')
_FIGHT_ICONS = ('战斗门', '精英门')


def _choose_door(groups):
    candidates = [(kind, x, y) for kind in _DOOR_PRIORITY for x,y in groups[kind]]
    if len(candidates) < 2:
        return candidates[0] if candidates else None
    return min(candidates, key=lambda p: (_DOOR_PRIORITY.index(p[0]), abs(p[1]-960), p[1], p[2]))


def _marker(frame, x, y, kind):
    # 钩索菱形可能完全盖住双剑。门名或已锁定的文字模板仍在时，
    # 允许下方同轴的门楣、暗芯和门槛光雾复核；钩索本身不提供通行依据。
    if kind in _FIGHT_ICONS and _battle_marker(frame, x, y):
        return True
    if kind == '补给门' and _supply_marker(frame, x, y):
        return True
    # 电话旁角色可能挡住一半门槛。首领冠徽也有红白配色，须同时有同轴发光入口。
    if kind == '首领门' and _battle_marker(frame, x, y) and (
            _lit_portal(frame, x) or _boss_portal_under_label(frame, x, y)):
        return True
    return _opening_under_label(frame, x, y) or _curtain_under_label(frame,x,y)


def _boss_portal_under_label(frame, x, y):
    """远/中/近景首领门：核对门名下方左右对称壁灯及按灯距缩放的同轴门槛金带，避免依赖近景大灯距。"""
    import cv2
    import numpy as np
    if frame is None or getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return False
    y1, y2 = max(0, y), min(950, y + 400)
    x1, x2 = max(0, x - 240), min(1920, x + 240)
    if y2 - y1 < 120 or x2 - x1 < 200:
        return False
    area = frame[y1:y2, x1:x2, :3]
    b, g, r = cv2.split(area)
    lights = ((r > 204) & (g > 160) & (b > 80) & (r > b)).astype('uint8')
    lamps = []
    for u, v, w, h, n in cv2.connectedComponentsWithStats(lights)[2][1:]:
        u, v, w, h, n = map(int, (u, v, w, h, n))
        if 8 <= w <= 85 and 6 <= h <= 65 and n >= 55:
            lamps.append((x1 + u + w // 2, y1 + v + h // 2))
    spans = [
        rx - lx
        for lx, ly in lamps for rx, ry in lamps
        if rx > lx and 130 <= rx - lx <= 440
        and abs(ly - ry) <= max(30, int(0.11 * (rx - lx)))
        and abs((lx + rx) // 2 - x) <= 35 and y <= ly <= y + 140
    ]
    if not spans:
        return False
    gold = ((r > 145) & (g > 110) & (cv2.subtract(r, b) > 50) & (cv2.subtract(g, b) > 20)).astype('uint8')
    bars = cv2.morphologyEx(gold, cv2.MORPH_OPEN, np.ones((1, 15), np.uint8))
    return any(
        18 <= int(w) <= 140 and 3 <= int(h) <= 28 and int(n) >= 4 * int(w)
        and abs(x1 + int(u) + int(w) // 2 - x) <= 30
        and max(95, int(0.55 * span)) <= (y1 + int(v) - y) <= min(360, max(240, int(1.05 * span)))
        for span in spans
        for u, v, w, h, n in cv2.connectedComponentsWithStats(bars)[2][1:]
    )


# 主裁区从 320 开始，左侧补读从 240 开始。跟踪须接受补读到的同一门。
MIN_LABEL_X = 300


def left_curtain(frame):
    """只提供一次左转复核线索，不推断门型，也不授权行走。"""
    import cv2
    import numpy as np
    if getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return None
    b,g,r = cv2.split(frame[330:580,180:650,:3])
    mask = ((r>145) & (g>110) & (cv2.subtract(r,b)>50) & (cv2.subtract(g,b)>20)).astype('uint8')
    lines = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((1,15),np.uint8))
    found = []
    for u,v,w,h,n in cv2.connectedComponentsWithStats(lines)[2][1:]:
        u,v,w,h,n = map(int,(u,v,w,h,n))
        if not (45 <= w <= 115 and 3 <= h <= .24*w and n >= w*2 and v >= 1.35*w):
            continue
        top = v-round(1.35*w)
        marks = mask[top:v-5,u:u+w]
        if (all(.012 <= part.mean() <= .4 for part in np.array_split(marks,3))
                and (g[top:v-5,u:u+w] < 95).mean() > .65):
            found.append((180+u+w//2,330+v))
    if len(found) == 1 and 260 <= found[0][0] <= 410:
        return found[0]
    return None


def _read_doors(frame, task, left, top, right, groups, *, near=False, seen=None, bottom=None, min_y=None, hints=None):
    crop_bottom = bottom if bottom is not None else (230 if near else 500)
    y_lo = min_y if min_y is not None else (65 if near else 145)
    boxes = task.ocr(frame=frame[:, :, :3], x=left/1920, y=top/1080,
                     to_x=right/1920, to_y=crop_bottom/1080, threshold=.80)
    for word in boxes or ():
        name = getattr(word, 'name', None)
        if not isinstance(name, str):
            continue
        name = ''.join(normalize('NFKC', name).split())
        if name not in _DOOR_NAMES:
            if hints is not None and name in _OCCLUDING_LABELS:
                values = tuple(getattr(word, key, None) for key in ('x','y','width','height'))
                if any(not isinstance(value, (int,float)) or not isfinite(value) for value in values):
                    continue
                center = word.center()[0]
                label_y = word.y
                if max(MIN_LABEL_X, left + 45) <= center <= min(1780, right - 45) and y_lo <= label_y <= 545:
                    hints.append((name, center, label_y))
                continue
            if name in _PARTIAL_DOOR_NAMES and not any(bad in name for bad in _PARTIAL_FORBIDDEN):
                values = tuple(getattr(word, key, None) for key in ('x','y','width','height'))
                if any(not isinstance(value, (int,float)) or not isfinite(value) for value in values):
                    continue
                center = word.center()[0]
                label_y = word.y
                if not (20 <= word.width <= 130 and 10 <= word.height <= 75
                        and max(MIN_LABEL_X, left + 45) <= center <= min(1780, right - 45)
                        and y_lo <= label_y <= 545):
                    continue
                if near and label_y >= 170:
                    continue
                kind = _PARTIAL_DOOR_NAMES[name]
                if kind == '补给门':
                    verified = _supply_marker(frame, center, label_y) and (
                        _opening_under_label(frame, center, label_y)
                        or _curtain_under_label(frame, center, label_y)
                        or _supply_threshold_bar(frame, center, label_y)
                    )
                elif kind == '精英门':
                    verified = _battle_marker(frame, center, label_y) and (
                        _opening_under_label(frame, center, label_y)
                        or _curtain_under_label(frame, center, label_y)
                        or _lit_portal(frame, center) is not None
                    )
                elif kind == '首领门':
                    verified = _marker(frame, center, label_y, '首领门')
                else:
                    verified = (
                        _opening_under_label(frame, center, label_y)
                        or _curtain_under_label(frame, center, label_y)
                        or _lit_portal(frame, center) is not None
                    )
                if verified:
                    positions = groups[kind]
                    if not any(abs(center-u) <= 12 and abs(label_y-v) <= 15 for u,v in positions):
                        positions.append((center,label_y))
            continue
        values = tuple(getattr(word, key, None) for key in ('x','y','width','height'))
        if any(not isinstance(value, (int,float)) or not isfinite(value) for value in values):
            continue
        center = word.center()[0]
        label_y = word.y
        if not (20 <= word.width <= 130 and 10 <= word.height <= 75
                and max(MIN_LABEL_X,left+45) <= center <= min(1780, right-45) and y_lo <= label_y <= 545):
            continue
        if near and label_y >= 170:
            continue
        kind = _DOOR_NAMES[name]
        if seen is not None:
            seen.add((kind, center, label_y))
        if not _marker(frame, center, label_y, kind):
            continue
        positions = groups[kind]
        if not any(abs(center-u) <= 12 and abs(label_y-v) <= 15 for u,v in positions):
            positions.append((center,label_y))


def door_action(frame, task, *, verified_prompt=False, track=None):
    """先核对门标；多门时选可区分的目标，直到确认换房才解锁。"""
    if frame is None or frame.shape[:2] != (1080, 1920):
        return None
    if not verified_prompt and not room_prompt(frame, task):
        return None
    # 已锁定入口后只复核同一光幕，避免门标重读干扰最后几步。
    if (track is not None and track.compensate and track.close_approach and track.portal and track.kind == '光幕'
            and not track.prompt_missing and not track.block_search):
        action = track.follow_portal(frame)
        if action:
            track.door_counts = track.other_counts = (0,0)
            track.door_stage = '光幕连续跟踪'
            return action
    groups = {kind: [] for kind in _DOOR_PRIORITY}
    seen = set()
    hints = []
    picking = track is None or not track.kind or track.review_choice

    def read(left,top,right,**kw):
        _read_doors(frame, task, left, top, right, groups, seen=seen, hints=hints, **kw)

    def needs_more():
        if picking:
            return not groups['战斗门']
        return not any(abs(x-track.x) <= 80 and abs(y-track.y) <= 55
                       for x,y in groups.get(track.kind, ()))

    read(320, 140, 1880)
    if needs_more():
        read(350, 120, 1550)
    if needs_more():
        read(320, 65, 1880, near=True)
    if (needs_more() and track is not None and track.close_approach
            and track.portal and track.portal[1] < 120):
        read(240, 18, 1680, near=True, bottom=175, min_y=20)
    if needs_more() and (picking or (not track.close_approach and track.x < 400)):
        # Even if a central boss/shop/elite/event is already readable, check
        # the left HUD edge before treating it as the only confirmed route.
        read(240, 140, 620)
    if needs_more() and track is not None and track.compensate:
        # 仰角偏高时门标落在 y=420..545，俯角偏低时落在 y=0..65（高度避开 155 哨兵值）。
        read(320, 420, 1880, bottom=580, min_y=420)
    if needs_more() and track is not None and track.compensate:
        read(240, 0, 1680, near=True, bottom=140, min_y=0)
    if track is not None and track.in_shop_room:
        # A merchant may carry the same label as a real shop door.
        groups['补给门'] = [(x,y) for x,y in groups['补给门'] if _supply_marker(frame,x,y)]
        seen = {p for p in seen if p[0] != '补给门' or (p[1],p[2]) in groups['补给门']}
    if picking or needs_more():
        _scan_icon_doors(frame, groups, hints, in_shop_room=bool(track and track.in_shop_room))
    if track is not None:
        track.block_search = False
        track.occluded_hint = None
        track.door_counts = len(groups['战斗门']) + len(groups['精英门']), len(groups['补给门'])
        track.other_counts = len(groups['首领门']), len(groups['事件门'])
        track.door_stage = '未识别到经图标核对的门'
    # 重叠裁区对同一个标记读出了不同门型，禁止转向、扫视和移动。
    if any(abs(x-u) <= 24 and abs(y-v) <= 20
           for k, points in groups.items() for x,y in points
           for other, rivals in groups.items() if other != k for u,v in rivals):
        if track is not None:
            track.block_search = True
            track.door_stage = '同一门标类型冲突'
        return None
    # A separately located readable door name without matching visual
    # evidence is not a proven exit, but neither is the other door proven
    # unique. Re-read before committing to a non-normal route or bare glow.
    unresolved = {k for k,x,y in seen
                  if not any(abs(x-u) <= 36 and abs(y-v) <= 25 for u,v in groups[k])}
    choice = _choose_door(groups)
    if (picking and unresolved and not groups['战斗门'] and
            (choice is None or any(_DOOR_PRIORITY.index(k) <= _DOOR_PRIORITY.index(choice[0])
                                   for k in unresolved))):
        if track is not None:
            track.block_search = True
            track.door_stage = '候选门标未复核，等待重读'
        return None

    # The outer flow checks two frames before sending input. On that second
    # frame, let a newly confirmed normal fight supersede a tentative route;
    # never switch to a different door once movement has been confirmed.
    prefer_normal = (track is not None and track.review_choice and bool(groups['战斗门']))
    if prefer_normal:
        track.close_approach = False
    if track is not None and track.kind and not prefer_normal:
        if track.portal and track.close_approach:
            # 门槛坐标不能作为文字模板坐标，也不能凭新出现的其他门解锁。
            track.block_search = any(groups.values())
            track.door_stage = '近门等待门洞复核'
            if (track.compensate and not track.prompt_missing
                    and ((sum(map(len,groups.values())) == 1 and groups.get(track.kind)
                          and groups[track.kind][0][1] <= 165
                          and abs(groups[track.kind][0][0]-track.portal[0]) <= 130)
                         or (not any(groups.values()) and track.portal[1] < 120))):
                track.door_stage = '同轴门标复核门洞'
                follow = track.follow_portal(frame)
                if follow:
                    track.review_choice = False
                return follow
            return None
        positions = groups.get(track.kind, ())
        nearby = [q for q in positions if abs(q[0]-track.x) <= 80 and abs(q[1]-track.y) <= 55]
        if len(nearby) != 1:
            any_door = any(groups.values())
            track.block_search = any_door
            track.door_stage = ('原锁定门附近有多个候选' if len(nearby) > 1 else
                                '只看到其他门，原锁定门不在局部' if any_door else '原锁定门未被识别')
            if (not any_door and track.compensate and track.kind in _FIGHT_ICONS
                    and not track.portal and (pos := _grappled_battle_door(frame, track.x, track.y))):
                track.x, track.y = pos
                track.reason = ''
                track.block_search = True
                track.door_stage = '钩索遮挡战斗门复核'
                recovered = track.direction()
                return recovered if recovered[1] == 'w' or recovered[1].endswith('_small') else None
            if (not any_door and track.kind in _FIGHT_ICONS and track.template_reads < 2
                    and not track.portal):
                track.template_reads += 1
                recovered = track.follow(frame)
                if recovered:
                    track.block_search = True
                    track.door_stage = '局部补读找回同门'
                    # 模板单独补回中线时继续等文字，不能从静止开始按 W。
                    return recovered if recovered[1].endswith('_small') else None
            return None
        # 用已锁定的门标模板确认同一对象，不能只靠另一次 OCR 坐标。
        previous = track.x, track.y, track.scale
        follow = track.follow(frame)
        if follow and max(abs(track.x-nearby[0][0]), abs(track.y-nearby[0][1])) <= 30:
            track.template_reads = 0
            track.door_stage = '同一门已续跟'
            track.review_choice = False
            return follow
        track.x, track.y, track.scale = previous
        if (track.compensate and len(positions) == 1
                and track.reason in ('门标失配', '门标不唯一')
                and track._hud_matches(frame)):
            nx, ny = nearby[0]
            track.lock(frame, nx, ny, track.kind)
            track.template_reads = 0
            track.review_choice = False
            track.door_stage = '同门模板重校准'
            return track.direction()
        track.door_stage = track.reason or 'OCR 与原门跟踪位置不一致'
        track.block_search = True
        return None
    # 同类双门按距中线、横坐标稳定排序，锁定后不随 OCR 返回顺序切换。
    if choice is None:
        if (track is not None and track.compensate and not track.prompt_missing
                and not track.block_search and getattr(track, 'allow_curtain', True)):
            resumed = track.resume_threshold(frame, task)
            if resumed is not None:
                return resumed
        if track is not None and not track.kind and not track.block_search and hints:
            rewards = [x for n, x, _ in hints if n == '住宿激励']
            hards = [x for n, x, _ in hints if n != '住宿激励']
            if rewards and hards:
                track.occluded_hint = 'd' if rewards[0] > hards[0] else 'a'
            else:
                hx = (rewards or hards)[0]
                track.occluded_hint = 'd' if hx >= 960 else 'a'
            track.door_stage = '疑似奖励/困难门遮挡普通门，待侧移错位'
        return None
    kind, x, y = choice
    if track is not None:
        track.lock(frame, x, y, kind)
        track.review_choice = kind != '战斗门'
        if (track.compensate and not track.prompt_missing and y <= 165
                and not unresolved and sum(map(len,groups.values())) == 1):
            portal = find_near_portal(frame, threshold=True)
            if not portal:
                portal = _lit_portal(frame,x)
            if portal and abs(portal[0]-x) <= 80:
                track.close_approach = True
                track.door_stage = '同轴门标复核门洞'
                return track.follow_portal(frame)
        track.door_stage = '首次锁定门标'
    return track.direction() if track is not None else _direction(x, kind)


def _direction(x, kind):
    offset = x-960
    # 门已靠近时也只微调，不因一次 OCR 偏差大幅甩过头。
    if abs(offset) <= 90:
        return '靠近'+kind, 'w'
    side = 'left' if offset < 0 else 'right'
    return '对准'+kind, side+'_small' if abs(offset) <= 300 else side


def aim_x_for(y, *, portal_width=0):
    """右越肩视角+左开实体门板补偿：越近越要把门标/光幕拉到人物正前方（屏幕偏左），避免撞左门板。"""
    if isinstance(portal_width, (int, float)) and not isinstance(portal_width, bool) and portal_width > 0:
        shift = min(210, max(100, round(portal_width * 0.65)))
        return 960 - shift
    if not isinstance(y, (int, float)) or isinstance(y, bool):
        return 932
    t = max(0.0, min(1.0, (280 - y) / 200.0))
    # 第 2 房起步目标原为 880，抵门时门洞只在 669。向画面中心收 32px。
    return round(932 - t * 140)


def _in_doorway_threshold(frame):
    """角色已踏入大幅门洞正中时，门槛光雾沉入底边并可能被衣摆遮住半侧。"""
    import cv2
    if frame is None or getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return None
    b, g, r = cv2.split(frame[:, :, :3])
    gold = (r > 135) & (g > 100) & (cv2.subtract(r, b) > 38) & (cv2.subtract(g, b) > 15)
    strong = gold & (cv2.subtract(r, b) > 75)
    if (float(g[200:750, 100:350].mean()) < 55
            and float(g[200:750, 970:1030].mean()) < 55
            and float(g[100:450, 420:900].mean()) > 55):
        if (int(gold[780:1080, 320:1020].sum()) >= 20000
                and int(strong[780:1080, 320:1020].sum()) >= 12000):
            return (720, 920, 420)
        edge = gold[20:850, 720:980]
        edge_s = strong[20:850, 720:980]
        if (int(edge_s.sum()) >= 1200
                and int(edge.any(axis=1).sum()) >= 220
                and int(strong[0:200, 450:940].sum()) >= 500):
            pb = b[20:850, 720:980][edge_s].astype('int16')
            pg = g[20:850, 720:980][edge_s].astype('int16')
            pr = r[20:850, 720:980][edge_s].astype('int16')
            if float((pg - pb).mean()) >= float((pr - pg).mean()):
                return (720, 920, 420)
    # 角色踏入敞开双开门、门楣刚移出顶边时，核对顶边起垂的窄金光内框与两侧暗门板。
    bi, gi, ri = b.astype('int16'), g.astype('int16'), r.astype('int16')
    warm = (ri > 95) & (gi > 68) & (ri - bi > 32) & (gi - bi > 14) & ((gi - bi) >= (ri - gi) * 0.75)
    strong_jamb = (ri > 125) & (gi > 90) & (ri - bi > 50) & (gi - bi > 20)
    if (int(warm[0:85, 430:600].any(axis=1).sum()) >= 35
            and int(strong_jamb[0:150, 430:600].sum()) >= 100):
        left_edge = warm[0:500, 430:600]
        row_widths = left_edge.sum(axis=1)
        active = row_widths[row_widths > 0]
        if len(active) >= 180 and int(left_edge.sum()) >= 900:
            import numpy as np
            if 10.0 <= float(np.median(active)) <= 45.0:
                lb = bi[0:500, 430:600][left_edge]
                lg = gi[0:500, 430:600][left_edge]
                lr = ri[0:500, 430:600][left_edge]
                lp = gi[100:650, 220:430]
                rp = gi[100:650, 810:990]
                inter = gi[100:500, 540:780]
                if (float((lg - lb).mean()) >= float((lr - lg).mean())
                        and float((lp < 75).mean()) >= 0.70 and float((rp < 75).mean()) >= 0.70
                        and float(lp.mean()) < 65.0 and float(rp.mean()) < 65.0
                        and 35.0 <= float(inter.mean()) <= 120.0
                        and float(inter.mean()) >= max(float(lp.mean()), float(rp.mean())) + 12.0):
                    return (720, 920, 420)
    return _open_doorway_corridor(frame) or _close_golden_threshold(frame)


def _close_golden_threshold(frame):
    """贴近大幅敞开门洞时，动态定位底部强金雾及两侧暗木框（覆盖 600px+ 贴脸宽度及任意横向偏移）。"""
    import cv2
    import numpy as np
    if frame is None or getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return None
    b, g, r = cv2.split(frame[760:1080, 320:1560, :3])
    gold = ((r > 135) & (g > 100) & (cv2.subtract(r, b) > 38) & (cv2.subtract(g, b) > 15)).astype('uint8')
    strong = ((cv2.subtract(r, b) > 75) & (gold > 0)).astype('uint8')
    joined = cv2.morphologyEx(strong, cv2.MORPH_CLOSE, np.ones((7, 71), np.uint8))
    found = []
    for u, v, w, h, _ in cv2.connectedComponentsWithStats(joined)[2][1:]:
        u, v, w, h = map(int, (u, v, w, h))
        if not (240 <= w <= 760 and 60 <= h <= 280 and w >= 1.5 * h):
            continue
        raw_s = strong[v:v + h, u:u + w] > 0
        if int(raw_s.sum()) < 15000:
            continue
        pb = b[v:v + h, u:u + w][raw_s].astype(np.int16)
        pg = g[v:v + h, u:u + w][raw_s].astype(np.int16)
        pr = r[v:v + h, u:u + w][raw_s].astype(np.int16)
        if float((pg - pb).mean()) < float((pr - pg).mean()):
            continue
        x1, x2 = 320 + u, 320 + u + w
        lp = frame[250:700, max(0, x1 - 120):max(1, x1 - 10), 1]
        rp = frame[250:700, min(1919, x2 + 10):min(1920, x2 + 120), 1]
        if lp.size < 2000 or rp.size < 2000:
            continue
        if float((lp < 75).mean()) < 0.60 or float((rp < 75).mean()) < 0.60:
            continue
        mid = frame[200:700, x1 + 40:x2 - 40, 1]
        if mid.size < 2000 or float(mid.mean()) < 55.0:
            continue
        found.append(((x1 + x2) // 2, max(650, 760 + v), max(210, min(420, w))))
    return found[0] if len(found) == 1 else None


def _open_doorway_corridor(frame):
    """贴近已敞开的单扇木门时，门楣偏暗且门内走廊呈低饱和冷色，改由两侧暗暖木门框与内沿金雾交叉定位。"""
    import cv2
    import numpy as np
    if frame is None or getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return None
    b, g, r = cv2.split(frame[:, :, :3].astype(np.int16))
    cool = (r - b <= 22) & (g >= 25) & (g <= 140)
    col_frac = cool[150:500, 320:1600].mean(axis=0)
    runs = []
    start = None
    for i, v in enumerate(col_frac):
        if v >= 0.55 and start is None:
            start = i
        elif v < 0.55 and start is not None:
            w = i - start
            if 140 <= w <= 460:
                runs.append((320 + start, 320 + i, w))
            start = None
    if start is not None:
        w = len(col_frac) - start
        if 140 <= w <= 460:
            runs.append((320 + start, 320 + len(col_frac), w))
    if not runs:
        return None
    warm = (r > 95) & (g > 68) & (r - b > 32) & (g - b > 14) & ((g - b) >= (r - g) * 0.75)
    gold = (r > 135) & (g > 100) & (r - b > 38) & (g - b > 15)
    found = []
    for lx, rx, w in runs:
        lp = g[150:600, max(0, lx - 120):max(1, lx - 15)]
        rp = g[150:600, min(1919, rx + 5):min(1920, rx + 55)]
        if lp.size < 2000 or rp.size < 2000:
            continue
        if (float((lp < 75).mean()) < 0.80 or float((rp < 75).mean()) < 0.80
                or float(lp.mean()) >= 55.0 or float(rp.mean()) >= 55.0):
            continue
        lp_rb = float((r - b)[150:600, max(0, lx - 120):max(1, lx - 15)].mean())
        rp_rb = float((r - b)[150:600, min(1919, rx + 5):min(1920, rx + 55)].mean())
        if lp_rb < 22.0 or rp_rb < 22.0:
            continue
        inter_g = float(g[150:500, lx + 10:rx - 10].mean())
        inter_rb = float((r - b)[150:500, lx + 10:rx - 10].mean())
        if not (30.0 <= inter_g <= 110.0) or inter_rb > 15.0:
            continue
        if lp_rb - inter_rb < 15.0 or rp_rb - inter_rb < 15.0:
            continue
        if float(g[0:80, lx + 10:rx - 10].mean()) >= 60.0:
            continue
        lw = int(warm[80:680, max(0, lx - 30):lx + 45].sum())
        rw = int(warm[80:680, max(0, rx - 45):min(1920, rx + 30)].sum())
        lg = int(gold[80:680, max(0, lx - 30):lx + 45].sum())
        rg = int(gold[80:680, max(0, rx - 45):min(1920, rx + 30)].sum())
        if lw < 250 or rw < 250 or lg + rg < 150:
            continue
        found.append(((lx + rx) // 2, 650, max(210, min(420, w + 20))))
    return found[0] if len(found) == 1 else None


def _floor_portals(frame):
    """不依赖房型的近景金色光幕。先跨越头发、衣摆造成的窄间断，再核对暗门洞和地面。"""
    import cv2
    import numpy as np
    b,g,r = cv2.split(frame[420:950,320:1560,:3])
    gold = ((r>135)&(g>100)&(cv2.subtract(r,b)>38)&(cv2.subtract(g,b)>15)).astype('uint8')
    joined = cv2.morphologyEx(gold,cv2.MORPH_CLOSE,np.ones((5,91),np.uint8))
    for u,v,w,h,n in cv2.connectedComponentsWithStats(joined)[2][1:]:
        u,v,w,h,n = map(int,(u,v,w,h,n))
        if not (125 <= w <= 560 and 35 <= h <= 225 and w >= 1.65*h and n>=4200):
            continue
        x,y = 320+u+w//2,420+v
        raw = gold[v:v+h,u:u+w]
        # 棋盘地砖/赌场木地板也有暖色反光，必须有成片高饱和金光才能作为独立门槛。
        strong = (cv2.subtract(r[v:v+h,u:u+w],b[v:v+h,u:u+w]) > 75) & (raw>0)
        if strong.sum() < 850 or raw.sum() < 2800:
            continue
        if strong.sum() / (w * h) < 0.12 or strong.sum() / raw.sum() < 0.30:
            continue
        pb = b[v:v+h,u:u+w][strong].astype(np.int16)
        pg = g[v:v+h,u:u+w][strong].astype(np.int16)
        pr = r[v:v+h,u:u+w][strong].astype(np.int16)
        if float((pg - pb).mean()) < float((pr - pg).mean()):
            continue
        if raw.sum()<2800 or (raw.sum(axis=1)>w*.28).sum()<18:
            continue
        if ((frame[y-305:y-160,x-60:x+60,1]<85).mean()>.62
                and (frame[y+h+8:y+h+50,x-w//2-45:x+w//2+45,1]<100).mean()>.55
                and all((frame[y-150:y,l:l+30,1]<95).mean()>.6
                        for l in (320+u-35,320+u+w+5))):
            yield x,max(610,y),max(210,w)


def _panel_openings(frame):
    """双开门上沿与流光相连时，用水平开运算分离门楣，复核竖边及脚下光雾。"""
    import cv2
    import numpy as np
    b,g,r = cv2.split(frame[:950,320:1480,:3])
    gold = ((r>135) & (g>100) & (cv2.subtract(r,b)>38) & (cv2.subtract(g,b)>15)).astype('uint8')
    lintels = cv2.morphologyEx(gold[:330],cv2.MORPH_OPEN,np.ones((1,15),np.uint8))
    for x,y,w,h,n in cv2.connectedComponentsWithStats(lintels)[2][1:]:
        x,y,w,h,n = map(int,(x,y,w,h,n))
        if not (160 <= w <= 450 and 3 <= h <= .32*w and n >= 4*w and x>=45 and x+w+45<1160):
            continue
        bottom = y+h
        wall = g[bottom:bottom+130,x+25:x+w-25]
        if (wall<85).mean()<.67:
            continue
        if not any(gold[bottom:bottom+230,u-42:u+42].any(axis=1).mean()>.65 for u in (x,x+w)):
            continue
        floor = gold[610:910,x-30:x+w+30]
        rows = np.flatnonzero(floor.sum(axis=1) >= 32)
        if len(rows)>=30 and floor.sum()>=3000:
            yield 320+x+w//2, 610+int(rows[0]), max(210,w)


def _open_double_doorways(frame):
    """贴近已敞开的双开门时，门底金雾消失，改由柔金门楣、垂向内框金辉、两侧暗门扇及暗门内景交叉定位。"""
    import cv2
    import numpy as np
    if frame is None or getattr(frame, 'shape', ())[:2] != (1080, 1920):
        return
    b, g, r = cv2.split(frame[:, :, :3].astype(np.int16))
    warm = (r > 95) & (g > 68) & (r - b > 32) & (g - b > 14) & ((g - b) >= (r - g) * 0.75)
    sub_warm = warm[0:360, 320:1600].astype(np.uint8)
    joined = cv2.morphologyEx(sub_warm, cv2.MORPH_CLOSE, np.ones((5, 21), np.uint8))
    for x, y, w, h, _ in cv2.connectedComponentsWithStats(joined, connectivity=8)[2][1:]:
        x, y, w, h = map(int, (x, y, w, h))
        if not (110 <= w <= 500 and 18 <= h <= 350):
            continue
        lx, ly = 320 + x, y
        if ly > 260:
            continue
        top_band = warm[ly:min(ly + 40, ly + h), lx:lx + w]
        if float(top_band.any(axis=0).mean()) < 0.78:
            continue
        comp_w = warm[ly:ly + h, lx:lx + w]
        if int(comp_w.sum()) < 800:
            continue
        strong_px = int(((r[ly:ly + h, lx:lx + w] > 125)
                         & (g[ly:ly + h, lx:lx + w] > 90)
                         & (r[ly:ly + h, lx:lx + w] - b[ly:ly + h, lx:lx + w] > 50)).sum())
        if strong_px < 150:
            continue
        cb = b[ly:ly + h, lx:lx + w][comp_w]
        cg = g[ly:ly + h, lx:lx + w][comp_w]
        cr = r[ly:ly + h, lx:lx + w][comp_w]
        if float((cg - cb).mean()) < float((cr - cg).mean()):
            continue
        if ly >= 10:
            above = g[max(0, ly - 35):ly - 5, lx + 15:lx + w - 15]
            if above.size and float(above.mean()) >= 65.0:
                continue
        else:
            top_glow = g[ly:min(40, ly + h), lx + 15:lx + w - 15]
            if top_glow.size and float(top_glow.mean()) >= 120.0:
                continue
        lj_slice = warm[ly:min(550, ly + 350), max(0, lx - 25):lx + 55]
        rj_slice = warm[ly:min(550, ly + 350), max(0, lx + w - 55):min(1920, lx + w + 25)]
        if max(int(lj_slice.any(axis=1).sum()), int(rj_slice.any(axis=1).sum())) < 120:
            continue
        if max(int(lj_slice.sum()), int(rj_slice.sum())) < 700:
            continue
        py1, py2 = ly + 40, min(680, ly + 460)
        lp = g[py1:py2, max(0, lx - 130):max(1, lx - 15)]
        rp = g[py1:py2, min(1919, lx + w + 15):min(1920, lx + w + 130)]
        if lp.size < 2000 or rp.size < 2000:
            continue
        if float((lp < 75).mean()) < 0.65 or float((rp < 75).mean()) < 0.65:
            continue
        inter = g[ly + 30:min(450, ly + 260), lx + 20:lx + w - 20]
        if inter.size < 1000 or float((inter < 95).mean()) < 0.70:
            continue
        yield lx + w // 2, 650, max(210, min(420, w + 40))


def _threshold_openings(frame, *, floor_only=False):
    """门楣被遮住时，用一侧金边、门槛光雾和两扇暗门板交叉定位。返回门槛的 y。"""
    import cv2
    import numpy as np

    if not floor_only:
        panels = list(_panel_openings(frame))
        if panels:
            yield from panels
            return
    floor_glows = []
    fragments = []
    split_glows = []
    slits = []
    tall_edges = []

    def regions(top, bottom, floor):
        b, g, r = cv2.split(frame[top:bottom, 320:1540, :3].astype(np.int16))
        red, green, rb, gb = (155,110,65,28) if floor else (110,76,48,19)
        mask = (r > red) & (g > green) & (r-b > rb) & (g-b > gb)
        for x, y, w, h, area in cv2.connectedComponentsWithStats(mask.astype('uint8'))[2][1:]:
            if floor:
                if (72 <= w <= 260 and 75 <= h <= 250 and .45*h <= w <= 2.3*h
                        and area >= 4400 and area >= w*h*.40):
                    # 贴门后竖边常被人物完全挡住。金光必须集中在下方，
                    # 两侧都是暗部，且上方不是一整面同色地板。
                    l, t, width, height = int(x)+320, int(y)+top, int(w), int(h)
                    rgt = l+width
                    sides = (frame[t:t+height, start:start+45, 1] for start in (l-50,rgt+5))
                    raw_hit = mask[y:y+h, x:x+w]
                    gold_hue = (raw_hit.any()
                                and float((g[y:y+h, x:x+w][raw_hit] - b[y:y+h, x:x+w][raw_hit]).mean())
                                >= float((r[y:y+h, x:x+w][raw_hit] - g[y:y+h, x:x+w][raw_hit]).mean()))
                    if (gold_hue and all((s < 75).mean() >= .55 for s in sides)
                            and frame[t-65:t-5,l:rgt,1].mean() < 105):
                        floor_glows.append((l+width//2, t, max(210, min(380, 2*width))))
                # 双开门右半侧光幕被手臂切断时，不能拿剩余亮块的中心当门心。
                # 保留候选，待同帧另一侧缝隙和门板竖沿共同验证。
                if 55 <= w <= 155 and 80 <= h <= 210 and area >= max(3000, w*h*.38):
                    split_glows.append((int(x)+320, int(y)+top, int(w), int(h)))
                if 8 <= w <= 32 and 18 <= h <= 110 and area >= max(165, w*h*.35):
                    slits.append((int(x+w//2)+320, int(y)+top))
                if 8 <= w <= 55 and 25 <= h <= 110 and area >= 165 and area >= w*h*.24:
                    fragments.append((int(x+w//2)+320, int(y)+top))
                if not (25 <= w <= 430 and h >= (35 if w >= 120 else 65) and area >= 1800 and area >= w*h*.24):
                    continue
            else:
                if h >= 185 and 3 <= w <= 48 and h >= 5*w and area >= 600:
                    tall_edges.append(int(x+w//2)+320)
                if not (h >= 85 and 2 <= w <= 32 and h >= 4*w and area >= 175):
                    continue
            yield int(x)+320, int(y)+top, int(w)

    lights = list(regions(610, 980, True))
    if not floor_glows:
        b, g, r = cv2.split(frame[610:980, 320:1540, :3].astype(np.int16))
        raw_mask = ((r > 155) & (g > 110) & (r-b > 65) & (g-b > 28)).astype('uint8')
        closed = cv2.morphologyEx(raw_mask, cv2.MORPH_CLOSE, np.ones((5, 9), np.uint8))
        for x, y, w, h, area in cv2.connectedComponentsWithStats(closed)[2][1:]:
            if not (72 <= w <= 260 and 75 <= h <= 250 and .45*h <= w <= 2.3*h
                    and area >= 3600 and area >= w*h*.40):
                continue
            raw_slice = raw_mask[y:y+h, x:x+w] > 0
            raw_area = int(raw_slice.sum())
            if raw_area < 3200:
                continue
            if (float((g[y:y+h, x:x+w][raw_slice] - b[y:y+h, x:x+w][raw_slice]).mean())
                    < float((r[y:y+h, x:x+w][raw_slice] - g[y:y+h, x:x+w][raw_slice]).mean())):
                continue
            l, t, width, height = int(x)+320, int(y)+610, int(w), int(h)
            rgt = l+width
            sides = (frame[t:t+height, start:start+45, 1] for start in (l-50, rgt+5))
            if (all((s < 75).mean() >= .55 for s in sides)
                    and frame[t-65:t-5, l:rgt, 1].mean() < 105):
                floor_glows.append((l+width//2, t, max(210, min(380, 2*width))))
    # 补给房出口为单扇木门，横向光带较扁。整条光带可见时直接使用两端中点。
    for left,top,width in lights:
        if not 120 <= width <= 350 or not 610 <= top <= 830:
            continue
        center = left+width//2
        b,g,r = cv2.split(frame[top:top+65,left:left+width,:3].astype(np.int16))
        band = (r>155)&(g>110)&(r-b>65)&(g-b>28)
        if ((band.sum(axis=1)>.55*width).sum() >= 15
                and float((g[band] - b[band]).mean()) >= float((r[band] - g[band]).mean())
                and (frame[260:440,center-60:center+60,1]<75).mean()>.75
                and all((frame[375:top,u:u+38,1]<80).mean()>.70 for u in (left-40,left+width))
                and (frame[top+88:top+115,left:left+width,1]<95).mean()>.70):
            floor_glows.append((center,top,max(width,210)))
    for left, top, width, height in split_glows:
        right = left + width
        gaps = [(x,y) for x,y in slits if 45 <= left-x <= 115
                and 135 <= right-x <= 220 and abs(y-top) <= 55]
        if len(gaps) != 1:
            continue
        # 内沿须自上而下连续且右侧为暗门板，排除地面反光和单点特效。
        panel = frame[370:top, right+15:right+80, 1]
        edge = frame[370:top, right-10:right+45, 1].astype(np.int16)
        if ((panel < 65).mean() < .8 or frame[top-65:top-5,left:right,1].mean() >= 105
                or (np.abs(edge[:,4:] - edge[:,:-4]) > 14).mean(axis=0).max() < .55):
            continue
        # 左缝为可见下界，右沿为上界。仅使用可见通道的中点，不外推被遮挡的边。
        center = (gaps[0][0]+right)//2
        floor_glows = [p for p in floor_glows if p[0] != left+width//2]
        floor_glows.append((center, top, 210))
    if floor_only:
        yield from floor_glows
        return
    found = []
    if lights or len(fragments) >= 2:
        edges = list(regions(336, 610, False))

        def dark_panels(left, right, y):
            # 门槛下的亮地面不属于门板。人物衣摆也会遮挡门板下段。
            return all((frame[445:min(y,805), start:start+50, 1] < 65).mean() >= .55
                       for start in (left-65, right+5))

        if not lights:
            # 近距离人物遮住了大部分门槛。只有一条长金边及门内两处独立光斑
            # 同时成立才估计中心，避免单个特效被当作出口。
            for edge in tall_edges:
                local = [(x,y) for x,y in fragments if 35 <= abs(x-edge) <= 235]
                if len(local) != 2:
                    continue
                (a, y), (b, z) = sorted(local)
                if not (45 <= b-a <= 135 and abs(y-z) <= 65 and (a-edge)*(b-edge) > 0):
                    continue
                center = (a+b)//2
                width = 2*abs(center-edge)
                if 170 <= width <= 340 and dark_panels(center-width//2, center+width//2, min(y,z)):
                    found.append((center, min(y,z), width))
        else:
            found.extend(floor_glows)
            for x, _, w in edges:
                edge = x + w//2
                # 人物可能将同一扇门的光雾分成多块。同一金边同一侧仅取最远端（最宽）的合法区间。
                by_side = {'left': [], 'right': []}
                for a, y, size in lights:
                    for side, left, right in (('right', edge, a+size), ('left', a, edge)):
                        width = right-left
                        if not (170 <= width <= 460 and left-25 <= a and a+size <= right+25):
                            continue
                        if not dark_panels(left, right, y):
                            continue
                        by_side[side].append(((left+right)//2, y, width))
                for candidates in by_side.values():
                    if candidates:
                        found.append(max(candidates, key=lambda p: p[2]))
    for cand in _open_double_doorways(frame):
        if all(abs(cand[0] - p[0]) > 70 for p in found):
            found.append(cand)
    # 同一扇门可能由多条金边+光雾碎片组合出高度重叠的候选区间；按宽度降序去重合并，保留独立异位门以维持歧义拒绝。
    merged = []
    for cand in sorted(found, key=lambda p: p[2], reverse=True):
        cx, y, w = cand
        l1, r1 = cx - w // 2, cx + w // 2
        if any(
            abs(y - my) <= 60 and min(r1, mx + mw // 2) - max(l1, mx - mw // 2) >= min(w, mw) * 0.5
            for mx, my, mw in merged
        ):
            continue
        merged.append(cand)
    yield from merged


def portal_aim(portal, *, compensate=False):
    # 已看到脚下门槛时人物位于画面左侧。避免按远处门楣的宽度将镜头拉过头。
    if portal[1] >= 610:
        return 720
    if compensate and portal[1] < 330 and portal[2] <= 240:
        return aim_x_for(65)
    return aim_x_for(None, portal_width=portal[2])


def find_near_portal(frame, *, threshold=False):
    """门标飞出顶边时的近门金色光幕严格检测：需同时具备亮顶沿、暗门洞、双侧木框及底部金色光雾。"""
    if frame is None or frame.shape[:2] != (1080, 1920):
        return None
    best = None
    for cx in range(520, 1481, 80):
        for top in (70, 120, 180, 240, 300):
            portal = _portal(frame, cx, top)
            if not portal:
                continue
            px, py, pw = portal
            if pw < 190:
                continue
            y1 = min(1000, py + round(pw * 1.2))
            y2 = min(1020, py + round(pw * 2.7))
            x1 = max(0, px - pw // 2 + 20)
            x2 = min(1920, px + pw // 2 - 20)
            if y2 <= y1 + 20 or x2 <= x1 + 40:
                continue
            sub = frame[y1:y2, x1:x2, :3].astype('int16')
            b, g, r = sub[:, :, 0], sub[:, :, 1], sub[:, :, 2]
            fog = ((r > 135) & (g > 105) & (r - b > 38) & (g - b > 18)).sum()
            if fog / max(1, sub.shape[0] * sub.shape[1]) >= 0.08:
                if best is not None and abs(px - best[0]) > 90:
                    return None  # 两扇不同的光幕，不能只凭宽度选门
                if best is None or pw > best[2]:
                    best = portal
    # 双开门的深色门板缺少连续棕色边线，改由上沿和门底光雾交叉定位。
    for candidate in _gold_openings(frame, 320, 12, 1680, 1020, 170, 500):
        cx, cy, width = candidate
        if cy > 330:
            continue
        if best is not None and abs(cx-best[0]) > 90:
            return None
        if best is None:
            best = candidate
    if threshold:
        floors = list(_floor_portals(frame))
        if floors and max(p[0] for p in floors)-min(p[0] for p in floors)>90:
            return None
        if floors and best and abs(floors[0][0]-best[0]) > 90:
            return None
        if floors:
            best = floors[0]
        for candidate in _threshold_openings(frame):
            if best is not None and abs(candidate[0]-best[0]) > 90:
                bx, by, bw = best
                cx, cy, cw = candidate
                same_wide = (
                    by >= 610 and cy >= 610 and abs(by - cy) <= 90
                    and min(bx + bw // 2, cx + cw // 2) - max(bx - bw // 2, cx - cw // 2) >= min(bw, cw) * 0.5
                )
                if not same_wide:
                    return None
                if cw > bw:
                    best = candidate
                continue
            if best is None or best[1] < 610 or candidate[2] > best[2]:
                best = candidate
    return best


def _portal(frame, x, top):
    """只在已确认的近门下方找发光横沿、暗色门洞及两侧木框。"""
    import numpy as np
    area = frame[:440,x-320:x+320,:3]
    line = area[:,280:360,1].mean(axis=1)
    lo, hi = max(0,top-64), min(len(line)-12, top+32)
    if lo >= hi:
        return None
    rise = line[lo+12:hi+12] - line[lo:hi]
    y = int(rise.argmax())+lo+6
    if y+110 > len(line) or rise.max() < 35 or line[y+80:y+110].mean() > 65:
        return None
    band = area[y+65:y+125].mean(axis=0)
    wood = band[:,2]-band[:,0] > 42
    edges = np.flatnonzero(np.convolve(wood.astype('int16'), np.ones(10), 'same') >= 9)
    left, right = edges[edges<320], edges[edges>=320]
    if not left.size or not right.size:
        return None
    l, r = int(left[-1]), int(right[0])
    if l > 265 or r < 375 or not 170 <= r-l <= 500:
        return None
    glow = area[y+6:y+20,l+35:r-35].mean(axis=(0,1))
    if glow[1] < 60 or glow[2]-glow[0] < 32:
        return None
    return x+(l+r)//2-320, y, r-l


class DoorTrack:
    """沿用刚确认的房号、选门提示和门标。持键时只比对局部画面，不等待 OCR。"""
    kind = None
    in_shop_room = False
    prompt_missing = False
    review_choice = False
    reason = ''
    block_search = False
    occluded_hint = None
    door_counts = (0, 0)
    other_counts = (0, 0)
    door_stage = ""

    def __init__(self, *, compensate=False, allow_curtain=True):
        self.compensate = compensate
        self.allow_curtain = allow_curtain
        self.close_approach = False
        self.side_steps = 0
        self.stalls = 0
        self.correct_stall = False
        self.midpoint_check = False
        self.portal = None
        self.portal_until = 0.
        self.crossing = False
        self.occluded_hint = None

    def direction(self, *, walking=False):
        if not self.compensate:
            return _direction(self.x, self.kind)
        # 起步、转向和持键使用同一越肩目标。持键时扩大容差，避免边缘反复松键。
        offset = self.x - aim_x_for(self.y)
        tolerance = 22 if self.midpoint_check else TURN_CENTER_PX
        if abs(offset) <= (125 if walking else tolerance):
            return '靠近' + self.kind, 'w'
        side = 'left' if offset < 0 else 'right'
        return '对准' + self.kind, side + '_small' if abs(offset) <= 300 else side

    @staticmethod
    def _hud(frame):
        import cv2
        # 取亮字，减少走动时墙面、光照对透明 HUD 的影响。
        for l,t,r,b in ((49,149,127,183), (52,243,267,270), (76,293,302,321)):
            yield cv2.threshold(cv2.cvtColor(frame[t:b,l:r,:3], cv2.COLOR_BGR2GRAY),
                                 135, 255, cv2.THRESH_TOZERO)[1]

    def _hud_matches(self, frame):
        import cv2
        if not getattr(self, 'hud', None):
            return False
        return all(
            original.std() >= 10
            and cv2.matchTemplate(current, original, cv2.TM_CCOEFF_NORMED).max() >= .70
            for original, current in zip(self.hud, self._hud(frame))
        )

    def lock(self, frame, x, y, kind):
        import cv2
        self.kind = kind
        self.hud = tuple(line[4:-4,4:-4] for line in self._hud(frame))
        # 战后或补给房已由房号和带图案门名确认。空提示行不能作模板，
        # 两条独立的房号、难度模板仍须逐帧匹配。
        if self.prompt_missing and self.hud[2].std() < 10:
            self.hud = self.hud[:2]
        self.x, self.y = x, y
        self.half_w = 52 if kind != '战斗门' else 34
        y0, y1 = max(0, y - 54), min(1080, y + 25)
        x0, x1 = max(0, x - self.half_w), min(1920, x + self.half_w)
        self.mark_y_offset = y - y0
        self.mark = cv2.cvtColor(frame[y0:y1, x0:x1, :3], cv2.COLOR_BGR2GRAY)
        # 远处门标逐渐放大，钩索光圈会独立移动。保留 4 字门标完整宽度，
        # 减轻平滑避免砖墙产生伪峰，并安全裁剪贴近顶边的门标。
        ty0 = y - y0
        ty1 = min(self.mark.shape[0], ty0 + 24)
        text = cv2.GaussianBlur(self.mark, (3, 3), 0.8)[ty0:ty1, 11:-11]
        self.labels = []
        if text.std() >= 15:
            for i in range(-1, 19):
                scale = 1 + i*.08
                self.labels.append(cv2.resize(text, None, fx=scale, fy=scale))
        iy0, iy1 = max(0, ty0 - 48), max(0, ty0 - 4)
        ix0, ix1 = max(0, self.half_w - 26), min(self.mark.shape[1], self.half_w + 26)
        icon = self.mark[iy0:iy1, ix0:ix1]
        self.icon_labels = []
        self.icon_dy = 0
        if icon.shape[0] >= 20 and icon.shape[1] >= 20 and icon.std() >= 15:
            icon_blur = cv2.GaussianBlur(icon, (3, 3), 0.8)
            self.icon_dy = ty0 - (iy0 + iy1) // 2
            for i in range(-1, 19):
                scale = 1 + i*.08
                self.icon_labels.append(cv2.resize(icon_blur, None, fx=scale, fy=scale))
        self.scale = 1
        self.template_reads = 0
        self.portal = None
        self.portal_until = 0.
        self.crossing = False

    def _locate(self, frame, reach):
        import cv2
        # 相邻帧只在当前尺寸附近搜索，不允许另一个相似目标接管跟踪。
        labels = self.labels[max(0,self.scale-1):self.scale+3]
        half_w = getattr(self, 'half_w', 34)
        width = max(64, half_w + 16) if labels else half_w
        mark_y_offset = getattr(self, 'mark_y_offset', 54)
        left, right = max(240, self.x-reach-width), min(1880, self.x+reach+width)
        top = max(0, self.y-(80 if labels else 134))
        bottom = min(590, self.y+(130 if labels else 105))
        if bottom <= top or right <= left:
            return None
        area = cv2.cvtColor(frame[top:bottom,left:right,:3], cv2.COLOR_BGR2GRAY)
        if labels:
            area = cv2.GaussianBlur(area, (3, 3), 0.8)
        threshold = .72
        hits = []
        for index, template in enumerate(labels or [self.mark], max(0,self.scale-1)):
            if area.shape[0] < template.shape[0] or area.shape[1] < template.shape[1]:
                continue
            scores = cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED)
            _, best, _, (u,v) = cv2.minMaxLoc(scores)
            if best < threshold:
                continue
            scores[max(0,v-16):v+17,max(0,u-16):u+17] = 0
            second = float(scores.max())
            x = left+u+template.shape[1]//2
            y = top+v+(0 if labels else mark_y_offset)
            hits.append((best, second, x, y, index))
        if not hits:
            icon_labels = getattr(self, 'icon_labels', None)
            icon_dy = getattr(self, 'icon_dy', 0)
            if not icon_labels or icon_dy <= 0:
                return None
            sub_icons = icon_labels[max(0, self.scale - 1):self.scale + 3]
            icon_y = self.y - icon_dy
            il = max(240, self.x - reach - 44)
            ir = min(1880, self.x + reach + 44)
            it = max(0, icon_y - 52)
            ib = min(590, icon_y + 52)
            if ib <= it or ir <= il:
                return None
            iarea = cv2.GaussianBlur(
                cv2.cvtColor(frame[it:ib, il:ir, :3], cv2.COLOR_BGR2GRAY), (3, 3), 0.8
            )
            ihits = []
            for index, template in enumerate(sub_icons, max(0, self.scale - 1)):
                if iarea.shape[0] < template.shape[0] or iarea.shape[1] < template.shape[1]:
                    continue
                scores = cv2.matchTemplate(iarea, template, cv2.TM_CCOEFF_NORMED)
                _, best, _, (u, v) = cv2.minMaxLoc(scores)
                if best < threshold:
                    continue
                scores[max(0, v - 16):v + 17, max(0, u - 16):u + 17] = 0
                second = float(scores.max())
                ix = il + u + template.shape[1] // 2
                iy = it + v + template.shape[0] // 2
                scale_f = 1 + (index - 1) * .08
                ihits.append((best, second, ix, iy + round(icon_dy * scale_f), index))
            if not ihits:
                return None
            winner = max(ihits, key=lambda h: h[0])
            wbest, wsec, wx, wy, widx = winner
            rival_floor = max(threshold, wbest - 0.12)
            if wsec >= rival_floor or any(
                    (abs(mx - wx) > 16 or abs(my - wy) > 16) and b >= rival_floor
                    for b, _, mx, my, _ in ihits):
                self.reason = '门标不唯一'
                return None
            self.reason = ''
            return wbest, wx, wy, widx
        winner = max(hits, key=lambda h: h[0])
        wbest, wsec, wx, wy, widx = winner
        rival_floor = max(threshold, wbest - 0.12)
        if wsec >= rival_floor or any(
                (abs(mx - wx) > 16 or abs(my - wy) > 16) and b >= rival_floor
                for b, _, mx, my, _ in hits):
            self.reason = '门标不唯一'
            return None
        return wbest, wx, wy, widx

    def begin_crossing(self):
        self.review_choice = False
        # 仅记录穿门阶段。每帧仍需核验门洞、方向和唯一性。
        if self.compensate and self.close_approach and self.portal:
            self.crossing = True

    def _threshold_direction(self, frame):
        action = self._portal_direction(walking=True)
        if action and not self.crossing and self.close_approach:
            # 仅在已锁定的门口、已按住 W 且宽光幕与前进线重合时记录穿门状态。
            # 不在这里重新按键或续期。房号、难度、停止键与焦点仍逐帧检查。
            glows = list(_threshold_openings(frame, floor_only=True))
            if len(glows) == 1 and abs(glows[0][0]-self.x) <= 60 and abs(glows[0][0]-720) <= 72:
                self.crossing = True
        return action

    def _continue_threshold(self, frame):
        """HUD 刚复核过。只允许近门已持有的 W 延续到唯一、位置相符的门槛。"""
        if not self.compensate or not self.close_approach or self.block_search:
            return None
        matches = [*_threshold_openings(frame), *_floor_portals(frame)]
        if not matches or max(p[0] for p in matches)-min(p[0] for p in matches) > 70:
            return None
        threshold = max(matches, key=lambda p: p[2])
        if abs(threshold[0]-self.x) > 90:
            return None
        if not self.portal:
            self.portal_until = monotonic() + 2.2
        self.portal = threshold
        self.x, self.y = threshold[:2]
        self.reason = ''
        return self._threshold_direction(frame)

    def follow(self, frame, *, turning=False, walking=False):
        import cv2
        if turning or walking:
            self.review_choice = False
        self.reason = '画面无效'
        if not self.kind or frame is None or frame.shape[:2] != (1080,1920):
            return None
        self.reason = '房号、难度或选门提示变化'
        if not self._hud_matches(frame):
            return None
        # 近门字样会从顶部移出。仅持键中可延续同一门洞，不能用门框起步或转向。
        if walking and self.portal:
            self.reason = '近门不再可见'
            x, top, width = self.portal
            if monotonic() > self.portal_until:
                return None
            if top >= 610:
                openings = [*_threshold_openings(frame), *_floor_portals(frame)]
                if openings and max(p[0] for p in openings)-min(p[0] for p in openings) > 70:
                    self.reason = '门槛不唯一'
                    return None
                matches = [p for p in openings
                           if abs(p[0]-x) <= 90 and abs(p[1]-top) <= 110
                           and width-35 <= p[2] <= width+120]
                if not matches:
                    if self.compensate and top >= 610:
                        doorway = _in_doorway_threshold(frame)
                        if doorway and abs(doorway[0] - x) <= 220:
                            self.portal = doorway
                            self.x, self.y = doorway[:2]
                            self.reason = ''
                            return self._threshold_direction(frame)
                    return None
                self.portal = max(matches, key=lambda p: p[2])
                self.x, self.y = self.portal[:2]
                self.reason = ''
                return self._threshold_direction(frame)
            current = _portal(frame, x, top)
            if not current and self.compensate:
                current = _lit_portal(frame,x)
            if not current:
                local = [p for p in _gold_openings(frame, max(0,x-370), max(0,top-100),
                                                   min(1920,x+370), 1020, 170, 510)
                         if abs(p[0]-x) <= 90 and p[1] <= top+20]
                if len(local) > 1:
                    return None
                current = local[0] if local else None
            if not current:
                continued = self._continue_threshold(frame)
                if continued:
                    return continued
                if self.compensate and top < 120:
                    doorway = _in_doorway_threshold(frame)
                    if doorway and abs(doorway[0] - x) <= 220:
                        self.portal = doorway
                        self.x, self.y = doorway[:2]
                        self.reason = ''
                        return self._threshold_direction(frame)
                return None
            cx, cy, size = current
            if (not 520 <= cx <= 1300 or abs(cx-x) > 90 or cy > top+20
                    or not width-25 <= size <= width+120):
                return None
            self.portal = current
            if (self.compensate and size >= 235 and not self.crossing
                    and abs(cx-aim_x_for(65)) <= 52):
                self.crossing = True
            self.x, self.y = cx, cy
            self.reason = ''
            return self._portal_direction(walking=True)
        reach = 420 if turning else 80
        self.reason = '门标失配'
        found = self._locate(frame, reach)
        if not found:
            if walking and self.y <= 110 and self.reason == '门标失配':
                return self._continue_threshold(frame)
            if (self.compensate and self.kind in _FIGHT_ICONS and not self.portal
                    and self.reason == '门标失配'
                    and (pos := _grappled_battle_door(frame, self.x, self.y))):
                self.x, self.y = pos
                self.reason = ''
                return self.direction(walking=walking)
            return None
        _, x, y, index = found
        if abs(x-self.x) > reach or abs(y-self.y) > 80:
            return None
        self.reason = '门标图案未确认'
        min_y = 0 if (self.close_approach or self.y < 55) else 55
        if not (MIN_LABEL_X <= x <= 1780 and min_y <= y <= 545 and _marker(frame, x, y, self.kind)):
            if walking and self.y <= 110:
                return self._continue_threshold(frame)
            return None
        self.x, self.y, self.scale = x, y, index
        if walking:
            self.close_approach = y <= 165 and 620 <= x <= 1220
        if walking and self.close_approach:
            # 门标仍在顶边时就交接，避免下一帧文字出界、人物动画又遮住门槛。
            # 一旦接管，以门洞偏差决定保持 W 或松键，禁止退回门标继续转镜头。
            if self.compensate and y <= 110:
                transition = self._continue_threshold(frame)
                if self.portal:
                    return transition
            for offset_y in (110, 135):
                portal = _portal(frame, x, y + offset_y)
                if portal and 640 <= portal[0] <= 1280 and abs(portal[0]-x) <= 70:
                    self.portal = portal
                    self.portal_until = monotonic() + 2.2
                    if self.compensate:
                        return self._portal_direction(walking=True)
                    break
        self.reason = ''
        if not walking:
            self.portal = None
        if self.compensate:
            return self.direction(walking=walking)
        # Enter at the original +/-90. Only extend the margin for an already
        # tracked battle door while W is held (left margin allows parallax aim).
        if walking and self.kind in _FIGHT_ICONS:
            low_x = min(835, aim_x_for(y) - 125)
            if low_x <= x <= 1085:
                return '靠近'+self.kind, 'w'
        return _direction(x, self.kind)

    def _portal_direction(self, *, walking=False):
        cx, top, width = self.portal
        aim = portal_aim(self.portal, compensate=self.compensate)
        offset = cx - aim
        if self.compensate:
            # 门槛近似人物前进线在门平面的投影。留出死区，避免在近门门洞与门楣之间来回切换振荡。
            margin = min(
                110 if top >= 610 else (95 if top < 330 else 70),
                max(35, round(width * (.40 if top < 330 else .30))),
            )
            if walking:
                margin += 14
            if self.kind == '光幕' and not self.correct_stall:
                # 短横移存在滑行。入口边缘之外先把镜头转正，穿门时只保持 W。
                if abs(offset) > max(margin, 90):
                    if walking:
                        self.reason = '偏离已确认光幕'
                        return None
                    return '对准近门光幕', 'left_small' if offset < 0 else 'right_small'
                margin = max(margin,90)
            # 卡住后只在最新门洞仍能给出明确方向时小步横移。居中则仅复走一次。
            if self.correct_stall and not walking:
                margin = min(margin, 24)
            if abs(offset) > margin:
                self.portal_until = 0.
                if walking:
                    self.reason = '偏离门洞中线，松开前进重新对齐'
                    return None
                if top >= 610 and abs(offset) <= min(220,width*.98):
                    self.portal_until = monotonic() + 2.5
                    return '横移对准门洞', 'a' if offset < 0 else 'd'
                return '对准近门光幕', 'left_small' if offset < 0 else 'right_small'
        elif abs(offset) > 75 and not walking:
            return '对准近门光幕', 'left_small' if offset < 0 else 'right_small'
        if not walking:
            self.portal_until = monotonic() + 2.5
        return '靠近'+self.kind, 'w'

    def resume_threshold(self, frame, task):
        # 已复核选门提示、当前房号且未发现其他门标。唯一近景光幕即可接手，
        # 不猜门型，不进入商店交互。外层仍需两帧同向和执行前新帧复核。
        portal = find_near_portal(frame, threshold=True)
        if not portal or portal[1] < 610 or abs(portal[0]-720) > min(210, portal[2]):
            return None
        self.kind = '光幕'
        self.x,self.y = portal[:2]
        self.portal = portal
        self.close_approach = True
        self.scale = 1
        self.template_reads = 0
        self.door_stage = '选门页唯一近景光幕'
        return self.follow_portal(frame)

    def follow_portal(self, frame, *, turning=False):
        """已贴近门且文字移出顶边时，在确认 HUD 不变的前提下跟踪金色光幕中心并对齐人物正前方。"""
        import cv2
        self.reason = '画面无效'
        if frame is None or frame.shape[:2] != (1080, 1920):
            return None
        if not getattr(self, 'hud', None):
            self.hud = tuple(line[4:-4, 4:-4] for line in self._hud(frame))
        else:
            self.reason = '房号、难度或选门提示变化'
            if not self._hud_matches(frame):
                return None
        self.crossing = False
        portal = find_near_portal(frame, threshold=bool(self.compensate and self.kind and self.close_approach))
        in_doorway = False
        if not portal and self.kind and self.close_approach and self.compensate:
            portal = _lit_portal(frame,self.x)
            if not portal and ((self.portal and (self.portal[1] >= 610 or self.portal[1] < 120))
                               or (not self.portal and self.y < 120)):
                portal = _in_doorway_threshold(frame)
                in_doorway = portal is not None
        if not portal:
            self.reason = '近门不再可见'
            return None
        cx, cy, width = portal
        same_threshold = bool(self.portal and 610 <= self.portal[1] < 900 and cy >= 610)
        limit = 260 if turning else (220 if (in_doorway or same_threshold) else 150)
        if self.compensate and self.kind and abs(cx-self.x) > limit:
            if (self.close_approach and ((not self.portal and self.y < 120)
                                         or (self.portal and (self.portal[1] < 165 or self.portal[1] >= 900)))):
                fallback = _in_doorway_threshold(frame)
                if fallback is not None and abs(fallback[0] - self.x) <= (260 if turning else 220):
                    portal = fallback
                    cx, cy, width = portal
                    in_doorway = True
            if abs(cx - self.x) > (260 if turning else (220 if in_doorway else limit)):
                self.reason = '光幕偏离原锁定门'
                return None
        if self.compensate and not self.kind:
            self.reason = '没有原门锁定'
            return None
        self.kind = self.kind or '战斗门'
        self.portal = portal
        self.close_approach = True
        self.x, self.y = cx, cy
        self.reason = ''
        return self._portal_direction()
