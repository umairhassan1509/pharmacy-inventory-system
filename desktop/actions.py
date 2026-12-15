"""Fixed actions exposed to the Windows desktop interface."""

import logging
import os
from pathlib import Path
import subprocess
import winreg

ATL_URL = "https://iris.fbr.gov.pk/"
CHROME_APP_PATH = r"Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"


def find_chrome():
    for folder in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for registry_view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(folder, CHROME_APP_PATH, 0, winreg.KEY_READ | registry_view) as key:
                    executable = Path(winreg.QueryValue(key, None).strip('"'))
                    if executable.is_file():
                        return executable
            except OSError:
                continue
    for root in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        folder = os.environ.get(root)
        if folder:
            candidate = Path(folder) / "Google" / "Chrome" / "Application" / "chrome.exe"
            if candidate.is_file():
                return candidate
    return None


class DesktopActions:
    def __init__(self):
        self._window = None

    def _attach(self, window):
        self._window = window

    def open_atl(self):
        try:
            chrome = find_chrome()
            if chrome:
                subprocess.Popen([str(chrome), "--new-tab", ATL_URL])
                return "chrome"
            os.startfile(ATL_URL)
            return "default"
        except OSError:
            logging.exception("Could not open FBR ATL")
            return "error"

    def print_receipt(self):
        try:
            from System import Action

            view = self._window.native.webview
            view.Invoke(Action(lambda: view.CoreWebView2.ShowPrintUI()))
            return True
        except Exception:
            logging.exception("Could not open receipt print preview")
            return False
