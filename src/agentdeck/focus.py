"""Foreground a known process or open a session-specific destination."""

import json
import os
import re
import subprocess
import webbrowser
from urllib.parse import quote

import psutil


def windows(pids):
    import ctypes as c
    from ctypes import wintypes as w

    user = c.windll.user32
    handles = {}

    @c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def collect(hwnd, _):
        pid = w.DWORD()
        user.GetWindowThreadProcessId(w.HWND(hwnd), c.byref(pid))
        if (
            pid.value in pids
            and user.IsWindowVisible(w.HWND(hwnd))
            and user.GetWindowTextLengthW(w.HWND(hwnd))
        ):
            handles.setdefault(pid.value, hwnd)
        return True

    user.EnumWindows(collect, 0)
    for pid in pids:
        if pid in handles:
            hwnd = w.HWND(handles[pid])
            if user.IsIconic(hwnd):
                user.ShowWindowAsync(hwnd, 9)
            return bool(user.SetForegroundWindow(hwnd))
    return False


def hyprland(pids):
    clients = json.loads(
        subprocess.check_output(["hyprctl", "-j", "clients"], timeout=2)
    )
    for pid in pids:
        for window in clients:
            if window["pid"] == pid and re.fullmatch(
                "0x[0-9a-fA-F]+", window["address"]
            ):
                result = subprocess.check_output(
                    [
                        "hyprctl",
                        "dispatch",
                        "focuswindow",
                        "address:" + window["address"],
                    ],
                    timeout=2,
                )
                return result.strip() == b"ok"
    return False


def activate(key, long=False):
    if key["kind"] == "settings":
        target = "http://127.0.0.1:8765/#settings"
    else:
        target = "http://127.0.0.1:8765/#session/" + quote(key["id"], safe="")
        if not long:
            if key.get("url"):
                target = key["url"]
            elif os.name == "nt" and re.fullmatch(
                r"codex:[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", key["id"]
            ):
                try:
                    os.startfile("codex://threads/" + key["id"].split(":")[1])
                    return "Requested Codex thread"
                except OSError:
                    pass
            if not key.get("url") and key.get("pid"):
                try:
                    process = psutil.Process(key["pid"])
                    if process.create_time() <= key["updated"] + 1:
                        chain = [process, *process.parents()]
                        pids = []
                        for p in chain:
                            if p.name().lower() in {
                                "explorer.exe",
                                "systemd",
                                "init",
                                "services.exe",
                            }:
                                break
                            pids.append(p.pid)
                        if (windows if os.name == "nt" else hyprland)(pids):
                            return "Window activated"
                except (psutil.Error, OSError, subprocess.SubprocessError, ValueError):
                    pass
    try:
        if webbrowser.open(target):
            return (
                "Opened session details"
                if "/#session/" in target
                else "Opened " + key["title"]
            )
    except (OSError, webbrowser.Error):
        pass
    return "Could not activate window"
