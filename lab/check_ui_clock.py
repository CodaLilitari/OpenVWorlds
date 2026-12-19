"""Test a private Tk message loop with a real synchronous PrintWindow caller.
Run from Windows Python with Tk using -I -B. This is a standalone test.
No normal desktop windows are enumerated or copied. No captured pixels are kept.
"""
import ctypes as c
from ctypes import wintypes as w
from multiprocessing import get_context
import sys
import time
import uuid
from pathlib import Path

if sys.platform != "win32" or not __debug__:
    raise SystemExit("Use Windows Python without -O for native desktop checks")

u, g = c.WinDLL('user32', use_last_error=True), c.WinDLL('gdi32')
for fn in (u.CreateDesktopW, u.OpenDesktopW, u.GetThreadDesktop, u.GetWindowDC,
           g.CreateCompatibleDC, g.CreateCompatibleBitmap, g.SelectObject):
    fn.restype = w.HANDLE
u.GetParent.restype = w.HWND


def attach(desktop, owner):
    h = w.HANDLE(u.CreateDesktopW(desktop,None,None,0,0x1ff,None) if owner
                 else u.OpenDesktopW(desktop,0,False,0x1ff))
    assert h and u.SetThreadDesktop(h)
    proof = c.create_unicode_buffer(160)
    assert u.GetUserObjectInformationW(h,2,proof,c.sizeof(proof),c.byref(w.DWORD()))
    assert proof.value == desktop and desktop.startswith('Lab-Tick-')
    return h


def drive(pipe, name, mode, count, path, delay):
    attach(name, False)
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title(name)
    root.geometry("820x580")
    out = tk.Text(root, height=11)
    out.pack(fill='both',expand=True)
    entry = ttk.Entry(root)
    entry.pack(fill='x')
    entry.focus_set()
    root.update_idletasks()
    if path != '-':
        sys.path.insert(0, path)
        import ui_clock
    pipe.send((u.GetParent(root.winfo_id()),root.tk.call('info','patchlevel')))
    ticks = 0
    def stamp():
        nonlocal ticks
        ticks += 1
        out.insert("end",f"Room update {ticks}\n")
        out.see("end")
        pipe.send(time.monotonic())
        if ticks >= count or mode == "repeat":
            root.quit()
        else:
            root.after(delay,stamp)
    try:
        if mode == 'repeat':
            while ticks < count:
                root.after(delay,stamp)
                if path == '-':
                    root.mainloop()
                else:
                    ui_clock.mainloop(root)
        else:
            root.after(delay,stamp)
            if path == '-':
                root.mainloop()
            else:
                ui_clock.mainloop(root)
    finally:
        root.destroy()
        pipe.close()


def capture(hwnd, pid):
    actual = w.DWORD()
    assert u.GetWindowThreadProcessId(hwnd, c.byref(actual)) and actual.value == pid
    bounds = w.RECT()
    assert u.GetWindowRect(hwnd,c.byref(bounds))
    dc = w.HANDLE(u.GetWindowDC(hwnd))
    mem = w.HANDLE(g.CreateCompatibleDC(dc))
    bitmap = w.HANDLE(g.CreateCompatibleBitmap(dc,bounds.right-bounds.left,bounds.bottom-bounds.top))
    old = w.HANDLE(g.SelectObject(mem,bitmap))
    assert dc and mem and bitmap and old
    try:
        assert u.PrintWindow(hwnd,mem,2)
    finally:
        g.SelectObject(mem,old)
        g.DeleteObject(bitmap)
        g.DeleteDC(mem)
        u.ReleaseDC(hwnd,dc)


def trial(name, mode, n, path, delay, printing):
    ctx = get_context("spawn")
    reader, writer = ctx.Pipe(False)
    p = ctx.Process(target=drive,args=(writer,name,mode,n,path,delay))
    p.start()
    writer.close()
    worst, prints = 0., 0
    try:
        assert reader.poll(12)
        hwnd, tk = reader.recv()
        prior = time.monotonic()
        for i in range(n):
            if not reader.poll(1.75):
                print(f'STALL {mode}, Tk {tk}, tick {i}/{n}, prints {prints}, elapsed {time.monotonic()-prior:.3f}s, exit {p.exitcode}',flush=True)
                return False
            now = reader.recv()
            worst, prior = max(worst,now-prior), now
            if printing and i<n-1:
                time.sleep((.19,.53,.75,.27,.81,.62,.41)[i%7]*delay/1000)
                capture(hwnd,p.pid)
                prints += 1
        p.join(4)
        assert p.exitcode == 0
        print(f'PASS {mode}, Tk {tk}, ticks {n}, prints {prints}, longest interval {worst:.3f}s',flush=True)
        return True
    finally:
        if p.is_alive():
            p.terminate()
            p.join(3)
        reader.close()


if __name__ == "__main__":
    path = str(Path(__file__).resolve().parent)
    name = "Lab-Tick-" + uuid.uuid4().hex
    desktop = attach(name, True)
    for mode in ("normal", "repeat"):
        assert trial(name, mode, 10, path, 75, False)
        results = [trial(name, mode, 24, path, 75, True) for _ in range(4)]
        print("Unassisted trials", sum(results), "of", len(results), flush=True)
        if not all(results):
            raise SystemExit(1)
