"""Windows UI automation keywords for the ScholarSync RPA suites.

Drives the native Windows File Explorer window and the standard open-file
dialog using only stdlib ``ctypes`` + Win32 messages. No third-party GUI
libraries (pywinauto/AutoIt) are needed, so the suite runs on any supported
Python without extra pip installs.

Robot Framework registers each public function as a keyword named after it
with underscores turned into spaces (``find_latest_resume`` becomes
``Find Latest Resume``), the same convention as site_parsers.py. Helper
functions with a leading underscore are ignored by Robot Framework.

Keyboard entry uses the clipboard + Ctrl+V instead of character-by-character
keystrokes, which is far more reliable than trying to map arbitrary resume
filenames to virtual-key codes. ``_type_text`` falls back to that same
paste approach for any character the current keyboard layout can't produce.
"""
import glob
import json
import os
import re
import subprocess
import time

import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# ---------------------------------------------------------------------------
# Win32 constants
# ---------------------------------------------------------------------------
WM_SETTEXT = 0x000C
WM_CLOSE = 0x0010
BM_CLICK = 0x00F5
SW_RESTORE = 9

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_RETURN = 0x0D
VK_A = 0x41
VK_C = 0x43
VK_L = 0x4C
VK_V = 0x56

RESUME_EXTENSIONS = ('.pdf', '.docx')

# Titles the native open-file dialog can present across browsers/locales.
OPEN_DIALOG_TITLES = ('Open', 'Open File', 'Browse', 'Select a file')

# ---------------------------------------------------------------------------
# Function prototypes (argtypes matter on 64-bit: HWND must be pointer-sized,
# otherwise passing a Python int silently truncates to 32 bits).
# ---------------------------------------------------------------------------
_ENUM_WINDOWS_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_ENUM_CHILD_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _proto():
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL

    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int

    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int

    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int

    user32.EnumWindows.argtypes = [_ENUM_WINDOWS_PROC, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL

    user32.EnumChildWindows.argtypes = [wintypes.HWND, _ENUM_CHILD_PROC, wintypes.LPARAM]
    user32.EnumChildWindows.restype = wintypes.BOOL

    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL

    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL

    user32.SetFocus.argtypes = [wintypes.HWND]
    user32.SetFocus.restype = wintypes.HWND

    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL

    # dwExtraInfo is ULONG_PTR (pointer-sized unsigned); c_size_t matches.
    user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
    user32.keybd_event.restype = None

    user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
    user32.VkKeyScanW.restype = ctypes.c_short

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL

    user32.EmptyClipboard.restype = wintypes.BOOL

    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p

    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = ctypes.c_void_p

    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL

    user32.CloseClipboard.restype = wintypes.BOOL

    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p

    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p

    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p


_proto()


# ---------------------------------------------------------------------------
# Low-level helpers (private, not exposed as keywords)
# ---------------------------------------------------------------------------
def _enum_windows():
    """Return [(hwnd, title, class)] of visible top-level windows."""
    results = []

    def _cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            cls = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, 256)
            results.append((hwnd, buf.value, cls.value))
        return True

    user32.EnumWindows(_ENUM_WINDOWS_PROC(_cb), 0)
    return results


def _enum_child_controls(parent):
    """Return [(hwnd, class)] of every child control of ``parent``."""
    results = []

    def _cb(hwnd, _lparam):
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        results.append((hwnd, cls.value))
        return True

    user32.EnumChildWindows(parent, _ENUM_CHILD_PROC(_cb), 0)
    return results


def _activate(hwnd):
    """Restore + foreground a window and let it settle."""
    user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.3)


def _keybd(vk, up=False):
    user32.keybd_event(vk, 0, 2 if up else 0, 0)


def _shortcut(*modifiers, key):
    """Hold ``modifiers`` down, tap ``key``, release modifiers in reverse."""
    for modifier in modifiers:
        _keybd(modifier)
    _keybd(key)
    _keybd(key, up=True)
    for modifier in reversed(modifiers):
        _keybd(modifier, up=True)


def _press_enter():
    _keybd(VK_RETURN)
    _keybd(VK_RETURN, up=True)


def _set_clipboard_text(text):
    """Put UTF-16 text on the clipboard (replacing whatever is there)."""
    data = text.encode('utf-16-le') + b'\x00\x00'
    if not user32.OpenClipboard(0):
        return
    try:
        user32.EmptyClipboard()
        size = len(data)
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not handle:
            return
        try:
            ptr = kernel32.GlobalLock(handle)
            if ptr:
                ctypes.memmove(ptr, data, size)
                kernel32.GlobalUnlock(handle)
            else:
                kernel32.GlobalFree(handle)
                return
        except Exception:
            kernel32.GlobalFree(handle)
            return
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
    finally:
        user32.CloseClipboard()


def _read_clipboard_text():
    """Return the clipboard text, or '' if it doesn't hold text."""
    if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return ''
    if not user32.OpenClipboard(0):
        return ''
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ''
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ''
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _type_text(text):
    """Type ``text`` into the focused control (paste fallback for odd chars)."""
    for char in text:
        scan = user32.VkKeyScanW(char)
        vk = scan & 0xFF
        modifiers = (scan >> 8) & 0xFF
        if vk == 0xFF or modifiers & ~0x01:
            # Unmappable or needs Ctrl/Alt: paste the whole text instead.
            _set_clipboard_text(text)
            _shortcut(VK_CONTROL, key=VK_V)
            return
        if modifiers & 0x01:
            _keybd(VK_SHIFT)
        _keybd(vk)
        _keybd(vk, up=True)
        if modifiers & 0x01:
            _keybd(VK_SHIFT, up=True)


def _find_open_dialog():
    """Locate the native open-file dialog, preferring the common-dialog class."""
    candidates = []
    for hwnd, title, cls in _enum_windows():
        if any(frag.lower() in title.lower() for frag in OPEN_DIALOG_TITLES):
            candidates.append((hwnd, cls))
    if not candidates:
        return None
    for hwnd, cls in candidates:
        if cls == '#32770':
            return hwnd
    return candidates[0][0]


# ---------------------------------------------------------------------------
# Public keywords
# ---------------------------------------------------------------------------
RESUME_NAME_MARKERS = ('resume', 'curriculumvitae', 'curriculum vitae')
CERTIFICATE_NAME_MARKERS = (
    'certificate', 'certificat', 'completion', 'badge', 'course', 'coursera',
    'udemy', 'accomplishment', 'transcript', 'grade', 'score', 'cert',
)


def _is_resume_named(name):
    lower = name.lower()
    if any(marker in lower for marker in RESUME_NAME_MARKERS):
        return True
    return re.search(r'(^|[\s_.-])cv($|[\s_.-])', lower) is not None


def _is_certificate_named(name):
    lower = name.lower()
    return any(marker in lower for marker in CERTIFICATE_NAME_MARKERS)


def pick_resume(candidates):
    """Choose the resume from a list of .pdf/.docx candidates.

    Prefers files whose name signals a resume/CV; otherwise drops obvious
    certificate/completion documents; otherwise falls back to the newest file,
    so an oddly-named resume still wins when it's the only real document.
    """
    def newest(files):
        return max(files, key=os.path.getmtime) if files else None

    named = [f for f in candidates if _is_resume_named(os.path.basename(f))]
    if named:
        return newest(named)
    not_cert = [f for f in candidates if not _is_certificate_named(os.path.basename(f))]
    if not_cert:
        return newest(not_cert)
    return newest(candidates)


def find_latest_resume(directory):
    """Return the resume .pdf/.docx in ``directory`` (non-recursive)."""
    expanded = os.path.expandvars(directory)
    if not os.path.isdir(expanded):
        raise FileNotFoundError(f'Folder does not exist: {expanded}')
    candidates = []
    for ext in RESUME_EXTENSIONS:
        candidates.extend(glob.glob(os.path.join(expanded, '*' + ext)))
    if not candidates:
        raise FileNotFoundError(f'No resume (.pdf/.docx) found in {expanded}')
    return pick_resume(candidates)


def find_latest_resume_in_folders(folders):
    """Return the newest .pdf/.docx across ``folders`` (non-recursive).

    Missing folders are skipped; raises FileNotFoundError only when *no* resume
    is found in any existing folder, listing the folders that were checked.
    """
    candidates = []
    missing = []
    for folder in folders:
        expanded = os.path.expandvars(os.path.expanduser(folder))
        if not os.path.isdir(expanded):
            missing.append(folder)
            continue
        for ext in RESUME_EXTENSIONS:
            candidates.extend(glob.glob(os.path.join(expanded, '*' + ext)))
    if not candidates:
        note = f' (missing folders: {", ".join(missing)})' if missing else ''
        raise FileNotFoundError(f'No resume (.pdf/.docx) found in the configured folders{note}')
    return pick_resume(candidates)


def load_resume_config_file(path):
    """Read the app-written ``resume_sources.json``.

    Falls back to the real Desktop with an empty session key so the suite can
    still run manually (e.g. a CLI run before configuring paths in the web UI);
    the empty session key makes the suite fail fast instead of trying to log in.
    """
    cfg_path = os.path.expandvars(path)
    if os.path.isfile(cfg_path):
        with open(cfg_path, encoding='utf-8') as fh:
            return json.load(fh)
    return {
        'folders': [os.path.join(os.path.expanduser('~'), 'Desktop')],
        'session_key': '',
    }


def get_parent_dir(path):
    """Parent directory of ``path`` (for opening Explorer on the resume)."""
    return os.path.dirname(os.path.expandvars(path))


def open_file_explorer(directory):
    """Open a File Explorer window at ``directory`` and bring it to front."""
    expanded = os.path.expandvars(directory)
    if not os.path.isdir(expanded):
        raise FileNotFoundError(f'Folder does not exist: {expanded}')
    subprocess.Popen(['explorer.exe', expanded])
    time.sleep(1.5)
    for hwnd, _title, cls in _enum_windows():
        if cls == 'CabinetWClass':
            _activate(hwnd)
            break
    return expanded


def close_file_explorer():
    """Best-effort close of the front-most File Explorer window."""
    for hwnd, _title, cls in _enum_windows():
        if cls == 'CabinetWClass':
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            return True
    return False


def grab_file_path_in_explorer(path):
    """Select ``path`` inside the foreground File Explorer window and grab it.

    Drives the real Explorer UI: focuses the address bar (Ctrl+L), pastes the
    file's folder path and presses Enter to navigate, selects the file by
    typing its name (Explorer's type-ahead search), then copies the selected
    file's path with Ctrl+Shift+C and reads it from the clipboard.

    If any UI step fails the known ``path`` is returned as a safe fallback so
    the upload can still proceed through the open-file dialog.
    """
    expanded = os.path.expandvars(path)
    directory = os.path.dirname(expanded) or expanded
    filename = os.path.basename(expanded)

    explorer = next((hwnd for hwnd, _title, cls in _enum_windows()
                     if cls == 'CabinetWClass'), None)
    if explorer is None:
        return expanded

    _activate(explorer)
    _shortcut(VK_CONTROL, key=VK_L)          # focus the address bar
    time.sleep(0.3)
    _set_clipboard_text(directory)
    _shortcut(VK_CONTROL, key=VK_V)          # paste the folder path
    _press_enter()                            # navigate to that folder
    time.sleep(1.5)

    _type_text(filename)                      # type-ahead selects the file
    time.sleep(0.5)
    _shortcut(VK_CONTROL, VK_SHIFT, key=VK_C)  # copy selected file path
    time.sleep(0.3)
    grabbed = _read_clipboard_text().strip()
    if grabbed:
        grabbed = os.path.normpath(grabbed)  # Explorer clipboard can mix / and \
    return grabbed if grabbed and os.path.isfile(grabbed) else expanded


def select_file_in_open_dialog(path):
    """Fill and confirm the native Open dialog with ``path``.

    Called after Selenium clicks a file input: the dialog appears, this
    keyword activates it, focuses the file-name field, pastes the full path,
    presses Enter, and waits for the dialog to close.
    """
    expanded = os.path.expandvars(path)

    hwnd = None
    deadline = time.time() + 15
    while time.time() < deadline:
        hwnd = _find_open_dialog()
        if hwnd:
            break
        time.sleep(0.5)
    if hwnd is None:
        raise RuntimeError('The Open file dialog did not appear within 15s')

    _activate(hwnd)

    # The file-name field is the last Edit child of the dialog.
    for child_hwnd, child_cls in _enum_child_controls(hwnd):
        if child_cls == 'Edit':
            user32.SetFocus(child_hwnd)

    _set_clipboard_text(expanded)
    _shortcut(VK_CONTROL, key=VK_V)          # paste the full path
    time.sleep(0.3)
    _press_enter()

    # Wait for the dialog to close; retry Enter if it stays open.
    for _attempt in range(3):
        close_deadline = time.time() + 3
        while time.time() < close_deadline:
            if not user32.IsWindow(hwnd):
                return expanded
            time.sleep(0.2)
        if not user32.IsWindow(hwnd):
            return expanded
        _press_enter()
        time.sleep(0.3)
    raise RuntimeError('The Open dialog did not close after selecting the file')
