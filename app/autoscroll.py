# -*- coding: utf-8 -*-
"""自动补录：把鼠标移到消息区中间，发滚轮向上事件，让微信自己往上翻一页。

只在用户点「补录历史」后由 main 的 tick 定时调用；不点任何消息、不发送内容。
"""
import ctypes
import ctypes.wintypes as w
import time

u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32


def scroll_chat_up(hwnd, area, notches: int = 8) -> None:
    """向聊天消息区发送 notches 格向上滚轮。

    area 是 OCR 帧里的消息区 (x0, y0, x1, y1)；窗口坐标要按 WGC 帧对齐的 DWM 扩展边界换算。
    和 app/fill.py 一样：先把微信切到前台，再把光标移到消息区中间发滚轮，最后还原光标。
    """
    from app.capture import unminimize

    r = w.RECT()
    try:
        ok = ctypes.windll.dwmapi.DwmGetWindowAttribute(
            hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) == 0
    except Exception:
        ok = False
    if not ok:
        u32.GetWindowRect(hwnd, ctypes.byref(r))
    x0, y0, x1, y1 = (int(v) for v in area[:4])
    cx, cy = r.left + (x0 + x1) // 2, r.top + (y0 + y1) // 2
    unminimize(hwnd)

    # SetForegroundWindow 有前台保护；AttachThreadInput 绕过（fill.py 同款做法）
    fg = u32.GetForegroundWindow()
    if fg != hwnd:
        fg_tid = u32.GetWindowThreadProcessId(fg, None)
        our_tid = k32.GetCurrentThreadId()
        u32.AttachThreadInput(our_tid, fg_tid, True)
        u32.SetForegroundWindow(hwnd)
        u32.AttachThreadInput(our_tid, fg_tid, False)
        time.sleep(0.15)

    old = w.POINT()
    u32.GetCursorPos(ctypes.byref(old))
    try:
        u32.SetCursorPos(cx, cy)
        time.sleep(0.06)
        # 一格一格发，避免个别应用把大 delta 截断/当成高速滚轮
        for _ in range(max(1, int(notches))):
            u32.mouse_event(0x0800, 0, 0, 120, 0)  # MOUSEEVENTF_WHEEL，正值 = 向上
            time.sleep(0.025)
        time.sleep(0.05)
    finally:
        u32.SetCursorPos(old.x, old.y)
