"""向已确认的 Windows 游戏客户区派发前台输入。"""
from contextlib import nullcontext
from dataclasses import dataclass
import os
from pathlib import Path
import threading
import time

import psutil
import pywintypes
import win32api
import win32gui
import win32process
import win32security
from ok.device.capture_methods.windows_graphics import WindowsGraphicsCaptureMethod
from ok.device.interaction_methods.pynput import PynputInteraction

from src.config import GAME_CLASS, GAME_EXE
from src.daily_flow.camera_turn import hotel_turn_delta
from src.daily_flow.window_retry import INTERRUPTIONS, blocked, hard_stop
from src.daily_flow.journal import LEGACY_ESTATE_PENDING_PATH as LOCK
from src.resolution import client_point, supported_size, unsupported_reason


# 失焦时检测到的按键或鼠标常量（保留兼容导出；当前 check() 不再因失焦时按键而硬停）。
MANUAL_KEYS = (1, 2, 4, 17, 18, 27, 91, 92)


class _PostDevice:
    """把 ok-script PostMessageInteraction 包装成 pynput 风格的 press/release 设备（战斗无需移动物理光标）。"""

    def __init__(self, post, is_mouse=False, get_pos=None, lock=None):
        self._post = post
        self._is_mouse = is_mouse
        self._get_pos = get_pos
        self._lock = lock

    def _activate(self):
        # 实机验证 SilverPalace (UnrealWindow) 在失焦后台必须先收到 WM_ACTIVATE(WA_ACTIVE) 才会处理后续输入。
        try:
            self._post.try_activate(force=True)
        except Exception:
            pass

    def press(self, code):
        with (self._lock if self._lock is not None else nullcontext()):
            self._activate()
            if self._is_mouse:
                x, y = self._get_pos() if self._get_pos is not None else (-1, -1)
                self._post.mouse_down(x, y, key=code)
            else:
                self._post.send_key_down(code, activate=False)

    def release(self, code):
        with (self._lock if self._lock is not None else nullcontext()):
            self._activate()
            if self._is_mouse:
                self._post.mouse_up(key=code)
            else:
                self._post.send_key_up(code)


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int
    started: float
    path: str
    title: str
    cls: str
    size: tuple

    @classmethod
    def identify(cls, hwnd):
        if not hwnd or not win32gui.IsWindow(hwnd) or not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
            raise RuntimeError('所选窗口已关闭、隐藏或最小化。')
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        title = win32gui.GetWindowText(hwnd)
        if pid == os.getpid() or not title or title.startswith('ok-sp 独立地产验收 '):
            raise RuntimeError('目标不是可绑定的游戏窗口。')
        process = psutil.Process(pid)
        size = win32gui.GetClientRect(hwnd)[2:]
        if not size[1] or abs(size[0] / size[1] - 16/9) > .015:
            raise RuntimeError('地产自动操作需要完整的 16:9 客户区。')
        return cls(hwnd, pid, process.create_time(), process.exe(), title, win32gui.GetClassName(hwnd), size)


_selected = None
_startup_target = None
_CANCELLED = object()


def approve_start(target):
    # 只由普通 GUI 的一次成功启动授权，独立诊断和 CLI 不走这里。
    global _selected, _startup_target
    _selected = None
    _startup_target = target


def _check_startup_target(target):
    global _startup_target
    approved = _startup_target
    if approved is None:
        return
    message = '启动后游戏客户端已变化，已停止任务。请重新点击开始。'
    if approved is _CANCELLED:
        raise hard_stop(message)
    if (target.hwnd, target.pid, target.started, os.path.normcase(target.path)) != (
            approved.hwnd, approved.pid, approved.started, os.path.normcase(approved.path)):
        # OK 此时已把待启动任务移入执行队列，拒绝后续任务复用这次授权。
        from ok import og
        _startup_target = _CANCELLED
        for task in tuple(getattr(og.executor, 'onetime_task_queue', ())):
            task.disable()
        raise hard_stop(message)


def integrity(pid):
    """只查 Windows 令牌完整性级别。PROCESS_QUERY_LIMITED_INFORMATION 和 TOKEN_QUERY。"""
    proc = win32api.OpenProcess(0x1000, False, pid)
    try:
        token = win32security.OpenProcessToken(proc, 8)
        try:
            sid = win32security.GetTokenInformation(token, win32security.TokenIntegrityLevel)[0]
            return sid.GetSubAuthority(sid.GetSubAuthorityCount() - 1)
        finally:
            token.Close()
    finally:
        proc.Close()


def bind(hwnd, title, path, pid):
    global _selected
    _selected = None
    target = Window.identify(hwnd)
    if ((target.title, target.path, target.pid) != (title, path, pid)
            or target.cls != GAME_CLASS or target.title.strip() != 'SilverPalace'
            or Path(target.path).name.casefold() != GAME_EXE.casefold()):
        raise RuntimeError('游戏窗口身份不匹配，请重试连接。')
    _selected = target


def refresh_binding(capture):
    """只在新任务开始时跟随 OK 已重连的窗口；首次可在 WGC 就绪后懒绑定。"""
    global _selected, _startup_target
    from ok.util import win32_window
    from src.config import game_window
    hwnd, title, _, path = game_window(win32_window.find_all_visible_windows(), win32gui.GetClassName)
    if _selected is not None and os.path.normcase(path) != os.path.normcase(_selected.path):
        raise RuntimeError('游戏安装路径已改变，请重新打开助手确认绑定')
    if capture.hwnd_window.hwnd != hwnd or getattr(capture, 'capture_hwnd', 0) not in (0, hwnd):
        raise RuntimeError('WGC 正在重连游戏窗口，请等画面稳定后重新运行任务')
    target = Window.identify(hwnd)
    _check_startup_target(target)
    if _selected is None:
        if (target.title != title or target.title.strip() != 'SilverPalace'
                or target.cls != GAME_CLASS or target.pid <= 0
                or os.path.normcase(target.path) != os.path.normcase(path)
                or Path(target.path).name.casefold() != GAME_EXE.casefold()
                or target.pid != win32process.GetWindowThreadProcessId(hwnd)[1]):
            raise RuntimeError('窗口身份不匹配，未绑定游戏，未发送输入。')
        _selected = target
        _startup_target = None
        return
    if (target.title != title or target.cls != GAME_CLASS or target.pid <= 0
            or os.path.normcase(target.path) != os.path.normcase(path)
            or target.pid != win32process.GetWindowThreadProcessId(hwnd)[1]):
        raise RuntimeError('窗口身份已变化，未发送输入')
    _selected = target


def window_ready():
    """只读检查绑定窗口能否继续输入；不切前台、不发送输入。返回未就绪原因或 None。"""
    if _selected is None:
        raise RuntimeError('游戏未绑定，未发送输入')
    if win32api.GetAsyncKeyState(0x79) & 0x8000:  # F10
        raise hard_stop('按下 F10，停止本次前台操作')
    try:
        target = Window.identify(_selected.hwnd)
    except RuntimeError as error:
        return str(error)  # 最小化或暂时不可见
    if target != _selected:
        raise RuntimeError('窗口、进程或客户区发生变化，已停止输入。')
    if win32gui.GetForegroundWindow() != _selected.hwnd:
        return '游戏窗口不在前台'
    point = INTERRUPTIONS.blocked_point
    if point is not None:
        pos = win32gui.ClientToScreen(_selected.hwnd, point)
        if win32gui.WindowFromPoint(pos) != _selected.hwnd:
            return '目标位置仍被其他窗口遮挡'
    return None


class LiveInput(PynputInteraction):
    size = (1920, 1080)
    is_background = False
    _no_steal_focus = False
    _post = None
    _post_lock = None

    def __init__(self, capture, *, refresh=False, allow_pending=False, no_steal_focus=False, background=False):
        if _selected is None and not refresh:
            raise RuntimeError('游戏尚未绑定，未发送输入。请打开游戏窗口后重新运行任务，助手会自动识别并绑定。')
        if not allow_pending and LOCK.exists():
            raise RuntimeError('上次领取结果未核实，已阻止重复操作。请先人工核账，见 README。')
        if not isinstance(capture, WindowsGraphicsCaptureMethod):
            raise RuntimeError('实机任务要求 WGC 截图，游戏窗口可能尚未连接成功，未发送输入。请确认游戏窗口可见且未最小化，然后重新运行任务。')
        if refresh:
            refresh_binding(capture)
        self.identity = _selected
        self.target = _selected.hwnd
        self.size = _selected.size
        self.is_background = bool(background)
        self._no_steal_focus = bool(no_steal_focus)
        self._post = None
        self._post_lock = threading.RLock()
        reason = unsupported_reason(self.size)
        if reason:
            raise RuntimeError(f'{reason}。未发送输入，也未改变分辨率。')
        self._training_scrolled = False
        self.pending = None
        self.check_window(capture.hwnd_window)
        try:
            if integrity(self.identity.pid) > integrity(os.getpid()):
                raise RuntimeError('游戏权限高于助手，未发送输入。请退出助手后以管理员身份运行。')
        except pywintypes.error as error:
            if error.winerror == 87:
                raise RuntimeError('游戏已重启，请等窗口重新连接后再启动任务') from error
            raise
        window = capture.hwnd_window
        try:
            super().__init__(capture, window, keep_on_top=False)
            self.point = None
            self._click_tol = 0
            if self.is_background:
                from ok.device.interaction_methods.post_message import PostMessageInteraction
                self._post = PostMessageInteraction(capture, window)
                self._post.mouse_pos = (self.size[0] // 2, self.size[1] // 2)
                self._post.bg_mouse_pos = (self.size[0] // 2, self.size[1] // 2)
            elif refresh and not self._no_steal_focus:
                self._wait_initial_foreground()
            self.check()
        except BaseException:
            # 构造未成功时，调用方拿不到实例来撤销注册。
            monitors = getattr(window, 'visible_monitors', ())
            if self._post is not None and self._post in monitors:
                monitors.remove(self._post)
            if self in monitors:
                monitors.remove(self)
            raise

    def on_destroy(self):
        monitors = getattr(self.hwnd_window, 'visible_monitors', ())
        if self._post is not None and self._post in monitors:
            monitors.remove(self._post)
        if self in monitors:
            monitors.remove(self)

    def _bg_lock(self):
        return self._post_lock if self._post_lock is not None else nullcontext()

    def _bg_pos(self):
        if self.point is not None:
            return tuple(self.point)
        return (self.size[0] // 2, self.size[1] // 2)

    def _key_controller(self, key):
        if self.is_background and self._post is not None:
            from ok.device.interaction_methods.keys import is_mouse_button
            k = str(key).lower()
            is_mouse = k in ('left', 'right', 'middle') or is_mouse_button(key)
            if is_mouse and not is_mouse_button(key):
                return _PostDevice(self._post, is_mouse=True, get_pos=self._bg_pos, lock=self._post_lock), k
            return _PostDevice(self._post, is_mouse=False, lock=self._post_lock), str(key)
        return super()._key_controller(key)

    def send_key(self, key, down_time=0.01):
        if self.is_background and self._post is not None:
            self.check()
            with self._bg_lock():
                try:
                    self._post.try_activate(force=True)
                except Exception:
                    pass
                self._post.send_key(key, down_time=down_time)
            return
        super().send_key(key, down_time=down_time)

    def send_key_down(self, key):
        if self.is_background and self._post is not None:
            self.check()
            with self._bg_lock():
                try:
                    self._post.try_activate(force=True)
                except Exception:
                    pass
                self._post.send_key_down(key, activate=False)
            return
        super().send_key_down(key)

    def send_key_up(self, key):
        if self.is_background and self._post is not None:
            with self._bg_lock():
                try:
                    self._post.try_activate(force=True)
                except Exception:
                    pass
                self._post.send_key_up(key)
            return
        super().send_key_up(key)

    def move(self, x, y):
        if self.is_background and self._post is not None:
            self.check()
            with self._bg_lock():
                self._post.move(int(x), int(y))
                self.point = (int(x), int(y))
            return
        super().move(x, y)

    def click(self, x=-1, y=-1, move_back=False, name=None, down_time=0.01, move=False, key="left"):
        if self.is_background and self._post is not None:
            self.check()
            with self._bg_lock():
                if x == -1 or y == -1:
                    x, y = self._bg_pos()
                try:
                    self._post.try_activate(force=True)
                except Exception:
                    pass
                # Slate UI 按钮需临时把系统光标移到客户区目标点发送 PostMessage，结束后立刻还原原光标位置；
                # 若目标屏幕坐标正被其他窗口遮挡，则跳过物理移鼠避免点在遮挡窗口上，仅发纯 PostMessage。
                saved = None
                try:
                    screen_pt = win32gui.ClientToScreen(self.target, (int(x), int(y)))
                    if win32gui.WindowFromPoint(screen_pt) == self.target:
                        saved = win32api.GetCursorPos()
                        win32api.SetCursorPos(screen_pt)
                        time.sleep(0.025)
                except Exception:
                    saved = None
                try:
                    self._post.click(int(x), int(y), move_back=False, name=name, down_time=down_time, move=True, key=key)
                finally:
                    if saved is not None:
                        try:
                            time.sleep(0.015)
                            win32api.SetCursorPos(saved)
                        except Exception:
                            pass
            return
        super().click(x=x, y=y, move_back=move_back, name=name, down_time=down_time, move=move, key=key)

    def mouse_down(self, x=-1, y=-1, name=None, key="left"):
        if self.is_background and self._post is not None:
            self.check()
            with self._bg_lock():
                if x == -1 or y == -1:
                    x, y = self._bg_pos()
                try:
                    self._post.try_activate(force=True)
                except Exception:
                    pass
                self._post.mouse_down(int(x), int(y), name=name, key=key)
            return
        super().mouse_down(x=x, y=y, name=name, key=key)

    def mouse_up(self, key="left"):
        if self.is_background and self._post is not None:
            with self._bg_lock():
                try:
                    self._post.try_activate(force=True)
                except Exception:
                    pass
                self._post.mouse_up(key=key)
            return
        super().mouse_up(key=key)

    def scroll(self, x, y, scroll_amount):
        if self.is_background and self._post is not None:
            self.check()
            with self._bg_lock():
                self._post.scroll(int(x), int(y), scroll_amount)
            return
        super().scroll(x, y, scroll_amount)

    def _wait_initial_foreground(self):
        # 只有新任务的首次绑定允许请求一次前台（除非 no_steal_focus / background）。
        if self.is_background or self._no_steal_focus:
            return
        import ctypes
        from contextlib import ExitStack
        self._check_binding()
        deadline = time.monotonic() + 5.0
        foreground = win32gui.GetForegroundWindow()
        if foreground != self.target:
            try:
                win32gui.SetForegroundWindow(self.target)
            except pywintypes.error as exc:
                # AttachThreadInput 回退尝试一次（与 src.windows.focus_game 一致）。
                current = ctypes.windll.kernel32.GetCurrentThreadId()
                attach = ctypes.windll.user32.AttachThreadInput
                targets = {win32process.GetWindowThreadProcessId(window)[0]
                           for window in (self.target, foreground) if window}
                try:
                    with ExitStack() as cleanup:
                        for thread in targets - {current}:
                            if attach(current, thread, True):
                                cleanup.callback(attach, current, thread, False)
                        win32gui.BringWindowToTop(self.target)
                        win32gui.SetForegroundWindow(self.target)
                except pywintypes.error:
                    if win32gui.GetForegroundWindow() != self.target:
                        raise RuntimeError('Windows 未允许切到前台。请从助手窗口手动启动任务。') from exc
        since = None
        while True:
            self._check_binding()
            now = time.monotonic()
            if now >= deadline:
                raise RuntimeError('等待游戏窗口切换到前台超时，未发送输入。')
            if win32gui.GetForegroundWindow() != self.target:
                since = None
            elif since is None:
                since = now
            elif now - since >= .1:
                return
            time.sleep(min(.025, deadline - now))

    def check_window(self, window):
        if (window.hwnd != self.target or (window.top_hwnd or window.hwnd) != self.target
                or window.top_offset_x or window.top_offset_y or Window.identify(self.target) != self.identity):
            raise RuntimeError('窗口、进程或客户区发生变化，已停止输入。')

    def _check_binding(self):
        if win32api.GetAsyncKeyState(0x79) & 0x8000:  # F10
            raise hard_stop('按下 F10，停止本次操作')
        self.check_window(self.hwnd_window)
        if getattr(self.capture, 'capture_hwnd', 0) not in (0, self.target):
            raise RuntimeError('WGC 截图目标已切换，停止本次操作')

    def _reclaim_foreground(self, *, timeout=0.8, force_top=False):
        """主动把绑定游戏窗口拉回前台；后台/不抢焦点模式与 F10 时拒绝抢占。"""
        self._check_binding()
        if self.is_background or self._no_steal_focus:
            return win32gui.GetForegroundWindow() == self.target
        if win32gui.GetForegroundWindow() == self.target and not force_top:
            return True
        set_fg = getattr(win32gui, 'SetForegroundWindow', None)
        bring_top = getattr(win32gui, 'BringWindowToTop', None)
        if set_fg is None:
            return False
        foreground = win32gui.GetForegroundWindow()
        try:
            if bring_top is not None:
                bring_top(self.target)
            set_fg(self.target)
        except pywintypes.error:
            pass
        if win32gui.GetForegroundWindow() != self.target:
            try:
                import ctypes
                from contextlib import ExitStack
                current = ctypes.windll.kernel32.GetCurrentThreadId()
                attach = ctypes.windll.user32.AttachThreadInput
                targets = {win32process.GetWindowThreadProcessId(window)[0]
                           for window in (self.target, foreground) if window}
                with ExitStack() as cleanup:
                    for thread in targets - {current}:
                        if attach(current, thread, True):
                            cleanup.callback(attach, current, thread, False)
                    if bring_top is not None:
                        bring_top(self.target)
                    set_fg(self.target)
                    set_active = getattr(win32gui, 'SetActiveWindow', None)
                    if callable(set_active):
                        try:
                            set_active(self.target)
                        except Exception:
                            pass
            except Exception:
                pass
        monotonic = getattr(time, 'monotonic', None)
        if monotonic is None:
            return win32gui.GetForegroundWindow() == self.target
        deadline = monotonic() + timeout
        while True:
            self._check_binding()
            if win32gui.GetForegroundWindow() == self.target:
                return True
            if monotonic() >= deadline:
                return False
            time.sleep(min(.025, max(0.0, deadline - monotonic())))

    def check(self):
        self._check_binding()
        if self.is_background:
            return
        if win32gui.GetForegroundWindow() != self.target:
            if not self._no_steal_focus and self._reclaim_foreground():
                return
            # 失焦（或不抢焦点模式）一律视为可恢复等待，不再硬停。
            raise blocked('游戏窗口不在前台，等待恢复。')

    def _wait_ready(self, guard=None, *, need_foreground=True, idle_seconds=0.0):
        """等待窗口回到前台（且目标未遮挡）及手动按键松开；仅 F10 / guard / 窗口绑定变化才停止。"""
        idle_since = None
        while True:
            self._check_binding()
            if guard is not None:
                guard()
            if self.is_background:
                return True
            if need_foreground and win32gui.GetForegroundWindow() != self.target:
                idle_since = None
                time.sleep(.05)
                continue
            if self._any_input_held():
                idle_since = None
                time.sleep(.05)
                continue
            now = time.monotonic()
            if idle_seconds <= 0:
                return True
            if idle_since is None:
                idle_since = now
            elif now - idle_since >= idle_seconds:
                return True
            time.sleep(min(.05, max(.01, idle_seconds - (now - idle_since))))

    def clickable(self):
        self.check()
        if self.is_background:
            return True
        if self._any_input_held():
            self._wait_keys_clear()
        if self.point is not None:
            target_screen = win32gui.ClientToScreen(self.target, self.point)
            get_abs = getattr(self.capture, 'get_abs_cords', None)
            if get_abs is not None and tuple(get_abs(*self.point)) != target_screen:
                raise RuntimeError('坐标不一致')
            if win32gui.WindowFromPoint(target_screen) != self.target:
                if (self._no_steal_focus
                        or not self._reclaim_foreground(force_top=True)
                        or win32gui.WindowFromPoint(target_screen) != self.target):
                    raise blocked('目标被遮挡，停止点击。', self.point)
            get_pos = getattr(win32gui, 'GetCursorPos', None)
            if get_pos is not None:
                pos = get_pos()
                tol = getattr(self, '_click_tol', 0) or self._cursor_tol()
                if max(abs(pos[0] - target_screen[0]), abs(pos[1] - target_screen[1])) > tol:
                    # 自动归位光标，不再因为手抖或桌面震动硬停任务。先清 self.point 防止 PynputInteraction.move 递归调 clickable。
                    pt = self.point
                    self.point = None
                    try:
                        self.move(*pt)
                    finally:
                        self.point = pt
                    pos = get_pos()
                if win32gui.WindowFromPoint(pos) != self.target:
                    if (self._no_steal_focus
                            or not self._reclaim_foreground(force_top=True)
                            or win32gui.WindowFromPoint(pos) != self.target):
                        raise blocked('目标被遮挡，停止点击。', self.point)
        return True

    @staticmethod
    def _any_input_held():
        return any(win32api.GetAsyncKeyState(k) & 0x8000 for k in (1, 2, 4, 16, 17, 18, 27, 91, 92))

    def _wait_keys_clear(self, guard=None, *, retries=None, interval=.05):
        if self.is_background:
            self.check()
            return False
        max_retries = 200 if retries is None else retries
        waited = False
        for attempt in range(max_retries + 1):
            self.check()
            if waited and guard is not None:
                guard()
            if not self._any_input_held():
                return waited
            if attempt >= max_retries:
                raise blocked('检测到按键或鼠标持续按下，等待松开。')
            waited = True
            time.sleep(interval)

    def _cursor_tol(self) -> int:
        return max(8, round(8 * self.size[0] / 1920))

    def _target_screen(self, client):
        target_screen = win32gui.ClientToScreen(self.target, client)
        if tuple(self.capture.get_abs_cords(*client)) != target_screen:
            raise RuntimeError('坐标不一致')
        if win32gui.WindowFromPoint(target_screen) != self.target:
            if (self._no_steal_focus
                    or not self._reclaim_foreground(force_top=True)
                    or win32gui.WindowFromPoint(target_screen) != self.target):
                raise blocked('点击位置被遮挡，未点击。', client)
        return target_screen

    def _cursor_near(self, target_screen, tol):
        pos = win32gui.GetCursorPos()
        return (max(abs(pos[0] - target_screen[0]), abs(pos[1] - target_screen[1])) <= tol
                and win32gui.WindowFromPoint(pos) == self.target)

    def _settle_cursor(self, client, hover_wait, guard=None, *, max_attempts=None, retry_wait=.05):
        if self.is_background:
            w, h = self.size
            if not (0 <= client[0] < w and 0 <= client[1] < h):
                raise RuntimeError('目标超出实际客户区')
            target_screen = win32gui.ClientToScreen(self.target, client)
            get_abs = getattr(self.capture, 'get_abs_cords', None)
            if get_abs is not None and tuple(get_abs(*client)) != target_screen:
                raise RuntimeError('坐标不一致')
            self.point = client
            return True
        get_pos = getattr(win32gui, 'GetCursorPos', None)
        if get_pos is None:
            self.point = None
            self._wait_keys_clear(guard)
            self._target_screen(client)
            self.move(*client)
            self.point = client
            time.sleep(hover_wait)
            self.check()
            self._target_screen(client)
            return True
        tol = self._cursor_tol()
        limit = 100 if max_attempts is None else max_attempts
        for attempt in range(limit):
            self.point = None
            self._wait_keys_clear(guard)
            target_screen = self._target_screen(client)
            # 主动接管光标并落位到目标点；若悬停期间光标偏移则立即重新拉回。
            self.move(*client)
            self.point = client
            time.sleep(hover_wait)
            self.check()
            target_screen = self._target_screen(client)
            if self._cursor_near(target_screen, tol) and not self._any_input_held():
                if guard is not None:
                    guard()
                self.check()
                target_screen = self._target_screen(client)
                if not self._any_input_held() and self._cursor_near(target_screen, tol):
                    return True
            self.point = None
            if attempt < limit - 1:
                time.sleep(retry_wait)
                self._check_binding()
                if guard is not None:
                    guard()
        raise blocked('光标持续移动，等待稳定。', client)

    def send_reward_esc(self, guard):
        # New modules only; old send()/confirmed() behavior unchanged.
        self.point = None
        guard()
        self._wait_keys_clear(guard)
        self.send_key('esc', down_time=.06)

    def send_reward_point(self, action, point, guard):
        # Caller has validated a same-frame target and reserved its journal entry.
        reward_areas = {
            'training_tab': (547, 200, 775, 276),
            'settings_menu': (1519, 281, 1600, 359),
            'settings_settings': (1194, 31, 1256, 96),
            'settings_classic': (1544, 510, 1715, 587),
            'settings_fold': (1544, 510, 1715, 587),
            'settings_pick_simple': (1550, 680, 1715, 737),
            'settings_simple': (1793, 15, 1896, 111),
            'roam_entry': (501, 445, 619, 515), 'roam_tab': (279, 201, 484, 277),
            'roam_claim': (1470, 342, 1601, 781), 'footprint_claim': (291, 308, 365, 722),
            'pass_entry': (1395, 392, 1535, 516),
            'pass_tasks_tab': (850, 27, 931, 103), 'pass_track_tab': (760, 25, 836, 102),
            'pass_track_claim': (1314, 950, 1498, 1025), 'pass_tasks_claim': (1314, 950, 1498, 1025),
        }
        if action in reward_areas:
            l, t, r, b = reward_areas[action]
            if not (l <= point[0] < r and t <= point[1] < b):
                raise RuntimeError('日常目标超出允许区域')
        elif action not in {'events_entry', 'sign_entry', 'calendar_entry', 'mail_entry',
                            'signin_claim', 'mail_claim', 'reward_close_overlay',
                            'calendar_claim', 'mail_all'}:
            raise RuntimeError('不支持的日常输入')
        self.click_client(action, point, guard)

    def click_client(self, action, point, guard):
        x, y = point
        if not (0 <= x < 1920 and 0 <= y < 1080):
            raise RuntimeError('目标超出客户区')
        # guard 通过 point 判断是否已悬停。不得把上次的光标位置当作本次落位。
        self.point = None
        guard()
        self._wait_keys_clear(guard)
        w, h = self.size
        client = round(x*w/1920), round(y*h/1080)
        if not (0 <= client[0] < w and 0 <= client[1] < h):
            raise RuntimeError('目标超出实际客户区')
        hover_wait = .045 if action == 'activity_hand' and y in (780, 938, 965) else .09
        self._settle_cursor(client, hover_wait, guard)
        self._click_tol = self._cursor_tol()
        try:
            self.click(name=action, down_time=.06)
        finally:
            self._click_tol = 0

    def training_turn(self, direction, guard, *, divisor=1):
        step = {'left': -500, 'right': 500, 'left_small': -500, 'right_small': 500,
                'left_edge': -1500, 'right_edge': 1500,
                'left_far': -1500, 'right_far': 1500}.get(direction)
        if step is None or divisor not in (1, 2, 4, 8, 16) or not supported_size(self.size):
            raise RuntimeError('历练视角方向、步长或尺寸不明')
        return self._turn_relative(round(step/divisor), guard)

    def hotel_turn(self, direction, guard):
        return self._turn_relative(hotel_turn_delta(direction), guard)

    def _safe_interior_point(self, *, step_x=0, step_y=0):
        """在客户区内挑选未被置顶悬浮窗遮挡的相对转向起点（及落点）。"""
        w, h = self.size
        candidates = (
            (w // 2, h // 2),
            (w // 3, h // 2),
            ((w * 2) // 3, h // 2),
            (w // 2, h // 3),
            (w // 2, (h * 2) // 3),
            (w // 4, h // 2),
            ((w * 3) // 4, h // 2),
        )
        for cx, cy in candidates:
            if not (0 <= cx + step_x < w and 0 <= cy + step_y < h):
                continue
            dest = win32gui.ClientToScreen(self.target, (cx, cy))
            if win32gui.WindowFromPoint(dest) != self.target:
                continue
            if (step_x or step_y) and win32gui.WindowFromPoint((dest[0] + step_x, dest[1] + step_y)) != self.target:
                continue
            return (cx, cy), dest
        return None

    def hotel_turn_step(self, step, guard):
        """按相对步长分片平滑转动旅馆视角；每片<=60且间隔20ms落入引擎线性区，撞边先安全回位再续发。"""
        if type(step) is not int or step == 0 or abs(step) > 1600 or not supported_size(self.size):
            raise RuntimeError('旅馆视角步长或尺寸不明')
        import win32con
        w, h = self.size
        scaled = round(step * w / 1920)
        if scaled == 0:
            scaled = 1 if step > 0 else -1
        max_chunk = max(1, round(60 * w / 1920))
        sign = 1 if scaled > 0 else -1
        remaining = abs(scaled)
        chunks = []
        while remaining > 0:
            part = min(remaining, max_chunk)
            chunks.append(sign * part)
            remaining -= part
        self.point = None

        tol = self._cursor_tol()

        def near(first, second):
            return all(abs(x-y) <= tol for x, y in zip(first, second))

        def inspect_cursor(step_x=0):
            guard()
            self.clickable()
            pos = win32gui.GetCursorPos()
            x, y = win32gui.ScreenToClient(self.target, pos)
            if not (0 <= x < w and 0 <= y < h):
                safe = self._safe_interior_point(step_x=step_x)
                if safe is None:
                    if not self._no_steal_focus:
                        self._reclaim_foreground(force_top=True)
                    safe = self._safe_interior_point(step_x=step_x)
                if safe is None:
                    raise blocked('鼠标回中点被遮挡，等待恢复。', (w // 2, h // 2))
                (cx, cy), _ = safe
                self.move(cx, cy)
                time.sleep(.03)
                pos = win32gui.GetCursorPos()
                x, y = win32gui.ScreenToClient(self.target, pos)
                if not (0 <= x < w and 0 <= y < h):
                    return None, None
            if win32gui.WindowFromPoint(pos) != self.target:
                if not self._no_steal_focus:
                    self._reclaim_foreground(force_top=True)
                    time.sleep(.05)
                if win32gui.WindowFromPoint(pos) != self.target:
                    safe = self._safe_interior_point(step_x=step_x)
                    if safe is not None:
                        (cx, cy), _ = safe
                        self.move(cx, cy)
                        time.sleep(.03)
                        pos = win32gui.GetCursorPos()
                        x, y = win32gui.ScreenToClient(self.target, pos)
                if win32gui.WindowFromPoint(pos) != self.target:
                    raise blocked('鼠标所在位置被其他窗口遮挡，等待恢复。')
            return pos, x

        def stable_cursor(step_x=0):
            for _ in range(30):
                pos, x = inspect_cursor(step_x=step_x)
                if pos is None:
                    time.sleep(.05)
                    continue
                if 0 <= x + step_x < w:
                    return pos, x
                return pos, x
            raise blocked('鼠标持续移动，等待稳定后调整视角。')

        for i, chunk in enumerate(chunks):
            pos, x = stable_cursor(chunk)
            if not 0 <= x + chunk < w:
                launch = (w // 4 if chunk > 0 else (w * 3) // 4, h // 2)
                dest = win32gui.ClientToScreen(self.target, launch)
                if (self.capture.hwnd_window is not self.hwnd_window
                        or tuple(self.capture.get_abs_cords(*launch)) != dest):
                    raise RuntimeError('鼠标回中坐标核对失败，未调整视角')
                if win32gui.WindowFromPoint(dest) != self.target:
                    if not self._no_steal_focus:
                        self._reclaim_foreground(force_top=True)
                    if win32gui.WindowFromPoint(dest) != self.target:
                        safe = self._safe_interior_point(step_x=chunk)
                        if safe is None:
                            raise RuntimeError('回中点被其他窗口遮挡，未调整视角')
                        launch, dest = safe
                moved = False
                for attempt in range(2):
                    self.move(*launch)
                    pos, x = inspect_cursor(chunk)
                    if near(pos, dest) or 0 <= x + chunk < w:
                        moved = True
                        break
                    if attempt == 0:
                        time.sleep(.03)
                if not moved:
                    raise RuntimeError('鼠标回中未确认，未继续调整视角')

            actual, actual_x = stable_cursor(chunk)
            if not 0 <= actual_x + chunk < w:
                return 'edge_retry'
            if win32gui.WindowFromPoint((actual[0] + chunk, actual[1])) != self.target:
                if not self._no_steal_focus:
                    self._reclaim_foreground(force_top=True)
                    time.sleep(.05)
                if win32gui.WindowFromPoint((actual[0] + chunk, actual[1])) != self.target:
                    safe = self._safe_interior_point(step_x=chunk)
                    if safe is not None:
                        (cx, cy), _ = safe
                        self.move(cx, cy)
                        time.sleep(.03)
                        actual, actual_x = inspect_cursor(chunk)
                if actual is None or not 0 <= actual_x + chunk < w:
                    return 'edge_retry'
                if win32gui.WindowFromPoint((actual[0] + chunk, actual[1])) != self.target:
                    raise blocked('转向落点被其他窗口遮挡，等待恢复。')
            win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, chunk, 0, 0, 0)
            guard()
            if i + 1 < len(chunks):
                time.sleep(.016)
        return 'turned'

    def hotel_steer(self, step, guard):
        """按住 W 走门期间的轻量单次水平纠偏（<=60），无 sleep 阻塞。"""
        if type(step) is not int or step == 0 or abs(step) > 60 or not supported_size(self.size):
            raise RuntimeError('旅馆行进微调步长或尺寸不明')
        return self.hotel_turn_step(step, guard)

    def hotel_pitch(self, dy, guard):
        """旅馆扫视未见门标时的有界俯仰调整（|dy| <= 600，按 1080p 缩放分块）。"""
        if type(dy) is not int or dy == 0 or abs(dy) > 600 or not supported_size(self.size):
            raise RuntimeError('旅馆俯仰步长或尺寸不明')
        import win32con
        w, h = self.size
        scaled = round(dy * h / 1080)
        if scaled == 0:
            scaled = 1 if dy > 0 else -1
        max_chunk = max(1, round(60 * h / 1080))
        sign = 1 if scaled > 0 else -1
        remaining = abs(scaled)
        chunks = []
        while remaining > 0:
            part = min(remaining, max_chunk)
            chunks.append(sign * part)
            remaining -= part
        self.point = None

        tol = self._cursor_tol()

        def near(first, second):
            return all(abs(a - b) <= tol for a, b in zip(first, second))

        def inspect_cursor(step_y=0):
            guard()
            self.clickable()
            pos = win32gui.GetCursorPos()
            x, y = win32gui.ScreenToClient(self.target, pos)
            if not (0 <= x < w and 0 <= y < h):
                safe = self._safe_interior_point(step_y=step_y)
                if safe is None:
                    if not self._no_steal_focus:
                        self._reclaim_foreground(force_top=True)
                    safe = self._safe_interior_point(step_y=step_y)
                if safe is None:
                    raise blocked('鼠标回中点被遮挡，等待恢复。', (w // 2, h // 2))
                (cx, cy), _ = safe
                self.move(cx, cy)
                time.sleep(.03)
                pos = win32gui.GetCursorPos()
                x, y = win32gui.ScreenToClient(self.target, pos)
                if not (0 <= x < w and 0 <= y < h):
                    return None, None
            if win32gui.WindowFromPoint(pos) != self.target:
                if not self._no_steal_focus:
                    self._reclaim_foreground(force_top=True)
                    time.sleep(.05)
                if win32gui.WindowFromPoint(pos) != self.target:
                    safe = self._safe_interior_point(step_y=step_y)
                    if safe is not None:
                        (cx, cy), _ = safe
                        self.move(cx, cy)
                        time.sleep(.03)
                        pos = win32gui.GetCursorPos()
                        x, y = win32gui.ScreenToClient(self.target, pos)
                if win32gui.WindowFromPoint(pos) != self.target:
                    raise blocked('鼠标所在位置被其他窗口遮挡，等待恢复。')
            return pos, y

        def stable_cursor(step_y=0):
            for _ in range(30):
                pos, y = inspect_cursor(step_y=step_y)
                if pos is None:
                    time.sleep(.05)
                    continue
                return pos, y
            raise blocked('鼠标持续移动，等待稳定后调整俯仰。')

        for i, chunk in enumerate(chunks):
            pos, y = stable_cursor(chunk)
            if not 0 <= y + chunk < h:
                launch = (w // 2, (h * 3) // 4 if chunk < 0 else h // 4)
                dest = win32gui.ClientToScreen(self.target, launch)
                if (self.capture.hwnd_window is not self.hwnd_window
                        or tuple(self.capture.get_abs_cords(*launch)) != dest):
                    raise RuntimeError('鼠标回中坐标核对失败，未调整俯仰')
                if win32gui.WindowFromPoint(dest) != self.target:
                    if not self._no_steal_focus:
                        self._reclaim_foreground(force_top=True)
                    if win32gui.WindowFromPoint(dest) != self.target:
                        safe = self._safe_interior_point(step_y=chunk)
                        if safe is None:
                            raise RuntimeError('回中点被其他窗口遮挡，未调整俯仰')
                        launch, dest = safe
                moved = False
                for attempt in range(2):
                    self.move(*launch)
                    pos, y = inspect_cursor(chunk)
                    if near(pos, dest) or 0 <= y + chunk < h:
                        moved = True
                        break
                    if attempt == 0:
                        time.sleep(.03)
                if not moved:
                    raise RuntimeError('鼠标回中未确认，未继续调整俯仰')

            actual, actual_y = stable_cursor(chunk)
            if not 0 <= actual_y + chunk < h:
                return 'edge_retry'
            if win32gui.WindowFromPoint((actual[0], actual[1] + chunk)) != self.target:
                if not self._no_steal_focus:
                    self._reclaim_foreground(force_top=True)
                    time.sleep(.05)
                if win32gui.WindowFromPoint((actual[0], actual[1] + chunk)) != self.target:
                    safe = self._safe_interior_point(step_y=chunk)
                    if safe is not None:
                        (cx, cy), _ = safe
                        self.move(cx, cy)
                        time.sleep(.03)
                        actual, actual_y = inspect_cursor(chunk)
                if actual is None or not 0 <= actual_y + chunk < h:
                    return 'edge_retry'
                if win32gui.WindowFromPoint((actual[0], actual[1] + chunk)) != self.target:
                    raise blocked('俯仰落点被其他窗口遮挡，等待恢复。')
            win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, 0, chunk, 0, 0)
            guard()
            if i + 1 < len(chunks):
                time.sleep(.016)
        return 'pitched'

    def _turn_relative(self, step, guard):
        if not supported_size(self.size):
            raise RuntimeError('视角调整尺寸不明')
        w, h = self.size
        step = round(step*w/1920)
        self.point = None

        tol = self._cursor_tol()

        def near(first, second):
            return all(abs(x-y) <= tol for x, y in zip(first, second))

        def inspect_cursor():
            guard()
            self._wait_keys_clear(guard)
            pos = win32gui.GetCursorPos()
            x, y = win32gui.ScreenToClient(self.target, pos)
            if not (0 <= x < w and 0 <= y < h):
                return None, None
            if win32gui.WindowFromPoint(pos) != self.target:
                if not self._no_steal_focus:
                    self._reclaim_foreground(force_top=True)
                    time.sleep(.05)
                if win32gui.WindowFromPoint(pos) != self.target:
                    safe = self._safe_interior_point(step_x=step) or self._safe_interior_point()
                    if safe is not None:
                        (cx, cy), _ = safe
                        self.move(cx, cy)
                        time.sleep(.03)
                        pos = win32gui.GetCursorPos()
                        x, y = win32gui.ScreenToClient(self.target, pos)
                if win32gui.WindowFromPoint(pos) != self.target:
                    raise blocked('鼠标所在位置被其他窗口遮挡，等待恢复。')
            return pos, x

        def center_cursor():
            safe = self._safe_interior_point(step_x=step) or self._safe_interior_point()
            if safe is None:
                if not self._no_steal_focus:
                    self._reclaim_foreground(force_top=True)
                safe = self._safe_interior_point(step_x=step) or self._safe_interior_point()
            if safe is None:
                raise blocked('鼠标回中坐标核对失败或被遮挡，等待恢复。', (w // 2, h // 2))
            launch, dest = safe
            if (self.capture.hwnd_window is not self.hwnd_window
                    or tuple(self.capture.get_abs_cords(*launch)) != dest):
                raise blocked('鼠标回中坐标核对失败或被遮挡，等待恢复。', launch)
            self.move(*launch)
            time.sleep(.05)
            return dest

        pos = x = None
        for _ in range(30):
            pos, x = inspect_cursor()
            if pos is not None:
                break
            dest = center_cursor()
            pos, x = inspect_cursor()
            if pos is not None:
                break
            pos = None
            time.sleep(.05)
            guard()
        if pos is None:
            raise blocked('鼠标不在游戏客户区，等待归位后调整视角。')
        if not 0 <= x+step < w:
            # A large turn cannot start at the midpoint of a 1920-wide window.
            # Reposition to the midpoint of the feasible interval, then requote
            # the visual target on the next frame before issuing any turn.
            launch = ((w - step) // 2 if abs(step) >= w // 2 else w // 2, h // 2)
            dest = win32gui.ClientToScreen(self.target, launch)
            if (self.capture.hwnd_window is not self.hwnd_window
                    or tuple(self.capture.get_abs_cords(*launch)) != dest):
                raise RuntimeError('鼠标回中坐标核对失败，未调整视角')
            if win32gui.WindowFromPoint(dest) != self.target:
                if not self._no_steal_focus:
                    self._reclaim_foreground(force_top=True)
                if win32gui.WindowFromPoint(dest) != self.target:
                    raise RuntimeError('鼠标回中点被遮挡，未调整视角')
            settled = False
            for attempt in range(5):
                self.move(*launch)
                actual, _ = inspect_cursor()
                if actual is not None and near(actual, dest):
                    settled = True
                    break
                if attempt < 4:
                    time.sleep(.05)
                    guard()
            if not settled:
                raise RuntimeError('鼠标回中未确认，未继续调整视角')
            return 'recentered'

        import win32con
        actual, actual_x = inspect_cursor()
        if actual is None:
            center_cursor()
            actual, actual_x = inspect_cursor()
        if actual is None:
            raise blocked('鼠标不在游戏客户区，等待归位后调整视角。')
        if not 0 <= actual_x+step < w:
            # 轻微漂移让落点跨出窗口；不发输入，回到上层重读方向后再处理边缘。
            return 'edge_retry'
        if win32gui.WindowFromPoint((actual[0]+step, actual[1])) != self.target:
            if not self._no_steal_focus:
                self._reclaim_foreground(force_top=True)
            if win32gui.WindowFromPoint((actual[0]+step, actual[1])) != self.target:
                safe = self._safe_interior_point(step_x=step)
                if safe is not None:
                    (cx, cy), _ = safe
                    self.move(cx, cy)
                    time.sleep(.03)
                    actual, actual_x = inspect_cursor()
            if actual is None or not 0 <= actual_x + step < w:
                return 'edge_retry'
            if win32gui.WindowFromPoint((actual[0]+step, actual[1])) != self.target:
                raise RuntimeError('转向落点被其他窗口遮挡，未调整视角')
        win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, step, 0, 0, 0)
        guard()
        return 'turned'

    def training_scroll(self, point, guard):
        """仅下翻一次潜质探索列表。调用方重新识别卡片，本操作不点选。"""
        if self._training_scrolled:
            raise RuntimeError('本次已下翻历练列表，不重复滚动')
        if (not supported_size(self.size) or not isinstance(point, tuple) or len(point) != 2
                or not all(type(n) is int for n in point)
                or not (1120 <= point[0] < 1190 and 650 <= point[1] < 690)):
            raise RuntimeError('历练滚动位置超出已确认区域')
        self._scroll_once(point, guard, training=True)

    def hotel_scroll(self, guard, ticks, still_list):
        """城中大事左栏。每格检查标题和光标，整组后由任务重读目录。"""
        if type(ticks) is not int or not 1 <= ticks <= 3 or not callable(still_list):
            raise RuntimeError('旅馆滚动范围或目录复核无效')
        return self._scroll_once((190,740), guard, ticks=ticks, still_list=still_list)

    def _scroll_once(self, point, guard, *, training=False, ticks=1, still_list=None):
        point = client_point(point, self.size)
        tol = self._cursor_tol()

        def check_binding():
            target_screen = win32gui.ClientToScreen(self.target, point)
            if (self.capture.hwnd_window is not self.hwnd_window
                    or tuple(self.capture.get_abs_cords(*point)) != target_screen):
                raise RuntimeError('滚动窗口、坐标或遮挡状态变化')
            if win32gui.WindowFromPoint(target_screen) != self.target:
                if not self._no_steal_focus:
                    self._reclaim_foreground(force_top=True)
                if win32gui.WindowFromPoint(target_screen) != self.target:
                    raise RuntimeError('滚动窗口、坐标或遮挡状态变化')
            return target_screen

        self.point = None
        guard()
        check_binding()
        try:
            for i in range(ticks):
                if i == 0:
                    self._settle_cursor(point, .09)
                else:
                    time.sleep(.045)
                for _ in range(6):
                    if still_list and not still_list():
                        return i
                    guard()
                    waited = self._wait_keys_clear(guard)
                    target_screen = check_binding()
                    rehomed = False
                    if not self._cursor_near(target_screen, tol):
                        self._settle_cursor(point, .045, guard)
                        rehomed = True
                    if waited or rehomed:
                        continue
                    break
                else:
                    self._settle_cursor(point, .045, guard)
                if training:
                    self._training_scrolled = True
                self.point = point
                self._click_tol = tol
                try:
                    self.scroll(*point, -1)
                finally:
                    self._click_tol = 0
            return ticks
        finally:
            self._click_tol = 0
            self.point = None

    def hotel_reverse_step(self, guard):
        LiveInput._guarded_activity_keys(self, ('s',), .12, guard, None)

    def activity_keys(self, keys, seconds, guard, release_when=None):
        if keys == ('space',):
            allowed = seconds in (.07, .95) or (seconds == 1.1 and release_when is not None)
        elif keys in (('f',), ('1',), ('2',), ('3',)):
            allowed = seconds == .06 and release_when is None
        elif keys in (('a',), ('d',)):
            allowed = (seconds == .12 and release_when is None) or (
                callable(release_when) and 0 < seconds <= 2.5
            )
        elif keys in (('w',), ('w', 'a'), ('w', 'd')) and release_when is not None:
            allowed = callable(release_when) and 0 < seconds <= 6.
        else:
            allowed = keys in (('w',), ('w', 'a'), ('w', 'd'), ('w', 'shift')) and 0 < seconds <= .12
        if not allowed:
            raise RuntimeError('不支持的操作')
        LiveInput._guarded_activity_keys(self, keys, seconds, guard, release_when)

    def _guarded_activity_keys(self, keys, seconds, guard, release_when):
        self.point = None
        guard()
        self._wait_keys_clear(guard)
        manual = (32, 65, 68, 70, 87, 83) if keys == ('s',) else (32, 65, 68, 70, 87)
        if keys in (('1',), ('2',), ('3',), ('f',)):
            manual += (49, 50, 51, 16, 17, 18)
        for attempt in range(11):
            if not any(win32api.GetAsyncKeyState(k) & 0x8000 for k in manual):
                break
            if attempt >= 10:
                raise RuntimeError('检测到手动按键，停止活动输入')
            time.sleep(.05)
            guard()
        from src.daily_flow.key_runtime import hold_keys
        if keys in (('w','a'), ('w','d')) and release_when is not None:
            # W 先按后松。侧向只参与起步，异常路径两键独立释放。
            from contextlib import ExitStack
            with ExitStack() as held:
                keyboard,code = self._key_controller('w')
                guard()
                held.callback(keyboard.release,code)
                keyboard.press(code)
                end = time.monotonic()+seconds
                side = held.enter_context(ExitStack())
                keyboard,code = self._key_controller(keys[1])
                guard()
                side.callback(keyboard.release,code)
                keyboard.press(code)
                until = time.monotonic()+.065
                while time.monotonic()<end:
                    guard()
                    if time.monotonic()>=until:
                        side.close()
                    if release_when():
                        break
                    time.sleep(.005)
            return
        hold_keys(self._key_controller, keys, seconds, guard, release_when)
