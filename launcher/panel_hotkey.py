"""Windows F6 shortcut scoped to the foreground League lobby."""
import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path
import subprocess
import sys

HOTKEY_ID = 1
WM_HOTKEY = 0x0312
VK_F6 = 0x75
MOD_NOREPEAT = 0x4000


def watch(folder, stop, publish):
    user = ct.WinDLL("user32", use_last_error=True)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    user.GetForegroundWindow.restype = wt.HWND
    user.GetWindowThreadProcessId.argtypes = (wt.HWND, ct.POINTER(wt.DWORD))
    user.RegisterHotKey.argtypes = (wt.HWND, ct.c_int, wt.UINT, wt.UINT)
    user.UnregisterHotKey.argtypes = (wt.HWND, ct.c_int)
    user.PeekMessageW.argtypes = (ct.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT)
    kernel.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
    kernel.OpenProcess.restype = wt.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = (
        wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD))
    kernel.CloseHandle.argtypes = (wt.HANDLE,)

    def lobby_window():
        window = user.GetForegroundWindow()
        if not window:
            return None
        pid = wt.DWORD()
        user.GetWindowThreadProcessId(window, ct.byref(pid))
        process = kernel.OpenProcess(0x1000, False, pid.value)
        if not process:
            return None
        try:
            path = ct.create_unicode_buffer(32768)
            size = wt.DWORD(len(path))
            if kernel.QueryFullProcessImageNameW(process, 0, path, ct.byref(size)):
                if Path(path.value).name.casefold() == "leagueclientux.exe":
                    return window
        finally:
            kernel.CloseHandle(process)
        return None

    executable = Path(sys.executable)
    windowless = executable.with_name("pythonw.exe")
    command = [str(windowless if windowless.is_file() else executable),
               "-m", "launcher.panel_settings", "--plugin-dir", str(folder)]
    shortcut_loop(user, lobby_window, lambda: subprocess.Popen(command), stop, publish)


def shortcut_loop(user, lobby_window, open_panel, stop, publish):
    message = wt.MSG()
    registered_for = None
    try:
        while not stop.is_set():
            foreground = lobby_window()
            if registered_for is not None and foreground != registered_for:
                user.UnregisterHotKey(None, HOTKEY_ID)
                registered_for = None
            if foreground is not None and registered_for is None:
                if user.RegisterHotKey(None, HOTKEY_ID, MOD_NOREPEAT, VK_F6):
                    registered_for = foreground
                    publish("ready")
                else:
                    publish("conflict")
            while user.PeekMessageW(ct.byref(message), None, WM_HOTKEY, WM_HOTKEY, 1):
                if (message.wParam == HOTKEY_ID and registered_for is not None
                        and lobby_window() == registered_for):
                    try:
                        open_panel()
                    except OSError:
                        publish("error")
                    else:
                        publish("ready")
            stop.wait(0.05)
    finally:
        if registered_for is not None:
            user.UnregisterHotKey(None, HOTKEY_ID)
