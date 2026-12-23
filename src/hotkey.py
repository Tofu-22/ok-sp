"""全局 F10 快捷键：一键开关「常驻自动战斗」，若前台手动任务运行中则优先急停该任务。"""
import threading
import time

F10_VK = 0x79
DEBOUNCE_SECONDS = 0.45
ENABLE_GRACE_SECONDS = 0.65

_lock = threading.Lock()
_listener = None
_f10_down = False
_last_toggle = 0.0


def _find_trigger_task(executor):
    for task in getattr(executor, 'trigger_tasks', ()) or ():
        if type(task).__name__ == 'AutoCombatTriggerTask':
            return task
    return None


def _emit_notice(message, title='F10 快捷键', error=False):
    try:
        from ok.core.events import communicate
        communicate.notification.emit(message, title, error, False, None, None, None)
    except Exception:
        pass


def _update_task_ui(task, enabled):
    """刷新 OK 任务列表中的触发开关状态（如果 Qt 信号存在）。"""
    try:
        from ok.core.events import communicate
        if hasattr(communicate, 'task'):
            communicate.task.emit(task if enabled else None)
    except Exception:
        pass


def handle_f10_toggle(executor=None, *, now=None):
    """处理一次 F10 按下边沿。返回动作标识：'stopped_onetime' / 'enabled' / 'disabled' / 'debounced' / 'noop'。"""
    global _last_toggle
    ts = time.monotonic() if now is None else now
    with _lock:
        if ts - _last_toggle < DEBOUNCE_SECONDS:
            return 'debounced'
        _last_toggle = ts

    if executor is None:
        try:
            from ok import og
            executor = getattr(og, 'executor', None)
        except Exception:
            executor = None
    if executor is None:
        return 'noop'

    current = getattr(executor, 'current_task', None)
    trigger = _find_trigger_task(executor)

    # 若有手动一次性任务正在运行，优先停止它，不顺手把常驻战斗打开。
    if current is not None and current is not trigger:
        try:
            current.disable()
        except Exception:
            pass
        _emit_notice(f'已按 F10 停止「{getattr(current, "name", "当前任务")}」；再按 F10 可开关常驻自动战斗。')
        return 'stopped_onetime'

    if trigger is None:
        return 'noop'

    if getattr(trigger, 'enabled', False):
        trigger.disable()
        if hasattr(trigger, '_set_status'):
            trigger._set_status('已关闭（按 F10 开启）')
        _emit_notice('已关闭常驻自动战斗（再按 F10 开启）')
        _update_task_ui(trigger, False)
        return 'disabled'

    # 启用常驻自动战斗；给一个短暂宽限窗，避免同一次按键未松开就被 run() 轮询误关。
    trigger._hotkey_grace_until = time.monotonic() + ENABLE_GRACE_SECONDS
    trigger.enable()
    if getattr(executor, 'paused', False) and callable(getattr(executor, 'start', None)):
        try:
            executor.start()
        except Exception:
            pass
    if hasattr(trigger, '_set_status'):
        trigger._set_status('待机监听中（按 F10 关闭）')
    _emit_notice('已开启常驻自动战斗（按 F10 关闭）')
    _update_task_ui(trigger, True)
    return 'enabled'


def install_f10_hotkey(exit_event=None):
    """在主窗口启动后安装一次全局 F10 边沿监听（不拦截系统按键）。"""
    global _listener
    with _lock:
        if _listener is not None:
            return _listener
        try:
            from pynput import keyboard
        except Exception:
            return None

        def on_event(msg, data):
            global _f10_down
            vk = getattr(data, 'vkCode', None)
            if vk != F10_VK:
                return False
            # 0x100 = WM_KEYDOWN, 0x104 = WM_SYSKEYDOWN
            if msg in (0x100, 0x104):
                if not _f10_down:
                    _f10_down = True
                    threading.Thread(target=handle_f10_toggle, daemon=True).start()
            # 0x101 = WM_KEYUP, 0x105 = WM_SYSKEYUP
            elif msg in (0x101, 0x105):
                _f10_down = False
            return False

        try:
            listener = keyboard.Listener(win32_event_filter=on_event)
            listener.daemon = True
            listener.start()
            _listener = listener
        except Exception:
            return None

        if exit_event is not None:
            def _watcher():
                exit_event.wait()
                stop_f10_hotkey()
            threading.Thread(target=_watcher, daemon=True).start()
        return _listener


def stop_f10_hotkey():
    global _listener, _f10_down
    with _lock:
        listener = _listener
        _listener = None
        _f10_down = False
    if listener is not None:
        try:
            listener.stop()
        except Exception:
            pass
