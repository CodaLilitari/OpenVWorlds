"""Bound the wait for Windows messages while Tk is polling a live world."""
import sys


def mainloop(root, interval=200):
    """Keep the normal Tk dispatcher, including its keyboard and modal handling.

    On Windows a synchronous PrintWindow call from another process can leave
    Tcl waiting past an already scheduled after() callback on an idle desktop.
    A thread timer supplies an independent native deadline. It does not call
    into Tk, target another window or synthesize user input.
    """
    if sys.platform != "win32":
        return root.mainloop()

    import ctypes as c
    from ctypes import wintypes as w
    native = c.WinDLL("user32", use_last_error=True)
    native.SetTimer.argtypes = (w.HWND, c.c_size_t, w.UINT, c.c_void_p)
    native.SetTimer.restype = c.c_size_t
    native.KillTimer.argtypes = (w.HWND, c.c_size_t)
    native.KillTimer.restype = w.BOOL
    timer = native.SetTimer(None, 0, interval, None)
    if not timer:
        raise c.WinError(c.get_last_error())
    try:
        return root.mainloop()
    finally:
        native.KillTimer(None, timer)
