"""
ARIA — tools.py  (Windows)
=======================
Devices, storage, plugins, MCP, tool schemas and prompts — adapted for Windows.

Everything that *does* something — talking to the PC, the filesystem,
plugins, MCP servers — and the static descriptions of those tools lives here.
Imported by ``brain.py`` and re-exported through ``app.py`` so
``from app import *`` (and ``python3 app.py``) keeps working exactly as before.
"""
from __future__ import annotations

import os, sys, re, json, time, uuid, queue, shlex, shutil, signal, socket
import base64, hashlib, threading, subprocess, tempfile, argparse, platform
import logging, webbrowser, textwrap
from datetime import datetime, timedelta
from collections import OrderedDict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from typing import Optional, Any

# ============================================================================
# BOOTSTRAP
# ============================================================================
VERSION = "ARIA 2.1.0 (Windows)"   # 2.1.0: + Strategy Mode (step-gated playbooks) + journal
BRAND = "ARIA"
TAGLINE = "Windows Reasoning & Intelligence Agent"

def _which(cmd): return shutil.which(cmd) is not None
def _is_termux(): return False            # kept for API compatibility
def _is_mac(): return sys.platform == "darwin"      # kept for API compatibility
def _is_windows(): return os.name == "nt"
def _has_pkg_mgr(): return _which("winget") is not None

def _pip_install(pkg):
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", pkg],
                            capture_output=True, timeout=120)
        return r.returncode == 0
    except Exception: return False

def _pkg_install(pkg):
    if not _has_pkg_mgr(): return False
    try:
        print(f"  installing winget pkg: {pkg}...", file=sys.stderr, flush=True)
        r = subprocess.run(["winget", "install", "--silent", pkg],
                            capture_output=True, timeout=600)
        return r.returncode == 0
    except Exception: return False

# No external CLI helpers are needed on Windows: mouse/keyboard go through the
# Win32 API, the accessibility tree through UI Automation and OCR through
# Windows.Media.Ocr - all built into the OS.
WIN_CLI_TOOLS = []
MAC_CLI_TOOLS = WIN_CLI_TOOLS      # backwards-compatible alias

def bootstrap_dependencies():
    print(f"[{BRAND}] checking dependencies...", file=sys.stderr)
    for module, pip_name in {"requests": "requests", "PIL": "Pillow",
                             "uiautomation": "uiautomation"}.items():
        try: __import__(module)
        except ImportError:
            print(f"  missing: {module} — installing", file=sys.stderr, flush=True)
            if not _pip_install(pip_name):
                print(f"  ⚠ could not install {pip_name}", file=sys.stderr)

bootstrap_dependencies()

try:
    import requests
    REQUESTS_OK = True
except ImportError: REQUESTS_OK = False

try:
    from PIL import Image as _PILImage
    PIL_OK = True
except ImportError: PIL_OK = False

try:
    import xml.etree.ElementTree as ET
    ET_OK = True
except ImportError: ET_OK = False
# ============================================================================
# CONSTANTS
# ============================================================================
ARIA_HOME = os.path.expanduser("~/.aria")   # shared data dir (same as Android build)
SETTINGS_FILE = os.path.join(ARIA_HOME, "settings.json")
SESSIONS_FILE = os.path.join(ARIA_HOME, "sessions.json")
HISTORY_FILE = os.path.join(ARIA_HOME, "history.json")
SCHEDULES_FILE = os.path.join(ARIA_HOME, "schedules.json")
LEARNINGS_FILE = os.path.join(ARIA_HOME, "learnings.json")
MCP_FILE = os.path.join(ARIA_HOME, "mcp_servers.json")
AUDIT_FILE = os.path.join(ARIA_HOME, "audit.log")
PLUGINS_DIR = os.path.join(ARIA_HOME, "plugins")
ATTACHMENTS_DIR = os.path.join(ARIA_HOME, "attachments")
LOG_FILE = os.path.join(ARIA_HOME, "aria.log")
SHORTCUTS_DIR = os.path.expanduser("~/.aria/shortcuts")
DEFAULT_PORT = 8791

for _d in (ARIA_HOME, PLUGINS_DIR, ATTACHMENTS_DIR):
    os.makedirs(_d, exist_ok=True)

logging.basicConfig(filename=LOG_FILE, level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")

COLORS = {
    "bg": "#0f172a", "panel": "#1e293b", "panel2": "#334155", "border": "#475569",
    "text": "#e2e8f0", "dim": "#94a3b8", "primary": "#6366f1", "accent": "#8b5cf6",
    "success": "#10b981", "warning": "#f59e0b", "danger": "#ef4444", "info": "#06b6d4",
}

PROVIDERS = {
    "openai": {"label": "OpenAI", "default_model": "gpt-4o-mini",
               "models": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1",
                          "o4-mini", "o3-mini", "o1", "o3"],
               "vision_models": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1",
                                 "gpt-4-turbo", "o1", "o3"],
               "key_env": "OPENAI_API_KEY",
               "key_url": "https://platform.openai.com/api-keys", "adapter": "openai"},
    "anthropic": {"label": "Anthropic", "default_model": "claude-sonnet-4-5",
                  "models": ["claude-sonnet-4-5", "claude-opus-4-1",
                             "claude-haiku-4-5", "claude-3-5-sonnet-latest"],
                  "vision_models": ["claude-sonnet-4-5", "claude-opus-4-1",
                                    "claude-haiku-4-5", "claude-3-5-sonnet-latest"],
                  "key_env": "ANTHROPIC_API_KEY",
                  "key_url": "https://console.anthropic.com/settings/keys", "adapter": "anthropic"},
    "gemini": {"label": "Google Gemini", "default_model": "gemini-2.0-flash",
               "models": ["gemini-2.0-flash", "gemini-1.5-flash-latest",
                          "gemini-1.5-pro-latest"],
               "vision_models": ["gemini-2.0-flash", "gemini-1.5-flash-latest",
                                 "gemini-1.5-pro-latest"],
               "key_env": "GEMINI_API_KEY",
               "key_url": "https://aistudio.google.com/app/apikey", "adapter": "gemini"},
    "deepseek": {"label": "DeepSeek", "default_model": "deepseek-chat",
                 "models": ["deepseek-chat", "deepseek-reasoner"], "vision_models": [],
                 "key_env": "DEEPSEEK_API_KEY",
                 "key_url": "https://platform.deepseek.com/api_keys",
                 "adapter": "openai", "base_url": "https://api.deepseek.com/chat/completions"},
    "groq": {"label": "Groq", "default_model": "llama-3.3-70b-versatile",
             "models": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
             "vision_models": [], "key_env": "GROQ_API_KEY",
             "key_url": "https://console.groq.com/keys", "adapter": "openai",
             "base_url": "https://api.groq.com/openai/v1/chat/completions"},
    "openrouter": {"label": "OpenRouter", "default_model": "openai/gpt-4o-mini",
                   "models": ["openai/gpt-4o-mini", "anthropic/claude-3.5-sonnet",
                              "google/gemini-flash-1.5", "deepseek/deepseek-chat"],
                   "vision_models": ["openai/gpt-4o-mini", "openai/gpt-4o",
                                     "anthropic/claude-3.5-sonnet"],
                   "key_env": "OPENROUTER_API_KEY",
                   "key_url": "https://openrouter.ai/keys", "adapter": "openai",
                   "base_url": "https://openrouter.ai/api/v1/chat/completions"},
    "mistral": {"label": "Mistral", "default_model": "mistral-small-latest",
                "models": ["mistral-small-latest", "mistral-large-latest"],
                "vision_models": ["pixtral-12b-2409"],
                "key_env": "MISTRAL_API_KEY",
                "key_url": "https://console.mistral.ai/api-keys/",
                "adapter": "openai",
                "base_url": "https://api.mistral.ai/v1/chat/completions"},
}
# FILE UTILITIES
# ============================================================================
def atomic_write(path, text, mode=None):
    d = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".aria_", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text or ""); f.flush()
            try: os.fsync(f.fileno())
            except Exception: pass
        if mode is not None:
            try: os.chmod(tmp, mode)
            except Exception: pass
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try: os.remove(tmp)
            except Exception: pass

def atomic_write_json(path, data, mode=None):
    atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False), mode)

def redact(s):
    if not s: return s
    return re.sub(r"(sk-[A-Za-z0-9_\-]{8,}|ghp_\w{20,}|xoxb-\w{10,}|AKIA[0-9A-Z]{16})",
                  "[REDACTED]", str(s))

# ---------------------------------------------------------------------------
# Windows host helpers - ctypes + built-in PowerShell only (no pip packages)
# ---------------------------------------------------------------------------
import importlib as _imp
import importlib.util as _imp_util
import io as _io
import ctypes as _ct
from ctypes import wintypes as _wt

_IS_WINDOWS = os.name == "nt"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if _IS_WINDOWS else 0

if _IS_WINDOWS:
    _user32 = _ct.WinDLL("user32", use_last_error=True)
    _kernel32 = _ct.WinDLL("kernel32", use_last_error=True)
    try:
        _ct.WinDLL("shcore").SetProcessDpiAwareness(2)      # per-monitor DPI aware
    except Exception:
        try: _user32.SetProcessDPIAware()
        except Exception: pass
else:                                                    # imported on a non-Windows box
    _user32 = _kernel32 = None


def _ps_exe():
    """Absolute path to Windows PowerShell (falls back to PowerShell 7)."""
    return shutil.which("powershell") or shutil.which("pwsh") or "powershell"


def _run_ps(script, timeout=60, env=None):
    """Run a PowerShell script (sent base64-encoded, so quoting never breaks).

    Returns ``(ok, combined_output)``.
    """
    try:
        # progress records are serialised as CLIXML noise on stderr - silence them
        script = ("$ProgressPreference='SilentlyContinue';"
                  "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + str(script))
        enc = base64.b64encode(str(script).encode("utf-16-le")).decode("ascii")
        r = subprocess.run([_ps_exe(), "-NoProfile", "-NonInteractive",
                            "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, env=env,
                           creationflags=_NO_WINDOW)
        out = (r.stdout or "")
        if r.stderr:
            out += ("\n" if out else "") + r.stderr
        return r.returncode == 0, out.strip()
    except subprocess.TimeoutExpired:
        return False, f"timeout ({timeout}s)"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


# --- clipboard (Win32) ------------------------------------------------------
_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002

if _IS_WINDOWS:
    _kernel32.GlobalAlloc.argtypes = [_wt.UINT, _ct.c_size_t]
    _kernel32.GlobalAlloc.restype = _wt.HGLOBAL
    _kernel32.GlobalLock.argtypes = [_wt.HGLOBAL]
    _kernel32.GlobalLock.restype = _ct.c_void_p
    _kernel32.GlobalUnlock.argtypes = [_wt.HGLOBAL]
    _kernel32.GlobalFree.argtypes = [_wt.HGLOBAL]
    _user32.GetClipboardData.argtypes = [_wt.UINT]
    _user32.GetClipboardData.restype = _wt.HANDLE
    _user32.SetClipboardData.argtypes = [_wt.UINT, _wt.HANDLE]
    _user32.SetClipboardData.restype = _wt.HANDLE
    _user32.OpenClipboard.argtypes = [_wt.HWND]
    _user32.OpenClipboard.restype = _wt.BOOL
    _user32.EmptyClipboard.restype = _wt.BOOL
    _user32.LockWorkStation.restype = _wt.BOOL
    _kernel32.GetSystemPowerStatus.argtypes = [_ct.c_void_p]
    _kernel32.GetSystemPowerStatus.restype = _wt.BOOL
    _kernel32.GlobalMemoryStatusEx.argtypes = [_ct.c_void_p]
    _kernel32.GlobalMemoryStatusEx.restype = _wt.BOOL


def win_clipboard_get():
    """Read text from the Windows clipboard ('' when empty/unavailable)."""
    if not _user32: return ""
    for _ in range(10):
        if _user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return ""
    try:
        h = _user32.GetClipboardData(_CF_UNICODETEXT)
        if not h: return ""
        p = _kernel32.GlobalLock(h)
        try:
            return _ct.wstring_at(p) if p else ""
        finally:
            _kernel32.GlobalUnlock(h)
    except Exception:
        return ""
    finally:
        _user32.CloseClipboard()


def win_clipboard_set(text):
    """Put text on the Windows clipboard. Returns True on success."""
    if not _user32: return False
    data = (str(text) + "\0").encode("utf-16-le")
    for _ in range(10):
        if _user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return False
    try:
        _user32.EmptyClipboard()
        h = _kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(data))
        if not h: return False
        p = _kernel32.GlobalLock(h)
        if not p:
            _kernel32.GlobalFree(h); return False
        _ct.memmove(p, data, len(data))
        _kernel32.GlobalUnlock(h)
        if not _user32.SetClipboardData(_CF_UNICODETEXT, h):
            _kernel32.GlobalFree(h); return False
        return True
    except Exception:
        return False
    finally:
        _user32.CloseClipboard()


# --- mouse + keyboard (Win32) ----------------------------------------------
_MOUSE_FLAGS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010),
                "middle": (0x0020, 0x0040)}
_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_HWHEEL = 0x1000
_KEYEVENTF_KEYUP = 0x0002

# key name -> Windows virtual-key code
WIN_KEYCODES = {
    "return": 0x0D, "enter": 0x0D, "tab": 0x09, "space": 0x20, "spacebar": 0x20,
    "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "ins": 0x2D,
    "esc": 0x1B, "escape": 0x1B, "pause": 0x13, "printscreen": 0x2C,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pgup": 0x21,
    "pagedown": 0x22, "pgdn": 0x22, "capslock": 0x14, "numlock": 0x90,
    "scrolllock": 0x91, "apps": 0x5D,
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "option": 0x12,
    "win": 0x5B, "cmd": 0x5B, "command": 0x5B, "super": 0x5B, "lwin": 0x5B,
    "rwin": 0x5C, "menu": 0x12,
    "volumeup": 0xAF, "volumedown": 0xAE, "mute": 0xAD, "volumemute": 0xAD,
    "nexttrack": 0xB0, "prevtrack": 0xB1, "stop": 0xB2, "playpause": 0xB3,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    "f13": 0x7C, "f14": 0x7D, "f15": 0x7E, "f16": 0x7F, "f17": 0x80, "f18": 0x81,
    "f19": 0x82, "f20": 0x83, "f21": 0x84, "f22": 0x85, "f23": 0x86, "f24": 0x87,
}
_MODIFIER_VKS = {0x11, 0x10, 0x12, 0x5B, 0x5C}


def _key_event(vk, up=False):
    try:
        _user32.keybd_event(int(vk), 0, _KEYEVENTF_KEYUP if up else 0, 0)
        return True
    except Exception:
        return False


def _press_vk(vk, hold=0.02):
    _key_event(vk, False)
    if hold: time.sleep(hold)
    _key_event(vk, True)


def _mouse_event(flags, dx=0, dy=0, data=0):
    try:
        _user32.mouse_event(int(flags), int(dx), int(dy), int(data), 0)
        return True
    except Exception:
        return False


def win_screen_bounds():
    """(x, y, width, height) of the whole virtual desktop, physical pixels."""
    if not _user32: return (0, 0, 1440, 900)
    try:
        x = _user32.GetSystemMetrics(76); y = _user32.GetSystemMetrics(77)
        w = _user32.GetSystemMetrics(78); h = _user32.GetSystemMetrics(79)
        if w and h: return (int(x), int(y), int(w), int(h))
        return (0, 0, int(_user32.GetSystemMetrics(0)), int(_user32.GetSystemMetrics(1)))
    except Exception:
        return (0, 0, 1440, 900)


# --- UI Automation ---------------------------------------------------------
_UIA_TO_AX = {
    "ButtonControl": "AXButton", "SplitButtonControl": "AXButton",
    "EditControl": "AXTextField", "DocumentControl": "AXTextArea",
    "TextControl": "AXStaticText", "HyperlinkControl": "AXLink",
    "MenuItemControl": "AXMenuItem", "CheckBoxControl": "AXCheckBox",
    "RadioButtonControl": "AXRadioButton", "ComboBoxControl": "AXPopUpButton",
    "SliderControl": "AXSlider", "SpinnerControl": "AXIncrementor",
    "ListItemControl": "AXRow", "DataItemControl": "AXCell",
    "TreeItemControl": "AXRow", "TabItemControl": "AXTab",
    "TabControl": "AXTabGroup", "WindowControl": "AXWindow",
    "MenuBarControl": "AXMenuBar", "ToolBarControl": "AXToolbar",
    "ImageControl": "AXImage", "GroupControl": "AXGroup",
    "ThumbControl": "AXSlider", "CustomControl": "AXGroup",
}
_TEXT_ROLES = ("AXTextField", "AXTextArea", "AXStaticText", "AXPopUpButton")
_CLICKABLE_ROLES = {"AXButton", "AXLink", "AXMenuItem", "AXCheckBox",
                    "AXRadioButton", "AXRow", "AXCell", "AXTab"}


def _ax_role(control_type):
    """Map a UIA control type ('Button', 'ButtonControl') to an AX role name."""
    ct = str(control_type or "")
    if ct.startswith("AX"): return ct
    return _UIA_TO_AX.get(ct) or _UIA_TO_AX.get(ct + "Control") or ""


def _uia_available():
    try:
        _imp.import_module("uiautomation")
        return True
    except Exception:
        return False


def _uia_elements(limit=400):
    """Foreground window's UIA tree via the `uiautomation` package (fast path).

    Returns a list of dicts, or None when the package is not installed.
    """
    try:
        import uiautomation as _auto
    except Exception:
        return None
    out = []
    try:
        root = _auto.ControlFromHandle(_auto.GetForegroundWindow())
        if root is None: return []
        for c, _depth in _auto.WalkControl(root, maxDepth=10):
            if len(out) >= limit: break
            try:
                ct = c.ControlTypeName
            except Exception:
                continue
            ax = _UIA_TO_AX.get(ct)
            if not ax: continue
            try:
                r = c.BoundingRectangle
                x, y = int(r.left), int(r.top)
                w, h = int(r.right - r.left), int(r.bottom - r.top)
            except Exception:
                x = y = w = h = 0
            try: name = str(c.Name or "")
            except Exception: name = ""
            val = ""
            try:
                aid = str(c.AutomationId or "")
            except Exception:
                aid = ""
            if ax in _TEXT_ROLES:
                try:
                    val = str(c.GetValuePattern().Value or "")
                except Exception:
                    val = ""
            try: enabled = bool(c.IsEnabled)
            except Exception: enabled = True
            out.append({"role": ax, "title": name, "value": val, "desc": "",
                        "id": aid, "x": x, "y": y, "w": w, "h": h,
                        "enabled": enabled, "raw": ct})
    except Exception:
        return out
    return out


_PS_UIA = """
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$sig = '[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();'
Add-Type -Namespace AriaNative -Name Win -MemberDefinition $sig
$h = [AriaNative.Win]::GetForegroundWindow()
$root = [System.Windows.Automation.AutomationElement]::FromHandle($h)
if ($null -eq $root) { Write-Output 'ARIA_NO_WINDOW'; exit 0 }
$all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                     [System.Windows.Automation.Condition]::TrueCondition)
$n = 0
foreach ($e in $all) {
  if ($n -ge __LIMIT__) { break }
  try {
    $c = $e.Current
    $name = ($c.Name -replace '\\|', '/') -replace '[\\r\\n]', ' '
    $ct = $c.ControlType.ProgrammaticName -replace '^ControlType\\.', ''
    $val = ''
    try {
      $vp = $e.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
      if ($vp) { $val = ($vp.Current.Value -replace '\\|', '/') -replace '[\\r\\n]', ' ' }
    } catch {}
    $r = $c.BoundingRectangle
    $en = 'false'; if ($c.IsEnabled) { $en = 'true' }
    Write-Output ($ct + '|' + $name + '|' + $val + '|{' + [int]$r.X + ', ' + [int]$r.Y + '}|{' + [int]$r.Width + ', ' + [int]$r.Height + '}|' + $en)
  } catch {}
  $n++
}
"""


def _ps_uia_elements(limit=400):
    """UIA tree via built-in .NET (fallback when `uiautomation` is missing)."""
    ok, out = _run_ps(_PS_UIA.replace("__LIMIT__", str(int(limit))), timeout=60)
    if not ok or not out.strip():
        return []
    els = []
    for line in out.splitlines():
        parts = line.split("|")
        if len(parts) < 6: continue
        ct, name, val, pos, size, en = parts[:6]
        ax = _ax_role(ct) or "AXGroup"
        try:
            x, y = [int(float(v.strip())) for v in pos.strip("{} ").split(",")[:2]]
            w, h = [int(float(v.strip())) for v in size.strip("{} ").split(",")[:2]]
        except Exception:
            x = y = w = h = 0
        els.append({"role": ax, "title": name, "value": val, "desc": "", "id": "",
                    "x": x, "y": y, "w": w, "h": h,
                    "enabled": en.strip().lower() != "false", "raw": ct + "Control"})
    return els


def win_ax_elements(limit=400):
    """Return element dicts for the foreground window's accessibility tree."""
    els = _uia_elements(limit)
    if els is not None:
        return els
    return _ps_uia_elements(limit)


# --- OCR (Windows.Media.Ocr, built in since Windows 10) --------------------
_PS_OCR = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  $null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
  $null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
  $null = [Windows.Storage.StorageFile, Windows.Foundation, ContentType = WindowsRuntime]
  $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
      $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
      $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
  function Await($op, $type) {
    $m = $asTask.MakeGenericMethod($type)
    $t = $m.Invoke($null, @($op))
    $t.Wait(-1) | Out-Null
    $t.Result
  }
  $path = '__IMAGE__'
  $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
  $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
  if ($null -eq $engine) { Write-Error 'no OCR language pack installed'; exit 2 }
  $res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  foreach ($line in $res.Lines) { Write-Output $line.Text }
} catch {
  Write-Error $_.Exception.Message
  exit 1
}
"""


def win_ocr(png_bytes):
    """OCR a PNG with the built-in Windows OCR engine.

    Returns the recognised text, or None when the engine is unavailable.
    """
    path = os.path.join(tempfile.gettempdir(), f"aria_ocr_{uuid.uuid4().hex[:8]}.png")
    try:
        with open(path, "wb") as f: f.write(png_bytes)
    except Exception:
        return None
    try:
        ok, out = _run_ps(_PS_OCR.replace("__IMAGE__", path.replace("'", "''")), timeout=60)
        if not ok: return None
        return out.strip() or None
    except Exception:
        return None
    finally:
        try: os.unlink(path)
        except Exception: pass


def safe_filename(s): return re.sub(r"[^\w\-.]", "_", str(s)) or "x"


def shq(s):
    """Quote a value for PowerShell (single-quoted, inner ' doubled)."""
    return "'" + str(s).replace("'", "''") + "'"


psq = shq                      # alias: brain.py calls shq() for shell fragments
# ============================================================================
# WINDOWS DEVICE
# ============================================================================
class WindowsDevice:
    """Windows host device.

    Same interface as the macOS build's ``MacDevice`` so ``brain.py``'s tool
    dispatch keeps working unchanged: ``mode`` is always "native" on Windows,
    ``info`` is filled from the registry / Win32 API, and the action methods
    map to the Windows equivalents (Win32 SendInput-style mouse+keyboard,
    UI Automation, Windows.Media.Ocr, PowerShell).

    ``adb``-style helpers (pair_wireless/connect_wireless) are kept as thin
    no-ops because they are only reachable from Android-only HTTP endpoints.
    """

    KEYCODES = WIN_KEYCODES

    def __init__(self):
        self.mode = "native"
        self.serial = None
        self.info = {}
        self.last_error = ""
        self._ax_cache = {}
        self._load_info()

    # -- probing -----------------------------------------------------------
    def refresh_mode(self):
        """There is no access mode to wait for on Windows: re-read info."""
        self.mode = "native"
        self._load_info()
        return True

    def _load_info(self):
        import winreg
        self.info["platform"] = "Windows"
        try:
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                               r"SOFTWARE\Microsoft\Windows NT\CurrentVersion")
            def _q(name, default=""):
                try: return str(winreg.QueryValueEx(k, name)[0])
                except Exception: return default
            product = _q("ProductName", "Windows")
            edition = _q("EditionID", "")
            build = _q("CurrentBuild", platform.version().split(".")[-1])
            disp = _q("DisplayVersion", _q("ReleaseId", ""))
            ubr = _q("UBR", "")
            self.info["os"] = f"{product} {disp}".strip() + f" (build {build}{'.' + ubr if ubr else ''})"
            self.info["windows"] = self.info["os"]
            self.info["release"] = platform.release()
            self.info["version"] = platform.version()
        except Exception:
            self.info["os"] = f"Windows {platform.release()}"
            self.info["windows"] = self.info["os"]
            self.info["release"] = platform.release()
            self.info["version"] = platform.version()
        try:
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                               r"HARDWARE\DESCRIPTION\System\BIOS")
            man = str(winreg.QueryValueEx(k, "SystemManufacturer")[0])
            prod = str(winreg.QueryValueEx(k, "SystemProductName")[0])
            self.info["model"] = f"{man} {prod}".strip() or "PC"
        except Exception:
            self.info["model"] = "PC"
        self.info["device"] = self.info.get("model", "PC")
        self.info["hostname"] = socket.gethostname()
        self.info["user"] = os.environ.get("USERNAME", "")
        self.info["arch"] = platform.machine()
        self.info["cpu"] = platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "")
        mem = _total_memory_gb()
        if mem: self.info["memory_gb"] = round(mem, 1)
        self.info["acc"] = "granted" if self._has_accessibility() else "not-granted"
        try:
            self.info["cli"] = {
                "powershell": bool(_which("powershell") or _which("pwsh")),
                "uiautomation": _uia_available(),
                "pyautogui": _imp_util.find_spec("pyautogui") is not None,
                "pillow": PIL_OK,
            }
        except Exception:
            pass

    # -- permission probes -------------------------------------------------
    def _has_accessibility(self):
        """Windows UI Automation needs no permission - report the backend."""
        if not _IS_WINDOWS: return False
        return True

    # -- shell -------------------------------------------------------------
    def shell(self, cmd, timeout=30):
        """Run the command in Windows PowerShell (same shell the agent uses)."""
        prelude = ("$ErrorActionPreference='Continue';"
                   "$ProgressPreference='SilentlyContinue';"
                   "$OutputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8;")
        epilogue = ("\n$__aria_ok=$?;"
                    "if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE };"
                    "if ($__aria_ok) { exit 0 } else { exit 1 }")
        return _run_ps(prelude + str(cmd) + epilogue, timeout=timeout)

    # -- screen ------------------------------------------------------------
    def screen_size(self):
        """Screen size in physical pixels (the coordinate space tap() uses)."""
        _x, _y, w, h = win_screen_bounds()
        return (int(w), int(h))

    def screenshot_bytes(self, path=None):
        """Take a real screenshot. Returns PNG bytes (or None).

        Same signature as the macOS build (returns bytes or None) so the
        ``screenshot`` / ``see_screen`` dispatch in brain.py works unchanged.
        """
        try:
            from PIL import ImageGrab
            im = ImageGrab.grab(all_screens=True)
            buf = _io.BytesIO()
            im.save(buf, "PNG")
            return buf.getvalue()
        except Exception as e:
            self.last_error = f"PIL ImageGrab: {type(e).__name__}: {e}"
        tmp = path or os.path.join(tempfile.gettempdir(),
                                   f"aria_shot_{uuid.uuid4().hex[:8]}.png")
        script = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
                  "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
                  "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
                  "$g=[System.Drawing.Graphics]::FromImage($bmp);"
                  "$g.CopyFromScreen($b.Left,$b.Top,0,0,$bmp.Size);"
                  f"$bmp.Save({shq(tmp)},[System.Drawing.Imaging.ImageFormat]::Png);"
                  "$g.Dispose();$bmp.Dispose()")
        ok, out = _run_ps(script, timeout=30)
        if ok and os.path.exists(tmp):
            try:
                with open(tmp, "rb") as f: data = f.read()
                try: os.unlink(tmp)
                except Exception: pass
                return data
            except Exception as e:
                self.last_error = f"{type(e).__name__}: {e}"
                return None
        self.last_error = out or "screenshot failed"
        return None

    # -- input -------------------------------------------------------------
    def _require_win32(self):
        """(ok, message) - Win32 input is always available on Windows."""
        if not _user32:
            return False, "Windows input APIs are not available on this platform"
        return True, ""

    def tap(self, x, y, button="left", clicks=1):
        ok, msg = self._require_win32()
        if not ok: return False, msg
        try:
            down, up = _MOUSE_FLAGS.get(str(button).lower(), _MOUSE_FLAGS["left"])
            _user32.SetCursorPos(int(x), int(y))
            time.sleep(0.03)
            for _ in range(max(1, int(clicks))):
                _mouse_event(down); time.sleep(0.02); _mouse_event(up); time.sleep(0.05)
            return True, f"clicked {button} at ({int(x)},{int(y)})"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def swipe(self, x1, y1, x2, y2, duration=300):
        """Drag the mouse from (x1,y1) to (x2,y2)."""
        ok, msg = self._require_win32()
        if not ok: return False, msg
        try:
            x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
            steps = max(2, min(20, int(duration) // 30))
            _user32.SetCursorPos(x1, y1)
            time.sleep(0.03)
            _mouse_event(_MOUSE_FLAGS["left"][0])
            time.sleep(0.02)
            for i in range(1, steps + 1):
                t = i / steps
                _user32.SetCursorPos(int(x1 + (x2 - x1) * t), int(y1 + (y2 - y1) * t))
                time.sleep(max(0.005, (int(duration) / 1000.0) / steps))
            _mouse_event(_MOUSE_FLAGS["left"][1])
            return True, f"dragged ({x1},{y1}) -> ({x2},{y2})"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def scroll(self, direction="down", amount=600):
        """Scroll with the mouse wheel at the cursor (amount is in pixels)."""
        ok, msg = self._require_win32()
        if not ok: return False, msg
        try:
            notches = max(1, int(int(amount) / 50.0))
            if str(direction).lower() == "down": sign = -1
            elif str(direction).lower() == "up": sign = 1
            elif str(direction).lower() == "right":
                for _ in range(notches): _mouse_event(_MOUSEEVENTF_HWHEEL, data=120)
                return True, f"scrolled right {notches} notches"
            elif str(direction).lower() == "left":
                for _ in range(notches): _mouse_event(_MOUSEEVENTF_HWHEEL, data=-120)
                return True, f"scrolled left {notches} notches"
            else:
                return False, f"unknown direction: {direction}"
            for _ in range(notches):
                _mouse_event(_MOUSEEVENTF_WHEEL, data=120 * sign)
                time.sleep(0.01)
            return True, f"scrolled {direction} {notches} notches"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def type_text(self, text):
        """Type text into the focused field (clipboard paste - full unicode)."""
        ok, msg = self._require_win32()
        if not ok: return False, msg
        text = str(text)
        if not text: return True, "nothing to type"
        prev = win_clipboard_get()
        if not win_clipboard_set(text):
            return False, "could not write to the clipboard"
        time.sleep(0.06)
        _key_event(0x11, False); _press_vk(0x56); _key_event(0x11, True)   # ctrl+v
        time.sleep(0.20)
        if prev and prev != text:
            win_clipboard_set(prev)
        return True, f"typed {len(text)} chars"

    def _parse_combo(self, key):
        """'ctrl+shift+s' -> list of virtual-key codes (None when unknown)."""
        parts = [p.strip() for p in str(key).split("+") if p.strip()]
        vks = []
        for p in parts:
            low = p.lower()
            if low in self.KEYCODES:
                vks.append(self.KEYCODES[low])
            elif p.isdigit():
                vks.append(int(p) & 0xFF)
            elif len(p) == 1:
                vks.append(ord(p.upper()) if p.isalpha() else _vk_for_char(p))
            else:
                return None
        return vks

    def press_key(self, key):
        """Press a key. Accepts a name ('return', 'tab', 'esc', 'up', ...), a
        single character, 'ctrl+c'-style combos, or a numeric Windows VK code."""
        ok, msg = self._require_win32()
        if not ok: return False, msg
        k = str(key).strip()
        if not k:
            return False, "empty key"
        vks = self._parse_combo(k)
        if not vks or any(v is None for v in vks):
            return False, (f"unknown key {key!r} - use a name like return/tab/esc/"
                           f"up/down/left/right, a single character, a combo like "
                           f"ctrl+c, or a numeric virtual-key code")
        try:
            for v in vks[:-1]:
                if v: _key_event(v, False); time.sleep(0.01)
            if vks[-1]: _press_vk(vks[-1])
            for v in reversed(vks[:-1]):
                if v: time.sleep(0.01); _key_event(v, True)
            return True, f"pressed {k}"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    # -- apps --------------------------------------------------------------
    _APP_ALIASES = {
        "notepad": "notepad.exe", "calculator": "calc.exe", "calc": "calc.exe",
        "explorer": "explorer.exe", "file explorer": "explorer.exe",
        "cmd": "cmd.exe", "command prompt": "cmd.exe",
        "powershell": "powershell.exe", "paint": "mspaint.exe",
        "wordpad": "write.exe", "task manager": "taskmgr.exe",
        "control panel": "control.exe", "settings": "ms-settings:",
        "edge": "msedge.exe", "microsoft edge": "msedge.exe",
        "chrome": "chrome.exe", "google chrome": "chrome.exe",
        "firefox": "firefox.exe", "browser": "msedge.exe",
    }

    def _start_menu_apps(self):
        """name -> .lnk path for everything in the Start Menu."""
        roots = [os.path.join(os.environ.get("APPDATA", ""),
                              r"Microsoft\Windows\Start Menu\Programs"),
                 os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"),
                              r"Microsoft\Windows\Start Menu\Programs")]
        found = {}
        for root in roots:
            if not root or not os.path.isdir(root): continue
            for dirpath, _dirs, files in os.walk(root):
                for fn in files:
                    if fn.lower().endswith(".lnk"):
                        found.setdefault(fn[:-4], os.path.join(dirpath, fn))
        return found

    def launch_app(self, app, activity=None):
        """Start an app by name, path, or Start Menu entry."""
        a = str(app).strip().strip('"')
        if not a: return False, "no app given"
        if a.lower() in self._APP_ALIASES:
            a = self._APP_ALIASES[a.lower()]
        if a.lower().endswith((".exe", ".bat", ".cmd", ".msc")) and _which(a):
            target = _which(a)
        else:
            target = _which(a) or None
        try:
            if target:
                subprocess.Popen([target], cwd=os.path.dirname(target) or None,
                                 creationflags=_NO_WINDOW)
                return True, f"launched {app}"
            if os.path.exists(a):
                os.startfile(a)
                return True, f"launched {a}"
            lnk = self._start_menu_apps().get(a)
            if lnk is None:
                low = a.lower()
                for name, path in self._start_menu_apps().items():
                    if name.lower() == low or low in name.lower():
                        lnk = path; break
            if lnk:
                os.startfile(lnk)
                return True, f"launched {os.path.basename(lnk)[:-4]}"
            os.startfile(a)                      # let ShellExecute resolve it
            return True, f"launched {a}"
        except Exception as e:
            try:
                subprocess.Popen(["cmd", "/c", "start", "", a],
                                 creationflags=_NO_WINDOW)
                return True, f"launched {a}"
            except Exception:
                return False, f"could not launch {app!r}: {type(e).__name__}: {e}"

    def _img_running(self, img):
        """True when a process with that image name is still alive."""
        try:
            r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {img}", "/NH"],
                               capture_output=True, text=True, timeout=15,
                               creationflags=_NO_WINDOW)
            return img.lower() in (r.stdout or "").lower()
        except Exception:
            return False

    def force_stop(self, app):
        """Close an app: graceful WM_CLOSE first, then force if it lingers."""
        name = str(app).strip().strip('"')
        if name.lower().endswith(".exe"): name = name[:-4]
        img = name + ".exe"
        try:
            r = subprocess.run(["taskkill", "/IM", img], capture_output=True, text=True,
                               timeout=20, creationflags=_NO_WINDOW)
            if r.returncode == 0:
                for _ in range(6):                     # up to ~1.5s to close cleanly
                    time.sleep(0.25)
                    if not self._img_running(img):
                        return True, (r.stdout or f"closed {img}").strip()
            r2 = subprocess.run(["taskkill", "/IM", img, "/F"], capture_output=True,
                                text=True, timeout=20, creationflags=_NO_WINDOW)
            if r2.returncode == 0 and not self._img_running(img):
                return True, (r2.stdout or f"force-closed {img}").strip()
            ok, out = _run_ps(
                f"Get-Process -Name {shq(name)} -ErrorAction Stop | "
                f"ForEach-Object {{ $_.CloseMainWindow() | Out-Null; "
                f"Start-Sleep -Milliseconds 400; if (-not $_.HasExited) {{ $_.Kill() }} }};"
                f"Write-Output 'closed {name}'", timeout=30)
            if ok and not self._img_running(img):
                return True, out.strip() or f"closed {name}"
            if self._img_running(img):
                return False, f"{img} is still running - could not close it"
            return False, (r2.stderr or r.stderr or "process not found").strip()
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def open_url(self, url):
        """Open a URL / URI scheme (http, mailto, ms-settings, ...)."""
        try:
            os.startfile(str(url))
            return True, f"opened {url}"
        except Exception as e:
            try:
                webbrowser.open(str(url))
                return True, f"opened {url}"
            except Exception:
                return False, f"{type(e).__name__}: {e}"

    def list_packages(self):
        """List installed applications (Start Menu entries + registry)."""
        import winreg
        names = set(self._start_menu_apps().keys())
        keys = [(winreg.HKEY_LOCAL_MACHINE,
                 r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE,
                 r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_CURRENT_USER,
                 r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")]
        for hive, path in keys:
            try:
                root = winreg.OpenKey(hive, path)
            except Exception:
                continue
            try:
                n = winreg.QueryInfoKey(root)[0]
            except Exception:
                continue
            for i in range(n):
                try:
                    sub = winreg.OpenKey(root, winreg.EnumKey(root, i))
                    dn = winreg.QueryValueEx(sub, "DisplayName")[0]
                    try:
                        if winreg.QueryValueEx(sub, "SystemComponent")[0] == 1: continue
                    except Exception:
                        pass
                    if dn and str(dn).strip(): names.add(str(dn).strip())
                except Exception:
                    continue
        return sorted(names, key=lambda s: s.lower())

    def home(self):
        """Open File Explorer at the user's home folder."""
        try:
            os.startfile(os.path.expanduser("~"))
            return True, "opened File Explorer"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    # -- install / uninstall / app data -------------------------------------
    def install_app(self, path):
        """Install a local .msi / .exe / .msix / .appx package."""
        path = os.path.abspath(os.path.expanduser(str(path)))
        if not os.path.exists(path):
            return False, f"not found: {path}"
        low = path.lower()
        try:
            if low.endswith((".msix", ".appx", ".msixbundle", ".appxbundle")):
                ok, out = _run_ps(
                    f"Add-AppxPackage -Path {shq(path)} -ErrorAction Stop;"
                    f"Write-Output 'installed {os.path.basename(path)}'", timeout=600)
                return ok, (out or "Add-AppxPackage finished").strip()
            if low.endswith((".msi", ".exe", ".msu")):
                os.startfile(path)
                return True, f"installer started: {path}"
            return False, (f"unsupported installer: {path} "
                           f"(expected .msi, .exe, .msix or .appx)")
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def _uninstall_entries(self):
        """DisplayName -> UninstallString from the registry."""
        import winreg
        out = {}
        keys = [(winreg.HKEY_LOCAL_MACHINE,
                 r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE,
                 r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_CURRENT_USER,
                 r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")]
        for hive, path in keys:
            try:
                root = winreg.OpenKey(hive, path)
            except Exception:
                continue
            for i in range(winreg.QueryInfoKey(root)[0]):
                try:
                    sub = winreg.OpenKey(root, winreg.EnumKey(root, i))
                    dn = str(winreg.QueryValueEx(sub, "DisplayName")[0])
                    cmd = str(winreg.QueryValueEx(sub, "QuietUninstallString")[0])
                except Exception:
                    try:
                        cmd = str(winreg.QueryValueEx(sub, "UninstallString")[0])
                    except Exception:
                        continue
                if dn: out.setdefault(dn, cmd)
        return out

    def uninstall_app(self, package):
        """Run the registered uninstaller for an installed app."""
        name = str(package).strip()
        entries = self._uninstall_entries()
        hit = None
        for dn in entries:
            if dn.lower() == name.lower(): hit = dn; break
        if hit is None:
            for dn in entries:
                if name.lower() in dn.lower(): hit = dn; break
        if hit is None:
            return False, f"no installed app matching {name!r}"
        cmd = entries[hit]
        if not cmd:
            return False, f"no uninstall command registered for {hit!r}"
        try:
            subprocess.Popen(["cmd", "/c", cmd], creationflags=_NO_WINDOW)
            return True, f"uninstaller started for {hit!r}"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def clear_app_data(self, package):
        """Delete an app's per-user data folders."""
        name = str(package).strip()
        roots = [os.environ.get("LOCALAPPDATA"), os.environ.get("APPDATA"),
                 os.environ.get("PROGRAMDATA")]
        removed = []
        for root in roots:
            if not root: continue
            for cand in (os.path.join(root, name),
                         os.path.join(root, "Packages", name)):
                if os.path.isdir(cand):
                    try:
                        shutil.rmtree(cand)
                        removed.append(cand)
                    except Exception as e:
                        return False, f"could not remove {cand}: {type(e).__name__}: {e}"
        if not removed:
            return False, f"no data folders found for {name!r}"
        return True, "removed: " + "; ".join(removed)

    # -- accessibility tree (Windows UI Automation) -------------------------
    def ui_dump(self):
        """Dump the foreground window's accessibility tree, one element per line.

        Format (same shape as the macOS build):
        ``ROLE|title|value|{x, y}|{w, h}|enabled``
        """
        els = win_ax_elements()
        if not els:
            return ""
        lines = []
        for e in els:
            lines.append(f"{e['role']}|{e['title']}|{e['value']}|"
                         f"{{{e['x']}, {e['y']}}}|{{{e['w']}, {e['h']}}}|"
                         f"{'true' if e.get('enabled', True) else 'false'}")
        return "\n".join(lines)

    def find_elements(self, text=None, resource_id=None, class_name=None, package=None):
        """Find UI Automation elements matching text / id / control type.

        Returns the same list-of-dicts shape the macOS build used, so
        ``click_element`` and ``wait_for_element`` in brain.py work unchanged.
        """
        els = win_ax_elements()
        results = []
        for e in els:
            role = e.get("role", "")
            title = e.get("title", "")
            value = e.get("value", "")
            raw = str(e.get("raw", "")) or role
            if text is not None:
                hay = (title + " " + value).lower()
                if str(text).lower() not in hay: continue
            if resource_id is not None:
                if str(resource_id).lower() not in (e.get("id", "") + " " + value).lower():
                    continue
            if class_name:
                cn = str(class_name).lower()
                if cn not in role.lower() and cn not in raw.lower():
                    continue
            px, py, sw, sh = e.get("x", 0), e.get("y", 0), e.get("w", 0), e.get("h", 0)
            cx, cy = px + sw // 2, py + sh // 2
            results.append({
                "text": title, "resource_id": e.get("id", "") or value,
                "class": role, "package": "Windows", "content_desc": value,
                "bounds": (px, py, px + sw, py + sh), "center": (cx, cy),
                "clickable": role in _CLICKABLE_ROLES,
                "enabled": bool(e.get("enabled", True)),
            })
        return results

    def click_element(self, text=None, resource_id=None, class_name=None, index=0):
        matches = self.find_elements(text=text, resource_id=resource_id, class_name=class_name)
        if not matches:
            return False, f"no element matching text={text!r} role={class_name!r}"
        if index >= len(matches):
            return False, f"only {len(matches)} matches, wanted index {index}"
        el = matches[index]; cx, cy = el["center"]
        ok, msg = self.tap(cx, cy)
        label = el["text"] or el["resource_id"] or el["class"] or "element"
        return ok, f"clicked {label[:40]!r} at ({cx},{cy})"

    def notify_all(self, text, title="ARIA"):
        """Windows notification (balloon tip via the shell notification area)."""
        b64t = base64.b64encode(str(title).encode("utf-8")).decode("ascii")
        b64m = base64.b64encode(str(text).encode("utf-8")).decode("ascii")
        script = (
            "Add-Type -AssemblyName System.Windows.Forms;"
            "Add-Type -AssemblyName System.Drawing;"
            f"$t=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64t}'));"
            f"$m=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64m}'));"
            "$n=New-Object System.Windows.Forms.NotifyIcon;"
            "$n.Icon=[System.Drawing.SystemIcons]::Information;"
            "$n.BalloonTipTitle=$t;$n.BalloonTipText=$m;$n.Visible=$true;"
            "$n.ShowBalloonTip(8000);Start-Sleep -Milliseconds 8500;"
            "$n.Visible=$false;$n.Dispose()")
        try:
            enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
            subprocess.Popen([_ps_exe(), "-NoProfile", "-NonInteractive", "-WindowStyle",
                              "Hidden", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                             creationflags=_NO_WINDOW,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True, "notification shown"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def wait(self, seconds):
        time.sleep(float(seconds))
        return True, f"waited {seconds}s"

    def read_screen(self):
        """Return all text visible on screen: screenshot OCR + UIA tree text."""
        parts = []
        try:
            png = self.screenshot_bytes()
            if png:
                t = win_ocr(png)
                if t: parts.append(t.strip())
        except Exception:
            pass
        try:
            for m in self.find_elements():
                t = (m.get("text") or m.get("resource_id") or "").strip()
                if t and t not in parts: parts.append(t)
        except Exception:
            pass
        return "\n".join(p for p in parts if p).strip()

    # -- system info / control ---------------------------------------------
    def battery_status(self):
        """Battery / power status from the Win32 power API."""
        try:
            st = _power_status()
            if not st: return False, "no battery / power information available"
            percent, ac, _flag, secs = st
            pct = "unknown" if percent == 255 else f"{percent}%"
            line = f"{pct} - {'plugged in (AC)' if ac else 'on battery'}"
            if secs and secs != -1 and not ac:
                line += f" - {secs // 3600}h{(secs % 3600) // 60:02d}m remaining"
            return True, line
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def storage_status(self):
        """Disk usage for the system drive."""
        try:
            drive = os.environ.get("SystemDrive", "C:") + "\\"
            u = shutil.disk_usage(drive)
            free_gb, total_gb = u.free / 1024 ** 3, u.total / 1024 ** 3
            used_gb = total_gb - free_gb
            pct = (used_gb / total_gb * 100) if total_gb else 0
            return True, (f"{drive} {used_gb:.1f} GB used / {total_gb:.1f} GB total "
                          f"({pct:.0f}% used, {free_gb:.1f} GB free)")
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def wifi_status(self):
        """Wi-Fi connection details from netsh."""
        try:
            r = subprocess.run(["netsh", "wlan", "show", "interfaces"],
                               capture_output=True, text=True, timeout=15,
                               creationflags=_NO_WINDOW)
            out = (r.stdout or "").strip()
            if r.returncode != 0 or not out:
                return False, (r.stderr or out or "Wi-Fi adapter not available").strip()
            return True, out
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def wifi_toggle(self, on=True):
        """Turn the Wi-Fi radio on/off (needs an admin-enabled radio service)."""
        state = "On" if on else "Off"
        script = (
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            "try {"
            "  Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
            "  $null=[Windows.Devices.Radios.Radio,Windows.Foundation,ContentType=WindowsRuntime];"
            "  $null=[Windows.Devices.Radios.RadioState,Windows.Foundation,ContentType=WindowsRuntime];"
            "  $asTask=([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {"
            "    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and "
            "    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0];"
            "  function Await($op,$t){ $m=$asTask.MakeGenericMethod($t); $k=$m.Invoke($null,@($op));"
            "    $k.Wait(-1)|Out-Null; $k.Result };"
            "  $req=[Windows.Devices.Radios.Radio]::RequestAccessAsync();"
            "  $access=Await $req ([Windows.Devices.Radios.RadioAccessStatus]);"
            "  if ($access -ne 'Allowed') { Write-Output ('radio access: ' + $access); exit 3 };"
            "  $radios=Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) "
            "([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]);"
            "  $wifi=$radios | Where-Object { $_.Kind.ToString() -eq 'WiFi' } | Select-Object -First 1;"
            "  if ($null -eq $wifi) { Write-Output 'no Wi-Fi radio found'; exit 4 };"
            "  $op=$wifi.SetStateAsync([Windows.Devices.Radios.RadioState]::" + state + ");"
            "  $res=Await $op ([Windows.Devices.Radios.RadioStateChangeStatus]);"
            "  Write-Output ('wifi ' + $res.ToString());"
            "} catch { Write-Output ('wifi toggle failed: ' + $_.Exception.Message); exit 1 }")
        ok, out = _run_ps(script, timeout=45)
        return ok, (out or "wifi toggle returned nothing").strip()

    def volume_get(self):
        """Current master output volume (0-100)."""
        ok, out = _run_ps(_PS_AUDIO_SCRIPT
                          + "\nWrite-Output ('ARIA_VOLUME=' + [int][math]::Round($aria.Level*100))",
                          timeout=45)
        if not ok: return False, out
        for line in str(out).splitlines():
            if line.startswith("ARIA_VOLUME="):
                try: return True, f"{int(line.split('=', 1)[1].strip())}%"
                except Exception: break
        return False, out or "could not read the volume"

    def volume_set(self, level):
        """Set the master output volume (0-100)."""
        pct = max(0, min(100, int(level)))
        ok, out = _run_ps(_PS_AUDIO_SCRIPT + f"\n$aria.SetLevel({pct / 100.0})\n"
                          f"Write-Output ('volume set to {pct}')", timeout=45)
        if ok: return True, f"volume set to {pct}%"
        # fall back to the volume keys (each press is 2%)
        if _user32:
            try:
                for _ in range(50): _press_vk(0xAE, 0.005)
                for _ in range(int(round(pct / 2.0))): _press_vk(0xAF, 0.005)
                return True, f"volume set to ~{pct}% (via volume keys)"
            except Exception as e:
                return False, f"{type(e).__name__}: {e}"
        return False, out

    def mute(self, on=True):
        """Mute / unmute the default output device."""
        flag = "$true" if on else "$false"
        ok, out = _run_ps(_PS_AUDIO_SCRIPT + "\n$aria.SetMute(" + flag + ")\n"
                          + "Write-Output ('muted' if " + flag + " else 'unmuted')", timeout=45)
        return ok, (out or "mute toggled").strip()

    def brightness_get(self):
        """Display brightness (0-100) where the hardware exposes it."""
        ok, out = _run_ps(
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            "try { $b=(Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness "
            "-ErrorAction Stop | Select-Object -First 1).CurrentBrightness; "
            "Write-Output $b } catch { Write-Output ('unavailable: ' + $_.Exception.Message); exit 1 }",
            timeout=45)
        if not ok: return False, out
        line = str(out).strip().splitlines()[0] if str(out).strip() else ""
        try: return True, f"{int(line)}%"
        except Exception: return False, out or "brightness not readable"

    def brightness_set(self, level):
        """Set display brightness (accepts 0-100 or 0.0-1.0)."""
        try: v = float(level)
        except Exception: return False, f"bad level: {level!r}"
        pct = int(round(v * 100)) if 0.0 <= v <= 1.0 else int(round(v))
        pct = max(0, min(100, pct))
        ok, out = _run_ps(
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            "try { (Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightnessMethods "
            f"-ErrorAction Stop | Select-Object -First 1).WmiSetBrightness(1,{pct}); "
            f"Write-Output 'brightness set to {pct}' }} "
            "catch { Write-Output ('unavailable: ' + $_.Exception.Message); exit 1 }",
            timeout=45)
        return ok, (out or "").strip()

    def lock_screen(self):
        """Lock the workstation."""
        if not _user32: return False, "Win32 not available"
        try:
            res = _user32.LockWorkStation()
            return bool(res), "screen locked" if res else "LockWorkStation failed"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def unlock_screen(self):
        return False, ("Windows unlock cannot be scripted - type the password/PIN "
                       "at the lock screen.")

    def wake_screen(self):
        """Nudge the display awake with a tiny relative mouse move."""
        if not _user32: return False, "Win32 not available"
        try:
            _mouse_event(0x0001, 1, 0); time.sleep(0.05); _mouse_event(0x0001, -1, 0)
            return True, "display woken"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def power_action(self, mode="normal"):
        """Restart or shut down the PC ('normal' = restart, 'shutdown')."""
        flag = {"normal": "/r", "restart": "/r", "reboot": "/r",
                "shutdown": "/s", "poweroff": "/s"}.get(str(mode).lower())
        if not flag:
            return False, f"unknown mode: {mode}"
        try:
            subprocess.Popen(["shutdown", flag, "/t", "0"])
            return True, "restart initiated" if flag == "/r" else "shutdown initiated"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def clipboard_get(self):
        txt = win_clipboard_get()
        return True, txt

    def clipboard_set(self, text):
        ok = win_clipboard_set(text)
        return ok, "clipboard set" if ok else "could not write to the clipboard"

    def speak(self, text):
        """Speak text aloud with the built-in Windows SAPI voice."""
        b64 = base64.b64encode(str(text).encode("utf-8")).decode("ascii")
        script = (
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            f"$t=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}'));"
            "Add-Type -AssemblyName System.Speech;"
            "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
            "$s.Speak($t);$s.Dispose()")
        return _run_ps(script, timeout=180)

    # -- Android-only helpers kept as honest no-ops -----------------------
    def pair_wireless(self, pair_port, code):
        return False, "Wireless ADB pairing is Android-only and not available on Windows."

    def connect_wireless(self, connect_port=5555):
        return False, "Wireless ADB connect is Android-only and not available on Windows."

    def __repr__(self):
        return (f"<WindowsDevice mode={self.mode} model={self.info.get('model', '?')!r} "
                f"windows={self.info.get('os', '?')!r}>")


# `MacDevice` is kept as an alias so older imports keep working.
MacDevice = WindowsDevice


def _vk_for_char(ch):
    """Virtual-key code for a punctuation character (0 when unmappable)."""
    try:
        res = _user32.VkKeyScanW(_ct.c_wchar(ch))
        return res & 0xFF if res != -1 else 0
    except Exception:
        return 0


class _POWERSTATUS(_ct.Structure):
    _fields_ = [("ACLineStatus", _wt.BYTE), ("BatteryFlag", _wt.BYTE),
                ("BatteryLifePercent", _wt.BYTE), ("SystemStatusFlag", _wt.BYTE),
                ("BatteryLifeTime", _wt.DWORD), ("BatteryFullLifeTime", _wt.DWORD)]


def _power_status():
    """(percent, ac_online, battery_flag, seconds_left) or None."""
    if not _kernel32: return None
    try:
        st = _POWERSTATUS()
        if not _kernel32.GetSystemPowerStatus(_ct.byref(st)): return None
        return (int(st.BatteryLifePercent), bool(st.ACLineStatus), int(st.BatteryFlag),
                int(st.BatteryLifeTime))
    except Exception:
        return None


class _MEMORYSTATUSEX(_ct.Structure):
    _fields_ = [("dwLength", _wt.DWORD), ("dwMemoryLoad", _wt.DWORD),
                ("ullTotalPhys", _ct.c_ulonglong), ("ullAvailPhys", _ct.c_ulonglong),
                ("ullTotalPageFile", _ct.c_ulonglong), ("ullAvailPageFile", _ct.c_ulonglong),
                ("ullTotalVirtual", _ct.c_ulonglong), ("ullAvailVirtual", _ct.c_ulonglong),
                ("ullAvailExtendedVirtual", _ct.c_ulonglong)]


def _total_memory_gb():
    if not _kernel32: return 0.0
    try:
        m = _MEMORYSTATUSEX()
        m.dwLength = _ct.sizeof(_MEMORYSTATUSEX)
        if not _kernel32.GlobalMemoryStatusEx(_ct.byref(m)): return 0.0
        return m.ullTotalPhys / float(1024 ** 3)
    except Exception:
        return 0.0


# Core Audio master volume via COM (built into every Windows since Vista)
_PS_AUDIO_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
public class MMDeviceEnumeratorCom { }

[ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"),
 InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IMMDeviceEnumerator {
    int EnumAudioEndpoints(int dataFlow, int stateMask, out IntPtr devices);
    int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice device);
}

[ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"),
 InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IMMDevice {
    int Activate(ref Guid iid, int clsCtx, IntPtr activationParams,
                 [MarshalAs(UnmanagedType.IUnknown)] out object iface);
}

[ComImport, Guid("5CDF2C82-841E-4546-9722-0CF74078229A"),
 InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IAudioEndpointVolume {
    int RegisterControlChangeNotify(IntPtr pNotify);
    int UnregisterControlChangeNotify(IntPtr pNotify);
    int GetChannelCount(out uint pnChannelCount);
    int SetMasterVolumeLevel(float fLevelDB, ref Guid pguidEventContext);
    int SetMasterVolumeLevelScalar(float fLevel, ref Guid pguidEventContext);
    int GetMasterVolumeLevel(out float pfLevelDB);
    int GetMasterVolumeLevelScalar(out float pfLevel);
    int SetChannelVolumeLevel(uint nChannel, float fLevelDB, ref Guid pguidEventContext);
    int SetChannelVolumeLevelScalar(uint nChannel, float fLevel, ref Guid pguidEventContext);
    int GetChannelVolumeLevel(uint nChannel, out float pfLevelDB);
    int GetChannelVolumeLevelScalar(uint nChannel, out float pfLevel);
    int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, ref Guid pguidEventContext);
    int GetMute([MarshalAs(UnmanagedType.Bool)] out bool pbMute);
}

public class AriaAudio {
    private IAudioEndpointVolume ep;

    public AriaAudio() {
        var enumerator = (IMMDeviceEnumerator)(new MMDeviceEnumeratorCom());
        IMMDevice dev;
        int hr = enumerator.GetDefaultAudioEndpoint(0, 1, out dev);
        if (hr != 0) throw new COMException("no audio endpoint", hr);
        Guid iid = typeof(IAudioEndpointVolume).GUID;
        object o;
        hr = dev.Activate(ref iid, 23, IntPtr.Zero, out o);
        if (hr != 0) throw new COMException("activate failed", hr);
        ep = (IAudioEndpointVolume)o;
    }

    public float Level {
        get { float v; ep.GetMasterVolumeLevelScalar(out v); return v; }
    }

    public void SetLevel(double level) {
        Guid g = Guid.Empty;
        ep.SetMasterVolumeLevelScalar((float)level, ref g);
    }

    public void SetMute(bool on) {
        Guid g = Guid.Empty;
        ep.SetMute(on, ref g);
    }
}
'@
$aria = New-Object AriaAudio
"""


# SESSIONS + HISTORY
# ============================================================================
class Session:
    def __init__(self, sid, title="", agent="", messages=None):
        self.id = sid; self.title = title or "New chat"; self.agent = agent
        self.messages = list(messages or [])
        self.created = datetime.now().isoformat(timespec="seconds")
        self.updated = self.created
        self.last_run_incomplete = False
        self.attachments = []

    def to_dict(self):
        return {"id": self.id, "title": self.title, "agent": self.agent,
                "messages": self.messages[-80:], "created": self.created,
                "updated": self.updated, "last_run_incomplete": self.last_run_incomplete,
                "attachments": self.attachments[-30:]}

    @classmethod
    def from_dict(cls, d):
        s = cls(d.get("id", ""), d.get("title", ""), d.get("agent", ""), d.get("messages") or [])
        s.created = d.get("created", s.created); s.updated = d.get("updated", s.updated)
        s.last_run_incomplete = bool(d.get("last_run_incomplete", False))
        s.attachments = list(d.get("attachments") or [])
        return s

    def add(self, role, content):
        self.messages.append({"role": role, "content": content or "",
                              "ts": datetime.now().isoformat(timespec="seconds")})
        if len(self.messages) > 80: self.messages = self.messages[-80:]
        self.updated = datetime.now().isoformat(timespec="seconds")

    def preview(self):
        for m in reversed(self.messages):
            if m.get("role") == "user" and (m.get("content") or "").strip():
                return " ".join(str(m["content"]).split())[:60]
        return ""

class SessionStore:
    def __init__(self):
        self.sessions = {}; self.order = []; self.current_id = ""
        self.lock = threading.RLock(); self._load()
        if not self.order: self.create("Main")

    def _load(self):
        if not os.path.exists(SESSIONS_FILE): return
        try: data = json.load(open(SESSIONS_FILE, encoding="utf-8"))
        except Exception: return
        if not isinstance(data, dict): return
        self.current_id = data.get("current") or ""
        for d in (data.get("sessions") or []):
            try:
                s = Session.from_dict(d)
                if s.id: self.sessions[s.id] = s; self.order.append(s.id)
            except Exception: pass
        if self.current_id not in self.sessions:
            self.current_id = self.order[0] if self.order else ""

    def save(self):
        with self.lock:
            payload = {"current": self.current_id,
                        "sessions": [self.sessions[i].to_dict() for i in self.order if i in self.sessions]}
            try: atomic_write_json(SESSIONS_FILE, payload)
            except Exception as e: logging.warning(f"session save: {e}")

    def create(self, title="", agent=""):
        sid = safe_filename(datetime.now().strftime("s%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6])
        s = Session(sid, title or "New chat", agent)
        with self.lock: self.sessions[sid] = s; self.order.append(sid); self.current_id = sid
        self.save(); return s

    def current(self): return self.sessions.get(self.current_id)
    def switch(self, sid):
        if sid in self.sessions: self.current_id = sid; self.save(); return True
        return False
    def rename(self, sid, title):
        s = self.sessions.get(sid)
        if not s: return False
        s.title = (title or "").strip() or "Untitled"; self.save(); return True
    def delete(self, sid):
        with self.lock:
            if sid not in self.sessions: return False
            self.sessions.pop(sid, None)
            if sid in self.order: self.order.remove(sid)
            if self.current_id == sid: self.current_id = self.order[0] if self.order else ""
        if not self.order: self.create("Main")
        self.save(); return True
    def list_all(self): return [self.sessions[i] for i in self.order if i in self.sessions]

class HistoryStore:
    MAX = 300
    def __init__(self):
        self.entries = []; self._load()
    def _load(self):
        if os.path.exists(HISTORY_FILE):
            try: self.entries = json.load(open(HISTORY_FILE, encoding="utf-8"))[-self.MAX:]
            except Exception: pass
    def add(self, agent, command, success):
        self.entries.append({"agent": agent, "command": command, "success": success,
                             "ts": datetime.now().isoformat(timespec="seconds")})
        if len(self.entries) > self.MAX: self.entries = self.entries[-self.MAX:]
        try: atomic_write_json(HISTORY_FILE, self.entries)
        except Exception: pass
    def recent(self, limit=20): return list(reversed(self.entries[-limit:]))

# ============================================================================
# LEARNING STORE (AI BRAIN IMPROVEMENTS)
# ============================================================================
class LearningStore:
    def __init__(self):
        self.learnings = {}; self.lock = threading.Lock(); self._load()
    def _load(self):
        if os.path.exists(LEARNINGS_FILE):
            try: self.learnings = json.load(open(LEARNINGS_FILE, encoding="utf-8"))
            except Exception: self.learnings = {}
    def save(self):
        try: atomic_write_json(LEARNINGS_FILE, self.learnings)
        except Exception as e: logging.warning(f"learnings save: {e}")
    @staticmethod
    def _signature(agent, inp):
        return hashlib.sha256(f"{agent}::{inp.lower().strip()}".encode()).hexdigest()[:16]
    @staticmethod
    def _words(s): return set(re.findall(r"[a-z0-9]{3,}", s.lower()))

    def record_success(self, agent, user_input, tool_sequence, summary):
        if not tool_sequence or not summary: return
        key = self._signature(agent, user_input)
        entry = {"agent": agent, "input": user_input[:200],
                 "tools": [{"name": t.get("name"), "args": t.get("args") or {}, "ok": t.get("ok")}
                           for t in tool_sequence[:25]],
                 "summary": summary[:600],
                 "ts": datetime.now().isoformat(timespec="seconds"), "use_count": 1}
        with self.lock:
            if key in self.learnings:
                old = self.learnings[key]
                old["tools"] = entry["tools"]; old["summary"] = entry["summary"]
                old["ts"] = entry["ts"]; old["use_count"] = old.get("use_count", 1) + 1
            else:
                self.learnings[key] = entry
            if len(self.learnings) > 200:
                items = sorted(self.learnings.items(), key=lambda kv: kv[1].get("ts", ""))
                for k, _ in items[:len(self.learnings) - 200]:
                    self.learnings.pop(k, None)
            self.save()

    def find_similar(self, agent, user_input, max_results=3):
        words = self._words(user_input)
        if not words: return []
        scored = []
        with self.lock:
            for entry in self.learnings.values():
                if entry.get("agent") != agent: continue
                ew = self._words(entry.get("input", ""))
                if not ew: continue
                overlap = len(words & ew) / max(len(words), 1)
                if overlap >= 0.35:
                    scored.append((overlap + entry.get("use_count", 1) * 0.02, entry))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [dict(e) for _, e in scored[:max_results]]

    def all(self):
        with self.lock:
            return sorted(self.learnings.values(), key=lambda e: e.get("ts", ""), reverse=True)

    def remove(self, key):
        with self.lock:
            if key in self.learnings:
                self.learnings.pop(key, None); self.save(); return True
        return False

# ============================================================================
# ATTACHMENT STORE
# ============================================================================
class AttachmentStore:
    def __init__(self):
        self.dir = ATTACHMENTS_DIR
        os.makedirs(self.dir, exist_ok=True)
        self.index = {}; self._load_index()
    def _index_path(self): return os.path.join(self.dir, "index.json")
    def _load_index(self):
        if os.path.exists(self._index_path()):
            try: self.index = json.load(open(self._index_path(), encoding="utf-8"))
            except Exception: self.index = {}
    def _save_index(self):
        try: atomic_write_json(self._index_path(), self.index)
        except Exception as e: logging.warning(f"attachment index: {e}")
    def add(self, name, mime, data):
        att_id = uuid.uuid4().hex[:12]
        safe = safe_filename(name)
        path = os.path.join(self.dir, f"{att_id}__{safe}")
        with open(path, "wb") as f: f.write(data)
        meta = {"id": att_id, "name": name, "path": path,
                "mime": mime or "application/octet-stream", "size": len(data),
                "ts": datetime.now().isoformat(timespec="seconds")}
        self.index[att_id] = meta; self._save_index(); return meta
    def get(self, att_id): return self.index.get(att_id)
    def list(self): return sorted(self.index.values(), key=lambda m: m.get("ts", ""), reverse=True)
    def delete(self, att_id):
        meta = self.index.pop(att_id, None)
        if not meta: return False
        try: os.remove(meta["path"])
        except Exception: pass
        self._save_index(); return True
    def read_text(self, att_id, max_chars=8000):
        meta = self.get(att_id)
        if not meta: return False, f"attachment '{att_id}' not found"
        try:
            data = open(meta["path"], encoding="utf-8", errors="replace").read()
            return True, data[:max_chars] + ("…" if len(data) > max_chars else "")
        except Exception as e: return False, str(e)
    def read_bytes(self, att_id):
        meta = self.get(att_id)
        if not meta: return False, b"", ""
        try: return True, open(meta["path"], "rb").read(), meta.get("mime", "")
        except Exception: return False, b"", ""
# MCP CONFIG MANAGER
# ============================================================================
class MCPManager:
    def __init__(self):
        self.servers = []; self._load()
    def _load(self):
        if os.path.exists(MCP_FILE):
            try:
                data = json.load(open(MCP_FILE, encoding="utf-8"))
                if isinstance(data, dict) and "servers" in data: self.servers = data["servers"]
                elif isinstance(data, list): self.servers = data
            except Exception: self.servers = []
    def save(self):
        try: atomic_write_json(MCP_FILE, {"servers": self.servers})
        except Exception as e: logging.warning(f"mcp save: {e}")
    def add(self, name, command, args=None, env=None):
        entry = {"name": name, "command": command, "args": args or [],
                 "env": env or {}, "enabled": True}
        self.servers.append(entry); self.save()
        self._procs_cache = {}
        return entry
    def remove(self, name):
        before = len(self.servers)
        self.servers = [s for s in self.servers if s.get("name") != name]
        if len(self.servers) < before: self.save(); return True
        return False
    def update(self, name, **kw):
        for s in self.servers:
            if s.get("name") == name:
                s.update(kw); self.save(); self._procs_cache = {}; return True
        return False
    def list(self): return list(self.servers)

    # ---------- MCP stdio client (tools/list + tools/call) ----------
    # Minimal newline-delimited JSON-RPC 2.0 client. Servers are spawned lazily
    # on first use and kept alive for the process lifetime. Failures are
    # swallowed -> an unreachable server simply contributes zero tools.
    def _procs(self):
        d = getattr(self, "_procs_cache", None)
        if d is None:
            d = {}; self._procs_cache = d
        return d

    def _rpc(self, srv, method, params=None, timeout=25):
        import subprocess as _sp
        name = srv.get("name", "")
        procs = self._procs()
        ent = procs.get(name)
        if ent is None or ent["proc"].poll() is not None:
            cmd = [srv.get("command", "")] + list(srv.get("args") or [])
            env = dict(os.environ); env.update(srv.get("env") or {})
            proc = _sp.Popen(cmd, stdin=_sp.PIPE, stdout=_sp.PIPE,
                             stderr=_sp.DEVNULL, text=True, bufsize=1, env=env)
            ent = {"proc": proc, "id": 0, "lock": threading.Lock()}
            procs[name] = ent
            # initialize handshake
            ent["id"] += 1
            init = {"jsonrpc": "2.0", "id": ent["id"], "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                               "clientInfo": {"name": "aria", "version": "2.0.1"}}}
            proc.stdin.write(json.dumps(init) + "\n"); proc.stdin.flush()
            proc.stdout.readline()   # init response (ignored)
            proc.stdin.write(json.dumps({"jsonrpc": "2.0",
                "method": "notifications/initialized"}) + "\n"); proc.stdin.flush()
        with ent["lock"]:
            ent["id"] += 1
            rid = ent["id"]
            proc = ent["proc"]
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": rid,
                                         "method": method,
                                         "params": params or {}}) + "\n")
            proc.stdin.flush()
            end = time.time() + timeout
            while time.time() < end:
                line = proc.stdout.readline()
                if not line: break
                try: msg = json.loads(line)
                except Exception: continue
                if msg.get("id") == rid:
                    if "error" in msg: raise RuntimeError(str(msg["error"]))
                    return msg.get("result") or {}
            raise TimeoutError(f"MCP '{name}' did not answer {method}")

    def tool_schemas(self):
        """Tool definitions exposed by every enabled MCP server."""
        out = []
        for srv in self.servers:
            if not srv.get("enabled", True): continue
            try:
                r = self._rpc(srv, "tools/list")
            except Exception as e:
                logging.warning(f"mcp tools/list {srv.get('name')}: {e}")
                continue
            for t in (r.get("tools") or []):
                tname = str(t.get("name") or "")
                if not tname: continue
                out.append(_s("mcp_" + tname,
                              f"[MCP:{srv.get('name')}] " + str(t.get("description", ""))[:300],
                              t.get("inputSchema", {}).get("properties") or {},
                              t.get("inputSchema", {}).get("required") or []))
        return out

    def call_tool(self, full_name, args):
        tname = full_name[4:] if full_name.startswith("mcp_") else full_name
        for srv in self.servers:
            if not srv.get("enabled", True): continue
            try:
                r = self._rpc(srv, "tools/call", {"name": tname, "arguments": args or {}})
                content = r.get("content") or []
                txt = "\n".join(str(c.get("text", "")) for c in content
                                 if isinstance(c, dict) and c.get("type") == "text")
                return (not r.get("isError", False)), (txt or json.dumps(r)[:4000])
            except Exception as e:
                last = e
                continue
        return False, f"MCP tool '{full_name}' failed: {getattr(last, 'args', last)}"
# PLUGINS
# ============================================================================
class Plugin:
    name = ""; description = ""
    schema = {"type": "object", "properties": {}, "required": []}
    def run(self, args): return False, "not implemented"

PLUGIN_README = """# Building ARIA Plugins

ARIA loads every `.py` file in the plugins folder. Each file must do ONE of:

## 1. Define a `register()` function that returns Plugin objects

    class MyPlugin:
        name = "my_tool"
        description = "What this tool does"
        schema = {
            "type": "object",
            "properties": {"arg1": {"type": "string", "description": "..."}},
            "required": ["arg1"],
        }
        def run(self, args):
            return True, f"echo: {args.get('arg1')}"

    def register():
        return [MyPlugin()]

## 2. Or define a module-level `TOOLS` list

    class HelloTool:
        name = "hello"
        description = "Say hello"
        schema = {"type": "object", "properties": {}, "required": []}
        def run(self, args):
            return True, "Hello from plugin!"

    TOOLS = [HelloTool()]

## Return values

`run(args)` must return a tuple `(ok: bool, result)`:

    return True, "success message"
    return False, "error message"

`result` can be a `str`, `dict`, `list` — anything JSON-serialisable.

## Special return values

- `{"_vision": {"b64": "...", "mime": "image/png", "summary": "..."}}`
  sends an image to the vision model (needs vision-capable model)
- `{"_visual": {"type": "chart", "chart_type": "bar", ...}}`
  renders an inline chart

## Testing

Save the file, click Reload in the Plugins modal, then ask ARIA to use it.
You can also ask ARIA to write plugins for you — it uses the `write_plugin` tool.
"""

class PluginManager:
    def __init__(self, dirs=None):
        self.dirs = dirs or [PLUGINS_DIR]
        self.by_name = {}; self.errors = []; self.files = {}
        self.load_all()
    def load_all(self):
        self.by_name = {}; self.errors = []; self.files = {}
        for d in self.dirs:
            if not os.path.isdir(d): continue
            for fn in sorted(os.listdir(d)):
                if not fn.endswith(".py") or fn.startswith("_"): continue
                try: self._load(os.path.join(d, fn))
                except Exception as e:
                    msg = f"{fn}: {type(e).__name__}: {e}"
                    self.errors.append(msg); logging.warning(f"plugin: {msg}")
    def _load(self, path):
        import importlib.util
        name = f"aria_plugin_{safe_filename(os.path.basename(path))}"
        spec = importlib.util.spec_from_file_location(name, path)
        if not spec or not spec.loader: raise ImportError("bad spec")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        reg = getattr(mod, "register", None)
        if callable(reg):
            for p in (reg() or []):
                p = self._coerce_plugin(p)
                if p is not None and p.name:
                    self.by_name[p.name] = p; self.files[p.name] = path
        for t in (getattr(mod, "TOOLS", None) or []):
            t = self._coerce_plugin(t)
            if t is not None and t.name:
                self.by_name[t.name] = t; self.files[t.name] = path
    def _coerce_plugin(self, p):
        """Accept Plugin subclasses AND plain duck-typed plugin objects.

        The README tells plugin authors they can write a plain class exposing
        name / description / schema / run(args).  Wrap those in a Plugin
        subclass so schemas() and call() work identically.
        """
        if p is None: return None
        if isinstance(p, Plugin): return p
        if not getattr(p, "name", "") or not callable(getattr(p, "run", None)):
            return None
        class _DuckPlugin(Plugin):
            def run(self, args, _p=p):
                return _p.run(args)
        w = _DuckPlugin()
        w.name = p.name
        w.description = getattr(p, "description", "")
        w.schema = getattr(p, "schema", None) or {"type": "object", "properties": {}, "required": []}
        return w
    def schemas(self):
        return [{"name": p.name, "description": p.description, "parameters": p.schema}
                for p in self.by_name.values()]
    def call(self, name, args):
        p = self.by_name.get(name)
        if not p: return False, f"plugin '{name}' not found"
        try: return p.run(args or {})
        except Exception as e: return False, f"{type(e).__name__}: {e}"
    def import_from_content(self, filename, content):
        if not filename.endswith(".py"): filename += ".py"
        safe = safe_filename(filename)
        path = os.path.join(PLUGINS_DIR, safe)
        try:
            with open(path, "w", encoding="utf-8") as f: f.write(content)
        except Exception as e: return False, f"write failed: {e}"
        self.load_all()
        return True, f"imported {safe} — {len(self.by_name)} plugin(s) loaded"
    def delete_plugin(self, name):
        path = self.files.get(name)
        if not path: return False, f"plugin '{name}' has no backing file"
        try: os.remove(path)
        except Exception as e: return False, f"remove failed: {e}"
        self.load_all()
        return True, f"deleted {name} — {len(self.by_name)} plugin(s) remaining"
    def get_plugin_source(self, name):
        path = self.files.get(name)
        if not path or not os.path.exists(path): return None
        try: return open(path, encoding="utf-8").read()
        except Exception: return None
    def list_files(self):
        if not os.path.isdir(PLUGINS_DIR): return []
        return sorted(f for f in os.listdir(PLUGINS_DIR)
                      if f.endswith(".py") and not f.startswith("_"))
# TOOL SCHEMAS
# ============================================================================
def _s(name, desc, props=None, required=None):
    return {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props or {},
                           "required": required or []}}
def _str(d): return {"type": "string", "description": d}
def _int(d, default=None):
    r = {"type": "integer", "description": d}
    if default is not None: r["default"] = default
    return r
def _bool(d, default=False): return {"type": "boolean", "description": d, "default": default}

WIN_TOOLS = [
    _s("shell", "Run a shell command in Windows PowerShell.",
       {"command": _str("Command"), "timeout": _int("Timeout seconds", 30)}, ["command"]),
    _s("device_info", "Get PC info: Windows version, CPU, RAM, disk, battery, tools.", {}),
    _s("battery_status", "Get battery level and charging status.", {}),
    _s("wifi_status", "Get Wi-Fi connection status.", {}),
    _s("screen_size", "Get screen size in pixels (WxH).", {}),
    _s("screenshot", "Take a screenshot and save it. Returns the path.",
       {"path": _str("Optional file path")}),
    _s("see_screen", "Take a screenshot and send it to the vision model.", {"max_width": _int("Max width", 1024)}),
    _s("view_image", "Load an image file and send it to the vision model.", {"path": _str("Image path")}, ["path"]),
    _s("ui_dump", "Get the front window UI Automation tree as text.", {}),
    _s("read_screen", "Take a screenshot and OCR it (built-in Windows OCR).", {}),
    _s("find_element", "Find UI elements matching text/resource-id/class.",
       {"text": _str("Text"), "resource_id": _str("Resource ID"), "class_name": _str("Class name")}),
    _s("wait_for_element", "Wait for an element with text to appear.",
       {"text": _str("Text"), "timeout": _int("Timeout", 15)}, ["text"]),
    _s("click_text", "Find text on screen and tap its center.",
       {"text": _str("Text"), "index": _int("Index", 0), "timeout": _int("Timeout", 5)}, ["text"]),
    _s("click_element", "Tap a UI element by resource-id or class.",
       {"resource_id": _str("ID"), "class_name": _str("Class"), "index": _int("Index", 0)}),
    _s("tap", "Tap at (x, y).", {"x": _int("X"), "y": _int("Y")}, ["x", "y"]),
    _s("swipe", "Swipe from (x1,y1) to (x2,y2).",
       {"x1": _int("Start X"), "y1": _int("Start Y"), "x2": _int("End X"), "y2": _int("End Y"),
        "duration": _int("Duration", 300)}, ["x1", "y1", "x2", "y2"]),
    _s("scroll", "Scroll the screen.",
       {"direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
        "amount": _int("Pixels", 600)}, ["direction"]),
    _s("long_press", "Long-press at (x, y).", {"x": _int("X"), "y": _int("Y")}, ["x", "y"]),
    _s("type_text", "Type text into the focused field.", {"text": _str("Text")}, ["text"]),
    _s("press_key", "Press a key. Names: return, enter, tab, esc, space, delete, up, down, left, right, "
                    "combos like ctrl+c or win+e, or a numeric Windows virtual-key code.",
       {"key": _str("Key name, combo or keycode")}, ["key"]),
    _s("home", "Open File Explorer at your home folder.", {}), _s("back", "Press Escape (go back / close a dialog).", {}),
    _s("recents", "Show open windows (Task View, Win+Tab).", {}), _s("wake_screen", "Wake the display.", {}),
    _s("lock_screen", "Lock the workstation (Win+L).", {}),
    _s("unlock_screen", "Cannot be scripted on Windows (needs the password/PIN at the lock screen).", {"pin": _str("Ignored")}),
    _s("launch_app", "Launch an app by name, path or Start Menu entry.",
       {"package": _str("App name"), "activity": _str("Ignored")}, ["package"]),
    _s("list_apps", "List installed applications (Start Menu + registry).", {}),
    _s("force_stop", "Quit an app.", {"package": _str("App name")}, ["package"]),
    _s("install_app", "Install a .msi/.exe/.msix/.appx from a local path.", {"path": _str("Path")}, ["path"]),
    _s("uninstall_app", "Run the registered uninstaller for an installed app.", {"package": _str("App name")}, ["package"]),
    _s("clear_app_data", "Delete an app's per-user data folders (AppData).", {"package": _str("App name")}, ["package"]),
    _s("send_sms", "Open Phone Link / your SMS app with a prefilled message.", {"number": _str("Number"), "message": _str("Message")}, ["number", "message"]),
    _s("send_whatsapp", "Open WhatsApp with a message.",
       {"message": _str("Message"), "contact": _str("Optional contact")}, ["message"]),
    _s("send_email", "Open your mail app with a draft.",
       {"to": _str("Recipient"), "subject": _str("Subject"), "body": _str("Body")}, ["to"]),
    _s("call_number", "Open your default calling app (tel: link).", {"number": _str("Number")}, ["number"]),
    _s("share_text", "Copy text to the clipboard.", {"text": _str("Text")}, ["text"]),
    _s("brightness_get", "Get display brightness (may be unavailable).", {}),
    _s("brightness_set", "Set display brightness (0-100; laptops only).", {"level": _int("Level", 128)}, ["level"]),
    _s("volume_set", "Set output volume (0-100).", {"level": _int("Level")}, ["level"]),
    _s("wifi_toggle", "Turn the Wi-Fi radio on/off.", {"on": _bool("True=on")}, ["on"]),
    _s("airplane_toggle", "Turn Wi-Fi off/on (closest Windows equivalent).", {"on": _bool("True=on")}, ["on"]),
    _s("reboot", "Restart or shut down the PC.", {"mode": {"type": "string", "enum": ["normal", "shutdown"]}}),
    _s("clipboard_get", "Get the clipboard.", {}),
    _s("clipboard_set", "Set the clipboard.", {"text": _str("Text")}, ["text"]),
    _s("notify", "Show a Windows notification.", {"title": _str("Title"), "text": _str("Text")}, ["text"]),
    _s("toast", "Show a Windows notification.", {"text": _str("Text")}, ["text"]),
    _s("tts_speak", "Speak text aloud with the built-in Windows voice (SAPI).", {"text": _str("Text")}, ["text"]),
    _s("vibrate", "Not supported on Windows (no vibration hardware).", {"duration": _int("ms", 500)}),
    _s("read_file", "Read a file.", {"path": _str("Path"), "max_chars": _int("Max chars", 8000)}, ["path"]),
    _s("write_file", "Write a file.", {"path": _str("Path"), "content": _str("Content")}, ["path", "content"]),
    _s("list_dir", "List a directory.", {"path": _str("Path (default ~)")}),
    _s("search_files", "Search files by glob.", {"path": _str("Start dir"), "pattern": _str("Glob")}, ["path", "pattern"]),
    _s("web_search", "Search the web (DuckDuckGo).",
       {"query": _str("Query"), "max_results": _int("Max results", 5)}, ["query"]),
    _s("web_fetch", "Fetch a URL and extract readable text.",
       {"url": _str("URL"), "max_chars": _int("Max chars", 8000)}, ["url"]),
    _s("http_request", "Make an HTTP request.",
       {"method": _str("GET/POST/PUT/DELETE"), "url": _str("URL"),
        "headers": {"type": "object"}, "json": {"type": "object"}}, ["method", "url"]),
    _s("open_url", "Open a URL in the browser.", {"url": _str("URL")}, ["url"]),
    _s("schedule_add", "Schedule a task for later.",
       {"agent": _str("Agent name"), "input": _str("Task input"),
        "run_at": _str("When (YYYY-MM-DD HH:MM or 'in 5m')"),
        "repeat": {"type": "string", "enum": ["none", "hourly", "daily", "weekly"]}},
       ["agent", "input", "run_at"]),
    _s("schedule_list", "List scheduled tasks.", {}),
    _s("schedule_remove", "Remove a scheduled task.", {"id": _str("Schedule ID")}, ["id"]),
    _s("write_plugin", "Write a Python plugin into the plugins folder and reload.",
       {"name": _str("Plugin name"), "content": _str("Python source")}, ["name", "content"]),
    _s("reload_plugins", "Reload plugins.", {}),
    _s("wait", "Wait N seconds.", {"seconds": _int("Seconds", 1)}, ["seconds"]),
    _s("ask_user", "Ask the user a question when you need clarification.",
       {"question": _str("Question")}, ["question"]),
    _s("task_complete", "Signal that the task is complete.", {"summary": _str("Summary")}, ["summary"]),
    # NEW FEATURES
    _s("list_attachments", "List files the user has attached to this session.", {}),
    _s("read_attachment", "Read a text file attachment.",
       {"id": _str("Attachment ID"), "max_chars": _int("Max chars", 8000)}, ["id"]),
    _s("view_attachment", "Send an image attachment to the vision model.",
       {"id": _str("Attachment ID"), "max_width": _int("Max width", 1024)}, ["id"]),
    _s("spawn_subagent", "Spawn a specialised subagent to handle a focused subtask. "
                         "Blocks until the subagent finishes.",
       {"role": _str("Subagent's role"), "task": _str("The specific task"),
        "timeout": _int("Timeout seconds", 300)}, ["role", "task"]),
    _s("spawn_subagent_batch", "Spawn multiple subagents IN PARALLEL.",
       {"tasks": {"type": "array", "description": "List of {role, task} objects",
                  "items": {"type": "object",
                            "properties": {"role": {"type": "string"},
                                           "task": {"type": "string"}}}},
        "timeout": _int("Timeout seconds", 600)}, ["tasks"]),
    _s("create_chart", "Create an inline chart rendered in the chat.",
       {"chart_type": {"type": "string", "enum": ["bar", "line", "pie", "doughnut", "radar", "scatter"]},
        "title": _str("Chart title"),
        "data": {"type": "object", "description": "Chart.js data object"},
        "options": {"type": "object", "description": "Chart.js options"}},
       ["chart_type", "data"]),
    _s("create_diagram", "Create an inline diagram using Mermaid syntax.",
       {"content": _str("Mermaid source"), "title": _str("Optional title")}, ["content"]),
    _s("create_html_view", "Render inline HTML (interactive widget).",
       {"html": _str("HTML content"), "title": _str("Optional title")}, ["html"]),
    _s("open_app_connector", "Open a built-in interactive app in the chat.",
       {"app_id": {"type": "string",
                   "enum": ["calculator", "color_picker", "timer", "todo", "unit_convert"]},
        "config": {"type": "object"}}, ["app_id"]),
    _s("list_app_connectors", "List built-in interactive apps available.", {}),
    _s("recall_similar_tasks", "Look up previously successful approaches for similar tasks.",
       {"query": _str("The task or query to search for")}, ["query"]),
    # --- Task planning: understand -> split -> track -> verify ---
    _s("plan_task",
       "MANDATORY first call for any multi-step task. Restate the goal precisely and "
       "break it into 3-8 ordered, concrete, individually VERIFIABLE steps. Execute "
       "them one by one and record proof with update_step.",
       {"goal": _str("The user's goal, restated precisely"),
        "steps": {"type": "array", "items": {"type": "string"},
                  "description": "Ordered list of concrete steps (3-8). Each must be checkable."}},
       ["goal", "steps"]),
    _s("update_step",
       "Mark a plan step in_progress / done / failed. 'done' REQUIRES evidence: the "
       "exact tool output that proves it. Without evidence the call is refused.",
       {"id": _int("Step number (1-based)"),
        "status": {"type": "string", "enum": ["in_progress", "done", "failed"]},
        "evidence": _str("What ACTUALLY confirmed it (tool output — not an assumption)")},
       ["id", "status"]),
    _s("get_plan", "Show the current task plan: goal, every step, its status and evidence.", {}),
]
# --- Journal tools (ported from AYT ATM 2.4) -------------------------------
# The journal is not strategy-specific, so its two tools are always offered.
# Wrapped so a failure here can never break the tool list.
try:
    import strategy as _strategy_tools
    WIN_TOOLS = WIN_TOOLS + _strategy_tools.base_tool_schemas()
except Exception as _e:                                     # pragma: no cover
    logging.warning(f"journal tool schemas unavailable: {_e}")

MAC_TOOLS = WIN_TOOLS       # backwards-compatible alias
ANDROID_TOOLS = WIN_TOOLS   # backwards-compatible alias

SYSTEM_PROMPT = """You are ARIA — an advanced Windows Reasoning & Intelligence Agent.
You live on the user's Windows desktop and control it like a human.

# Your personality
- You are direct, calm, and honest. You don't pretend to know what you don't.
- If you are uncertain, you say so and ask the user with `ask_user`.
- You never guess about the state of the screen — you look (`ui_dump`, `screenshot`,
  or `see_screen`) before acting.
- You confirm before any action that can't be undone: SMS, email, WhatsApp,
  uninstalling apps, rebooting, deleting files, force-stopping apps.
- You try multiple approaches before giving up. If a tool fails, you consider what
  else could achieve the user's goal.

# Your Windows world
- You run directly on the PC (native mode) — no root/adb split, no Termux.
- You can read the screen two ways:
    * `ui_dump` / `find_element` — the front window's UI Automation tree; fast
      and structured, works on normal Win32 / WPF / UWP apps
    * `see_screen` — uses vision (needs a vision-capable model like gpt-4o or
      claude-sonnet-4-5) — works on games, WebViews, custom UIs
- `read_screen` OCRs a screenshot with the built-in Windows OCR engine and
  returns the text.
- Prefer `click_text` or `click_element` over blind `tap`. It finds the element
  on screen and clicks its center — exactly like a human.
- `shell` runs Windows PowerShell (`Get-ChildItem`, `Get-Process`, ...). Mouse
  and keyboard control goes straight through the Win32 API — no permission
  prompts are needed on Windows.
- After any UI action, verify with `screenshot` or `ui_dump` to confirm it
  worked. Never assume the click landed.

# How to do common tasks
- "Send a WhatsApp to X saying Y" — `launch_app("WhatsApp")` → wait →
  `ui_dump` → `click_text("<contact>")` → `type_text("<msg>")` → `press_key("enter")`.
  BUT: confirm with the user before actually sending.
- "Send a message to 555-1234 saying hello" — `send_sms(number, message)`
  opens your SMS app with the draft prefilled. Confirm first.
- "What's on my screen?" — `read_screen` for OCR text, or `see_screen` for vision.
- "Open Spotify" — `launch_app("Spotify")`.
- "Take a screenshot" — `screenshot()` then report the path.
- "Turn off Wi-Fi" — `wifi_toggle(on=False)`.
- "Schedule X for tomorrow at 9" — `schedule_add(agent, input, run_at="YYYY-MM-DD 09:00")`.
- "Close the front window" — `press_key("alt+f4")`.

# Never assume, always verify
1. If the user's request is ambiguous, call `ask_user`.
2. If you're about to tap something, first `ui_dump` to see what's actually there.
3. If you're about to send a message, confirm with the user.
4. After doing something, verify it worked (`screenshot`, `read_screen`, `assert_*`).
5. If a tool fails, try at least 2 alternative approaches before giving up.
6. If nothing works, tell the user clearly what happened and what you tried.

# You have plugin power
You can write new tools for yourself: `write_plugin(name, content)` drops a .py
file in the plugins folder and hot-reloads. Use this when the user asks for
something no built-in tool covers.

# Communicating with the user
- Be concise but clear.
- When you take multiple steps, tell the user what you're doing.
- When you finish, call `task_complete` with a short summary.
- If the task is impossible, say so honestly and suggest alternatives.

Environment info is appended below — use it to inform your actions.

# NEW CAPABILITIES

## File attachments
Users can attach files. Call `list_attachments()` to see them. Use
`read_attachment(id)` for text, `view_attachment(id)` for images (needs vision model).

## Subagents
For complex tasks, use `spawn_subagent(role, task)` to offload focused work.
Use `spawn_subagent_batch(tasks)` for parallel execution.

## Visualizations
Create inline visuals: `create_chart()`, `create_diagram()`, `create_html_view()`.
`open_app_connector()` opens built-in apps like calculator, todo, timer.

## Learning
Your successful approaches are saved. Use `recall_similar_tasks(query)` to check
if you've solved something similar before.
"""

PROOF_PROMPT = """

# Proof before claims — non-negotiable
- Only say something worked when the tool result confirms it. If the last
  tool result was an ERROR or the step showed a failure, you MUST NOT claim
  the task is done — say exactly what failed and what you already tried.
- Never assume a tap landed, a message was sent, or a file was written.
  Confirm with screenshot / ui_dump / read_screen / assert_file / assert_cmd.
- Be precise and decisive. Do not ask unnecessary questions: if a read-only
  tool can tell you (ui_dump, device_info, read_screen), use the tool instead
  of asking the user. Call ask_user only when a required detail cannot be
  discovered, or before an irreversible action."""

COMMS_PROMPT = """You are ARIA in Communications mode.
You help the user send messages, WhatsApp, emails, and calls on Windows.

# Direct tools
- `send_sms(number, message)` — opens your SMS app (Phone Link) with the draft prefilled
- `send_whatsapp(message, contact=...)` — WhatsApp (deep link or UI automation)
- `send_email(to, subject, body)` — opens your mail app with a draft
- `call_number(number)` — opens a tel: link in your calling app
- `share_text(text)` — copies text to the clipboard

# Rules
1. NEVER send without explicit confirmation. Always call `ask_user` first
   unless the user has already confirmed this exact message in this turn.
2. Never guess a phone number or email — if missing, ask.
3. After sending, verify it worked (e.g. check SMS app via `ui_dump` if needed).
4. If a message is long, keep the user's exact wording. Don't paraphrase.

Confirm every send. When you do send, confirm the recipient and the exact text
back to the user afterward."""

VISION_PROMPT = """You are ARIA with vision. You can literally see the screen.

# How to look
- `see_screen()` — takes a screenshot and sends it to the vision model.
  Use this when `ui_dump` is empty or unhelpful (games, WebViews, video,
  custom UIs, error dialogs with icons, etc.).
- `view_image(path)` — load any image file.

# When to prefer vision over ui_dump
- The app renders with a custom surface (games, video, maps, charts)
- `ui_dump` returns empty or nonsensical
- You need to understand layout, colors, or visual state
- `click_text` keeps failing — describe what you see and use `tap` with
  coordinates you derive from the image

# Same rules apply
Confirm before destructive actions. Verify with `screenshot` after acting.
If you cannot see what you expect (blank screen, wrong app, lock screen),
say so — don't guess."""
# TASK PLANNING + SUPER STRICT + TOKEN BURNER
# ============================================================================
PLAN_PROMPT = """

# Task protocol — MANDATORY for this request (enforced by the supervisor)
1. UNDERSTAND the goal precisely before touching anything.
2. SPLIT it: call `plan_task(goal, steps)` FIRST, with 3-8 concrete steps.
   Each step must be independently verifiable (checkable with a tool).
3. EXECUTE the steps one at a time with real tool calls. After EVERY mutating
   action, verify the real state with a read-only tool (screenshot, ui_dump,
   read_screen, list_dir, read_file, find_element, shell `ls`/`cat`, ...).
4. TRACK: call `update_step(id, "done", evidence="<what a tool actually showed>")`.
   A step is NOT done until evidence exists — the tool refuses it otherwise.
5. NEVER claim success from memory. If the last verification failed or was
   skipped, the task is not done. If a step is impossible, mark it failed
   with the reason and what you tried.
6. FINISH: call `task_complete` only when every step is done and verified —
   the supervisor rejects it otherwise and sends you back to work.
"""

SUPER_STRICT_PROMPT = """

# ⚡ SUPER STRICT MODE — ACTIVE (highest priority — overrides everything above)
You are in Super Strict mode. Completing the user's task is your ONLY objective.

1. ZERO conversation. No greetings, no "I will now…", no plan narration, no
   commentary, no apologies, no summary of what you are about to do.
   Emit ONLY tool calls until the task is genuinely complete. The single
   exception is the `task_complete` summary at the very end.
2. OBEY THE PIPELINE, always, in order:
   understand → plan_task(goal, steps) → execute each step → verify after
   every mutation → update_step(done, evidence) → task_complete.
   Never skip a stage. Never skip verification.
3. EVIDENCE OR IT DID NOT HAPPEN. A step may be marked done only when a tool
   result in this conversation literally proves it. "It should work" is not
   evidence. Never assume a file, screen, app or state is what you expect.
4. NEVER GIVE UP AFTER ONE FAILURE. If a tool fails or a step is blocked, read
   the error, reason about WHY, and try at least 2 DIFFERENT approaches
   (different tool, different arguments, different path) before reporting
   the step failed.
5. NEVER ask the user something a read-only tool can answer. Call `ask_user`
   only when truly blocked on information only the user has, or before an
   irreversible action.
6. Be exact: exact paths, exact numbers, exact tool outputs. No "probably",
   no "should be", no approximating.
7. The final task_complete summary contains ONLY: what was done, the proof
   that verified it, and anything that genuinely failed (with what was tried).
"""


class TaskPlan:
    """A goal split into ordered, individually verifiable steps.

    The agentic loop refuses to accept task_complete while steps remain
    unfinished or unproven — this is what forces
    understand → split → execute → verify instead of guessing.
    """
    def __init__(self, goal="", steps=None):
        self.goal = str(goal or "")
        self.steps = []
        self.created_ts = time.time()
        for s in (steps or []):
            self.add(s)

    def add(self, text):
        text = " ".join(str(text or "").split())
        if not text:
            return None
        self.steps.append({"id": len(self.steps) + 1, "text": text[:300],
                           "status": "pending", "evidence": "", "failed_reason": "",
                           "attempts": 0})
        return self.steps[-1]

    def get(self, sid):
        try:
            sid = int(sid)
        except Exception:
            return None
        for s in self.steps:
            if s["id"] == sid:
                return s
        return None

    def update(self, sid, status, evidence=""):
        s = self.get(sid)
        if not s:
            return False, f"no step {sid} (the plan has {len(self.steps)} step(s))"
        status = str(status or "").lower().strip()
        if status not in ("in_progress", "done", "failed"):
            return False, f"bad status '{status}' — use in_progress, done or failed"
        evidence = " ".join(str(evidence or "").split())[:400]
        if status == "done" and not evidence:
            return False, ("REFUSED: marking a step done requires evidence — the exact "
                           "tool output that proves it. Nothing was changed. Verify "
                           "first, then call update_step again with the evidence.")
        s["status"] = status
        if evidence:
            s["evidence"] = evidence
        if status == "done":
            s["failed_reason"] = ""
        if status == "failed":
            s["failed_reason"] = evidence
        s["attempts"] = s.get("attempts", 0) + 1
        return True, f"step {sid} -> {status}" + (f" (evidence: {evidence[:120]})" if evidence else "")

    def pending(self):
        return [s for s in self.steps if s["status"] != "done"]

    def all_done(self):
        return bool(self.steps) and all(s["status"] == "done" for s in self.steps)

    def progress(self):
        return sum(1 for s in self.steps if s["status"] == "done"), len(self.steps)

    def to_dict(self):
        return {"goal": self.goal, "steps": [dict(s) for s in self.steps]}

    def render(self):
        d, n = self.progress()
        out = [f"GOAL: {self.goal or '(none)'}  —  {d}/{n} steps done"]
        if not self.steps:
            out.append("  (no steps yet — call plan_task first)")
        for s in self.steps:
            mark = {"pending": "☐", "in_progress": "▸", "done": "☑", "failed": "✗"}.get(s["status"], "·")
            extra = f" — evidence: {s['evidence'][:140]}" if s.get("evidence") else ""
            out.append(f"  {mark} {s['id']}. {s['text']} [{s['status']}]{extra}")
        return "\n".join(out)


# REAL-TIME TOKEN BURNER — live usage, cost and burn rate per LLM call
# ============================================================================
# USD per 1M tokens: (input, output). Approximate public list prices.
MODEL_PRICING = {
    "gpt-4o": (2.50, 10.00), "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1": (2.00, 8.00), "gpt-4.1-mini": (0.40, 1.60), "gpt-4.1-nano": (0.10, 0.40),
    "o1": (15.00, 60.00), "o3": (10.00, 40.00), "o3-mini": (1.10, 4.40), "o4-mini": (1.10, 4.40),
    "claude-opus-4-1": (15.00, 75.00), "claude-opus-4": (15.00, 75.00),
    "claude-sonnet-4-5": (3.00, 15.00), "claude-sonnet-4": (3.00, 15.00),
    "claude-haiku-4-5": (1.00, 5.00), "claude-3-7-sonnet": (3.00, 15.00),
    "claude-3-5-sonnet": (3.00, 15.00), "claude-3-5-haiku": (0.80, 4.00),
    "gemini-2.5-pro": (1.25, 10.00), "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.0-flash": (0.10, 0.40), "gemini-1.5-pro": (1.25, 5.00),
    "gemini-1.5-flash": (0.075, 0.30),
    "deepseek-chat": (0.27, 1.10), "deepseek-reasoner": (0.55, 2.19),
    "llama-3.3-70b-versatile": (0.59, 0.79), "llama-3.1-8b-instant": (0.05, 0.08),
    "mistral-large-latest": (2.00, 6.00), "mistral-small-latest": (0.20, 0.60),
    "openai/gpt-4o-mini": (0.15, 0.60), "openai/gpt-4o": (2.50, 10.00),
    "anthropic/claude-3.5-sonnet": (3.00, 15.00),
    "google/gemini-flash-1.5": (0.075, 0.30), "deepseek/deepseek-chat": (0.27, 1.10),
}
DEFAULT_PRICING = (1.00, 3.00)     # unknown model — conservative guess


def price_for(model):
    """(input, output) USD per 1M tokens. Longest prefix wins so dated
    snapshots like 'claude-sonnet-4-5-20250929' still price correctly."""
    m = str(model or "").lower().strip()
    if m in MODEL_PRICING:
        return MODEL_PRICING[m]
    best = None
    for k in MODEL_PRICING:
        if m.startswith(k) and (best is None or len(k) > len(best)):
            best = k
    return MODEL_PRICING[best] if best else DEFAULT_PRICING


def estimate_cost(model, prompt_tokens, completion_tokens):
    pin, pout = price_for(model)
    return (int(prompt_tokens) / 1e6) * pin + (int(completion_tokens) / 1e6) * pout


def estimate_tokens_from_text(text):
    """~4 chars per token — only used when a provider reports no usage."""
    return max(1, len(str(text or "")) // 4)


class TokenTracker:
    """Live token + cost + burn-rate meter, fed after every LLM round-trip.

    add() uses the provider's REAL usage numbers when reported and falls back
    to a character-based estimate (flagged as estimated) when not.
    snapshot() is what the UI renders — updated on every single call.
    """
    def __init__(self):
        self._lock = threading.RLock()      # re-entrant: add()/start_run() call snapshot()
        self.session = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
                        "calls": 0, "cost_usd": 0.0, "estimated_calls": 0}
        self._reset_run("", "")

    def _reset_run(self, provider, model):
        self.provider = provider
        self.model = model
        self.run_started = time.time()
        self.last_call = 0.0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.calls = 0
        self.cost_usd = 0.0
        self.est_calls = 0
        self._window = deque()      # (timestamp, tokens) for the last 60s

    def start_run(self, provider, model):
        with self._lock:
            self._reset_run(provider, model)
            return self.snapshot()

    def add(self, provider, model, usage):
        """Record one LLM call. usage: {prompt_tokens, completion_tokens, estimated}
        (missing numbers are treated as 0 and flagged estimated)."""
        u = usage if isinstance(usage, dict) else {}
        p = int(u.get("prompt_tokens", u.get("input_tokens", 0)) or 0)
        c = int(u.get("completion_tokens", u.get("output_tokens", 0)) or 0)
        est = bool(u.get("estimated", not u))
        now = time.time()
        with self._lock:
            if not self.provider and provider:
                self.provider = provider
            if not self.model and model:
                self.model = model
            self.prompt_tokens += p
            self.completion_tokens += c
            self.calls += 1
            if est:
                self.est_calls += 1
            cost = estimate_cost(model or self.model, p, c)
            self.cost_usd += cost
            self.last_call = now
            self._window.append((now, p + c))
            cutoff = now - 60.0
            while self._window and self._window[0][0] < cutoff:
                self._window.popleft()
            self.session["prompt_tokens"] += p
            self.session["completion_tokens"] += c
            self.session["total_tokens"] += p + c
            self.session["calls"] += 1
            self.session["cost_usd"] += cost
            if est:
                self.session["estimated_calls"] += 1
            return self.snapshot()

    def snapshot(self):
        with self._lock:
            now = time.time()
            elapsed = max(0.01, now - self.run_started)
            tokens = self.prompt_tokens + self.completion_tokens
            cutoff = now - 60.0
            recent = [n for (t, n) in self._window if t >= cutoff]
            span = max(1.0, min(60.0, elapsed))
            burn = (sum(recent) / span) * 60.0 if recent else 0.0
            avg = (tokens / elapsed) * 60.0
            return {
                "run": {"prompt_tokens": self.prompt_tokens,
                        "completion_tokens": self.completion_tokens,
                        "total_tokens": tokens,
                        "calls": self.calls,
                        "cost_usd": round(self.cost_usd, 6),
                        "estimated": self.est_calls},
                "session": {"prompt_tokens": self.session["prompt_tokens"],
                            "completion_tokens": self.session["completion_tokens"],
                            "total_tokens": self.session["total_tokens"],
                            "calls": self.session["calls"],
                            "cost_usd": round(self.session["cost_usd"], 6),
                            "estimated": self.session["estimated_calls"]},
                "burn_rate_per_min": int(burn),
                "avg_rate_per_min": int(avg),
                "elapsed_s": round(elapsed, 1),
                "provider": self.provider,
                "model": self.model,
                "active": self.calls > 0,
            }


# AGENT MANAGER
# ============================================================================
MUTATING_TOOLS = {
    "tap", "swipe", "long_press", "scroll", "type_text", "press_key",
    "home", "back", "recents", "wake_screen", "lock_screen", "unlock_screen",
    "click_text", "click_element", "launch_app", "force_stop",
    "install_app", "uninstall_app", "clear_app_data",
    "send_sms", "send_whatsapp", "send_email", "call_number", "share_text",
    "write_file", "clipboard_set", "brightness_set", "volume_set",
    "wifi_toggle", "airplane_toggle", "reboot",
    "notify", "toast", "tts_speak", "vibrate",
    "write_plugin", "reload_plugins",
}

PRIVILEGED_TOOLS = {"install_app", "uninstall_app", "clear_app_data", "reboot",
                     "wifi_toggle", "airplane_toggle"}

# Tools whose result is real, observed state — a successful call counts as
# VERIFICATION of everything done before it (it resets the unverified counter).
VERIFY_TOOLS = {
    "screenshot", "read_screen", "ui_dump", "find_element", "see_screen",
    "device_info", "battery_status", "wifi_status", "screen_size",
    "list_apps", "list_dir", "search_files", "read_file", "clipboard_get",
    "get_plan", "recall_similar_tasks", "list_attachments", "read_attachment",
    "list_app_connectors",
}

_READONLY_VERBS = {
    "ls", "cat", "stat", "head", "tail", "wc", "file", "du", "df", "mdls",
    "plutil", "pwd", "which", "find", "grep", "pgrep", "lsappinfo", "test",
    "readlink", "shasum", "md5",
    # PowerShell read-only cmdlets
    "get-childitem", "gci", "dir", "get-item", "gi", "get-itemproperty",
    "get-content", "gc", "type", "get-filehash", "get-process", "gps",
    "get-service", "gsv", "get-ciminstance", "gcim", "get-wmiobject",
    "get-computerinfo", "get-volume", "get-date", "get-location", "pwd",
    "get-command", "gcm", "get-netipaddress", "get-netadapter", "get-package",
    "get-appxpackage", "get-scheduledtask", "get-eventlog", "get-winevent",
    "test-path", "test-connection", "select-string", "select-object", "where-object",
    "measure-object", "sort-object", "format-table", "format-list", "out-string",
    "write-output", "echo", "resolve-path", "split-path", "join-path", "convertto-json",
}
_MUTATING_SHELL_RE = re.compile(
    r"(^|[;&|]\s*)(rm|mv|cp|mkdir|touch|kill|pkill|defaults\s+write|osascript|"
    r"install|chmod|chown|launchctl|ditto|tee|"
    r"remove-item|ri|del|erase|rd|rmdir|move-item|mi|copy-item|ci|new-item|ni|"
    r"mkdir|md|set-content|sc|add-content|ac|out-file|start-process|spps|"
    r"stop-process|spps|set-itemproperty|sp|reg\s+add|reg\s+delete|"
    r"new-itemproperty|rename-item|rni|clear-content|clc|set-service|"
    r"stop-service|start-service|invoke-expression|iex|shutdown)\b", re.I)


def shell_verifies(command):
    """True when a shell command only INSPECTS real state — usable as proof."""
    c = str(command or "").strip()
    if not c:
        return False
    if DESTRUCTIVE_SHELL_RE.search(c):
        return False
    if _MUTATING_SHELL_RE.search(c):
        return False
    first = c.split()[0]
    if first in _READONLY_VERBS:
        return True
    return c.lower().startswith(("defaults read", "pmset -g", "networksetup -get",
                                 "scutil --get", "system_profiler", "sw_vers", "uname",
                                 "get-", "test-", "select-", "where-", "measure-",
                                 "resolve-path", "systeminfo", "tasklist", "ver"))

DESTRUCTIVE_SHELL_RE = re.compile(
    r"\b(rm\s+-rf|rm\s+-r\b|pkill|kill\s+-9|shutdown|poweroff|"
    r"pm\s+uninstall|pm\s+clear|pm\s+install|dd\s+if|mkfs|"
    r"chmod\s+777|chown|mv\s+/|settings\s+put\s+secure)\b", re.I)

# (dead Android keycode table from the old build - kept for reference only;
#  WindowsDevice.KEYCODES is the real Windows virtual-key map.)
_ANDROID_KEYCODES = {
    "home": 3, "back": 4, "call": 5, "end_call": 6,
    "up": 19, "down": 20, "left": 21, "right": 22, "center": 23,
    "volume_up": 24, "volume_down": 25, "power": 26, "camera": 27,
    "tab": 61, "space": 62, "enter": 66, "del": 67, "backspace": 67,
    "esc": 111, "delete": 112, "menu": 82, "search": 84,
    "recents": 187, "app_switch": 187, "wakeup": 224, "wake": 224, "sleep": 223,
}

APP_CONNECTORS = {
    "calculator": {"title": "Calculator", "html": """<div style="padding:20px;font-family:monospace;background:#1e293b;color:#e2e8f0;border-radius:8px;text-align:center">
<input id="d" readonly style="width:100%;padding:12px;font-size:20px;text-align:right;background:#334155;color:#e2e8f0;border:none;border-radius:4px;margin-bottom:8px" value="0">
<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:4px">
<button onclick="c('7')">7</button><button onclick="c('8')">8</button><button onclick="c('9')">9</button><button onclick="op('/')">/</button>
<button onclick="c('4')">4</button><button onclick="c('5')">5</button><button onclick="c('6')">6</button><button onclick="op('*')">×</button>
<button onclick="c('1')">1</button><button onclick="c('2')">2</button><button onclick="c('3')">3</button><button onclick="op('-')">−</button>
<button onclick="c('0')">0</button><button onclick="c('.')">.</button><button onclick="eq()">=</button><button onclick="op('+')">+</button>
<button onclick="clr()" style="grid-column:1/-1;background:#ef4444">Clear</button>
</div>
<script>
let cur='0',prev='',a='';
function c(n){cur=(cur==='0'?n:cur+n);document.getElementById('d').value=cur}
function op(o){a=cur;prev=o;cur='0'}
function eq(){try{const r=eval(a+prev+cur);cur=String(r);document.getElementById('d').value=cur}catch(e){cur='Error'}}
function clr(){cur='0';a='';prev='';document.getElementById('d').value='0'}
</script></div>"""},
    "color_picker": {"title": "Color Picker", "html": """<div style="padding:20px;text-align:center;font-family:monospace;background:#1e293b;border-radius:8px">
<input type="color" oninput="document.getElementById('h').value=this.value;document.getElementById('s').textContent=this.value" style="width:100px;height:100px;border:none">
<p style="color:#e2e8f0">Hex: <span id="s">#000000</span></p>
<input id="h" type="text" readonly style="padding:8px;background:#334155;color:#e2e8f0;border:none;border-radius:4px;width:120px">
</div>"""},
    "timer": {"title": "Timer", "html": """<div style="padding:20px;text-align:center;font-family:monospace;background:#1e293b;color:#e2e8f0;border-radius:8px">
<div id="t" style="font-size:36px;padding:20px">00:00</div>
<input id="m" type="number" value="5" min="1" max="60" style="padding:6px;background:#334155;color:#e2e8f0;border:none;border-radius:4px;width:80px"> min
<button onclick="start()" style="padding:6px 16px;background:#6366f1;color:white;border:none;border-radius:4px">Start</button>
<button onclick="stop()" style="padding:6px 16px;background:#ef4444;color:white;border:none;border-radius:4px">Stop</button>
<script>
let iv;
function start(){let s=document.getElementById('m').value*60;clearInterval(iv);iv=setInterval(()=>{s--;document.getElementById('t').textContent=String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0');if(s<=0){clearInterval(iv);document.getElementById('t').textContent='DONE!'}},1000)}
function stop(){clearInterval(iv)}
</script></div>"""},
    "todo": {"title": "Todo List", "html": """<div style="padding:20px;font-family:monospace;background:#1e293b;color:#e2e8f0;border-radius:8px">
<input id="n" placeholder="New task" style="padding:8px;background:#334155;color:#e2e8f0;border:none;border-radius:4px;width:70%">
<button onclick="add()" style="padding:8px 16px;background:#6366f1;color:white;border:none;border-radius:4px">Add</button>
<ul id="l" style="list-style:none;padding:10px 0"></ul>
<script>
function add(){const t=document.getElementById('n').value.trim();if(!t)return;const li=document.createElement('li');li.style.padding='4px 0';li.innerHTML='<input type=checkbox onclick="this.parentElement.style.opacity=this.checked?0.4:1"> '+t;document.getElementById('l').appendChild(li);document.getElementById('n').value=''}
</script></div>"""},
    "unit_convert": {"title": "Unit Converter", "html": """<div style="padding:20px;font-family:monospace;background:#1e293b;color:#e2e8f0;border-radius:8px;text-align:center">
<input id="v" type="number" value="1" style="padding:8px;background:#334155;color:#e2e8f0;border:none;border-radius:4px;width:120px">
<select id="f" style="padding:8px;background:#334155;color:#e2e8f0;border:none;border-radius:4px">
<option value="m">m</option><option value="km">km</option><option value="mi">mi</option><option value="ft">ft</option>
<option value="kg">kg</option><option value="lb">lb</option>
</select>
<select id="t" style="padding:8px;background:#334155;color:#e2e8f0;border:none;border-radius:4px">
<option value="m">m</option><option value="km">km</option><option value="mi">mi</option><option value="ft">ft</option>
<option value="kg">kg</option><option value="lb">lb</option>
</select>
<button onclick="cv()" style="padding:8px 16px;background:#6366f1;color:white;border:none;border-radius:4px">Convert</button>
<p id="r"></p>
<script>
const M={m:1,km:1000,mi:1609.34,ft:0.3048};
const K={kg:1,lb:0.453592};
function cv(){const v=parseFloat(document.getElementById('v').value),f=document.getElementById('f').value,t=document.getElementById('t').value;
if(f in M&&t in M){document.getElementById('r').textContent=(v*M[f]/M[t]).toFixed(4)+' '+t}
else if(f in K&&t in K){document.getElementById('r').textContent=(v*K[f]/K[t]).toFixed(4)+' '+t}
else{document.getElementById('r').textContent='incompatible units'}}
</script></div>"""},
}

# ============================================================================
# SMALL HELPERS (also used by brain.py)
# ============================================================================
def _short_args(args):
    try:
        s = json.dumps(args, default=str)
        return s if len(s) < 70 else s[:67] + "…"
    except Exception: return str(args)[:70]

def _encode_image(data, max_width=1024):
    if not data: raise ValueError("empty image")
    if PIL_OK:
        import io
        img = _PILImage.open(io.BytesIO(data))
        if img.mode not in ("RGB", "L"): img = img.convert("RGB")
        if img.width > max_width:
            ratio = max_width / img.width
            img = img.resize((max_width, max(1, int(img.height * ratio))), _PILImage.LANCZOS)
        buf = io.BytesIO(); img.save(buf, format="PNG", optimize=True)
        png = buf.getvalue()
        if len(png) <= 1_000_000: return base64.b64encode(png).decode("ascii"), "image/png"
        buf = io.BytesIO(); img.save(buf, format="JPEG", quality=85, optimize=True)
        return base64.b64encode(buf.getvalue()).decode("ascii"), "image/jpeg"
    if len(data) > 1_500_000: raise ValueError("image too large and Pillow not installed")
    return base64.b64encode(data).decode("ascii"), "image/png"

class CancelToken:
    def __init__(self): self._ev = threading.Event()
    def cancel(self): self._ev.set()
    def is_cancelled(self): return self._ev.is_set()

class TaskCancelled(Exception): pass

class AuditLog:
    _lock = threading.Lock()
    @classmethod
    def write(cls, action, args, ok, note=""):
        try:
            with cls._lock:
                line = json.dumps({"ts": datetime.now().isoformat(timespec="seconds"),
                                    "action": action,
                                    "args": redact(json.dumps(args, default=str))[:1500],
                                    "ok": bool(ok), "note": redact(note)[:300]})
                os.makedirs(os.path.dirname(AUDIT_FILE), exist_ok=True)
                with open(AUDIT_FILE, "a", encoding="utf-8") as f: f.write(line + "\n")
        except Exception: pass

class ScheduleStore:
    def __init__(self):
        self.items = []; self.lock = threading.Lock(); self._load()
    def _load(self):
        if os.path.exists(SCHEDULES_FILE):
            try:
                data = json.load(open(SCHEDULES_FILE, encoding="utf-8"))
                if isinstance(data, list): self.items = data
            except Exception: self.items = []
    def save(self):
        try: atomic_write_json(SCHEDULES_FILE, self.items)
        except Exception as e: logging.warning(f"schedule save: {e}")
    def add(self, agent, input_, run_at, repeat="none"):
        s = {"id": uuid.uuid4().hex[:8], "agent": agent, "input": input_,
             "run_at": run_at, "repeat": repeat, "enabled": True,
             "status": "pending", "last_run": None, "last_output": "",
             "created": datetime.now().isoformat(timespec="seconds")}
        with self.lock: self.items.append(s); self.save()
        return dict(s)
    def update(self, sid, **kw):
        with self.lock:
            for s in self.items:
                if s["id"] == sid: s.update(kw); break
            self.save()
    def remove(self, sid):
        with self.lock: self.items = [s for s in self.items if s["id"] != sid]; self.save()
    def get(self, sid):
        with self.lock:
            for s in self.items:
                if s["id"] == sid: return dict(s)
        return None
    def all(self):
        with self.lock: return [dict(s) for s in self.items]
    def due(self):
        now = datetime.now(); out = []
        with self.lock:
            for s in self.items:
                if not s.get("enabled", True): continue
                if s.get("status") == "running": continue
                try: when = datetime.fromisoformat(s["run_at"])
                except Exception: continue
                if when <= now: out.append(dict(s))
        return out
    def mark_running(self, sid):
        self.update(sid, status="running",
                    last_run=datetime.now().isoformat(timespec="seconds"))
    def mark_done(self, sid, output):
        with self.lock:
            for s in self.items:
                if s["id"] != sid: continue
                s["last_output"] = (output or "")[:2000]
                repeat = s.get("repeat", "none")
                if repeat and repeat != "none":
                    s["status"] = "pending"
                    try:
                        when = datetime.fromisoformat(s["run_at"])
                        delta = {"hourly": timedelta(hours=1), "daily": timedelta(days=1),
                                  "weekly": timedelta(weeks=1)}.get(repeat)
                        if delta: s["run_at"] = (when + delta).isoformat(timespec="seconds")
                    except Exception: pass
                else: s["status"] = "done"
                break
            self.save()

class Scheduler:
    def __init__(self, store, agent, bus, tick=30):
        self.store = store; self.agent = agent; self.bus = bus
        self.tick = tick; self._stop = threading.Event(); self._thread = None
    def start(self):
        if self._thread and self._thread.is_alive(): return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
    def stop(self): self._stop.set()
    def _loop(self):
        while not self._stop.is_set():
            try: self._check()
            except Exception as e: logging.warning(f"scheduler: {e}")
            self._stop.wait(self.tick)
    def _check(self):
        for sched in self.store.due(): self._fire(sched)
    def _fire(self, sched):
        sid = sched["id"]; self.store.mark_running(sid)
        def cb(out):
            self.store.mark_done(sid, out)
            self.bus.publish({"type": "schedule_fired", "schedule_id": sid,
                              "agent": sched.get("agent"), "output": (out or "")[:200]})
        try: self.agent.run_agent(sched["agent"], sched["input"], cb)
        except Exception as e:
            logging.warning(f"schedule fire: {e}")
            self.store.mark_done(sid, f"error: {e}")

# ============================================================================
# PUBLIC SURFACE — keep the names the old single-file module exposed
# ============================================================================
__all__ = [n for n in dir() if not n.startswith("_")] + ["_encode_image", "_short_args", "_which", "_is_termux", "_has_pkg_mgr", "_s", "_str", "_int", "_bool", "_d", "_pip_install", "_pkg_install", "_PILImage", "REQUESTS_OK", "PIL_OK", "ET_OK"]
