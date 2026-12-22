import tkinter as tk
from tkinter import messagebox
import keyboard
import pyperclip
import threading
import queue
import json
import time
import ctypes
import os
import sys
import winreg

APP_NAME = "KEYFIX"

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SETTINGS_REG_PATH = r"Software\KEYFIX"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "KEYFIX"

BG = "#0a0a0a"
CARD = "#121212"
BORDER = "#262626"
KEY_BG = "#181818"
KEY_HOVER = "#242424"
KEY_ACTIVE = "#ffffff"
TEXT = "#ffffff"
MUTED = "#7a7a7a"
SUCCESS = "#e5e5e5"

PAIRS = {
    "`": "ё", "~": "Ё",
    "q": "й", "w": "ц", "e": "у", "r": "к", "t": "е",
    "y": "н", "u": "г", "i": "ш", "o": "щ", "p": "з",
    "[": "х", "{": "Х", "]": "ъ", "}": "Ъ",
    "a": "ф", "s": "ы", "d": "в", "f": "а", "g": "п",
    "h": "р", "j": "о", "k": "л", "l": "д",
    ";": "ж", ":": "Ж", "'": "э", '"': "Э",
    "z": "я", "x": "ч", "c": "с", "v": "м", "b": "и",
    "n": "т", "m": "ь", ",": "б", "<": "Б", ".": "ю", ">": "Ю",
    "/": ".", "?": ",", "@": '"', "#": "№", "$": ";", "^": ":", "&": "?"
}

TRANSLATE = {}
for en, ru in PAIRS.items():
    TRANSLATE[en] = ru
    TRANSLATE[ru] = en
    if en.isalpha():
        TRANSLATE[en.upper()] = ru.upper()
        TRANSLATE[ru.upper()] = en.upper()

VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_INSERT = 0x2D
VK_HOME = 0x24
VK_END = 0x23
VK_LEFT = 0x25
VK_RIGHT = 0x27
KEYEVENTF_KEYUP = 0x0002

user32 = ctypes.windll.user32


def send_vk_combo(*vk_codes):
    for vk in vk_codes:
        user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.015)
    for vk in reversed(vk_codes):
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def release_user_modifiers():
    for vk in (VK_CONTROL, VK_SHIFT, VK_MENU, VK_LWIN):
        if user32.GetAsyncKeyState(vk) & 0x8000:
            user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def convert_layout(text):
    ru_chars = set("абвгдеёжзийклмнопрстуфхцчшщъыьэюя")
    en_chars = set("abcdefghijklmnopqrstuvwxyz")
    ru_count = sum(1 for ch in text.lower() if ch in ru_chars)
    en_count = sum(1 for ch in text.lower() if ch in en_chars)

    if ru_count == 0 and en_count == 0:
        return text, None

    direction = "en_to_ru" if en_count >= ru_count else "ru_to_en"
    converted = "".join(TRANSLATE.get(ch, ch) for ch in text)
    return converted, direction


def switch_system_layout(direction):
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return
        layout_id = "00000419" if direction == "en_to_ru" else "00000409"
        hkl = user32.LoadKeyboardLayoutW(layout_id, 0x00000001)
        user32.PostMessageW(hwnd, 0x0050, 0, hkl)

        thread_id = user32.GetWindowThreadProcessId(hwnd, None)
        curr_thread = ctypes.windll.kernel32.GetCurrentThreadId()
        if thread_id and thread_id != curr_thread:
            user32.AttachThreadInput(curr_thread, thread_id, True)
            focus_hwnd = user32.GetFocus()
            if focus_hwnd:
                user32.PostMessageW(focus_hwnd, 0x0050, 0, hkl)
            user32.AttachThreadInput(curr_thread, thread_id, False)
    except Exception:
        pass


def wait_clipboard_change(marker, timeout=0.35):
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        try:
            data = pyperclip.paste()
            if data != marker:
                return data
        except Exception:
            pass
        time.sleep(0.01)
    return ""


class KeyFixer:
    MODIFIERS = ("ctrl", "shift", "alt", "windows")

    def __init__(self, root):
        self.root = root
        self.root.title("KEYFIX")
        self.root.geometry("760x640")
        self.root.resizable(False, False)
        self.root.configure(bg=BG)

        self.selected_modifiers = list()
        self.selected_key = "pause"
        self.mode = "line"
        self.hotkey_handle = None
        self.busy = False
        self.lock = threading.Lock()
        self.events = queue.Queue()
        self.buttons = dict()

        self.load_settings()
        self.autostart_enabled = self.is_autostart_enabled()
        self.build_ui()
        self.apply_hotkey()

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(50, self.process_events)

    def load_settings(self):
        #  отдельный файл не создаётся.
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SETTINGS_REG_PATH) as key:
                raw, _ = winreg.QueryValueEx(key, "Settings")
            data = json.loads(raw)
            self.selected_modifiers = [
                m for m in data.get("modifiers", []) if m in self.MODIFIERS
            ]
            self.selected_key = data.get("key", "pause")
            self.mode = data.get("mode", "line")
        except (OSError, ValueError, TypeError):
            self.selected_modifiers = []
            self.selected_key = "pause"
            self.mode = "line"

    def write_settings_to_registry(self):
        data = {
            "modifiers": self.selected_modifiers,
            "key": self.selected_key,
            "mode": self.mode
        }
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, SETTINGS_REG_PATH) as key:
            winreg.SetValueEx(
                key, "Settings", 0, winreg.REG_SZ,
                json.dumps(data, ensure_ascii=False)
            )

    def startup_command(self):
        if getattr(sys, "frozen", False):
            executable = sys.executable
            return f'"{executable}"'

        python_exe = sys.executable
        folder = os.path.dirname(python_exe)
        pythonw_exe = os.path.join(folder, "pythonw.exe")
        if os.path.exists(pythonw_exe):
            python_exe = pythonw_exe
        script_path = os.path.abspath(__file__)
        return f'"{python_exe}" "{script_path}"'

    def is_autostart_enabled(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH) as key:
                command, _ = winreg.QueryValueEx(key, RUN_VALUE_NAME)
            return bool(command)
        except OSError:
            return False

    def toggle_autostart(self):
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH) as key:
                if self.autostart_enabled:
                    try:
                        winreg.DeleteValue(key, RUN_VALUE_NAME)
                    except FileNotFoundError:
                        pass
                    self.autostart_enabled = False
                    self.set_status("Автозапуск выключен", MUTED)
                else:
                    winreg.SetValueEx(
                        key, RUN_VALUE_NAME, 0, winreg.REG_SZ,
                        self.startup_command()
                    )
                    self.autostart_enabled = True
                    self.set_status("KEYFIX будет запускаться вместе с Windows", SUCCESS)
            self.update_autostart_button()
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"Не удалось изменить автозапуск:\\n{exc}")

    def update_autostart_button(self):
        if hasattr(self, "autostart_btn"):
            state = "ВКЛ" if self.autostart_enabled else "ВЫКЛ"
            self.autostart_btn.configure(
                text=f"АВТОЗАПУСК: {state}",
                bg=KEY_ACTIVE if self.autostart_enabled else KEY_BG,
                fg=BG if self.autostart_enabled else TEXT
            )

    def make_card(self, parent, padx=18, pady=14):
        return tk.Frame(
            parent, bg=CARD,
            highlightbackground=BORDER, highlightthickness=1,
            padx=padx, pady=pady
        )

    def build_ui(self):
        container = tk.Frame(self.root, bg=BG, padx=24, pady=20)
        container.pack(fill="both", expand=True)

        header = tk.Frame(container, bg=BG)
        header.pack(fill="x", pady=(0, 16))

        tk.Label(
            header, text="KEYFIX", bg=BG, fg=TEXT,
            font=("Segoe UI", 20, "bold")
        ).pack(side="left")

        tk.Label(
            header, text="ИСПРАВИТЕЛЬ РАСКЛАДКИ", bg=BG, fg=MUTED,
            font=("Segoe UI", 8, "bold")
        ).pack(side="right", pady=(10, 0))

        hot_card = self.make_card(container)
        hot_card.pack(fill="x", pady=(0, 12))

        top_row = tk.Frame(hot_card, bg=CARD)
        top_row.pack(fill="x", pady=(0, 12))

        tk.Label(
            top_row, text="ГОРЯЧАЯ КЛАВИША", bg=CARD, fg=MUTED,
            font=("Segoe UI", 8, "bold")
        ).pack(side="left")

        self.hotkey_label = tk.Label(
            top_row, text="", bg=CARD, fg=TEXT,
            font=("Segoe UI", 13, "bold")
        )
        self.hotkey_label.pack(side="right")

        rows = (
            ("ESC", "F1", "F2", "F3", "F4", "F8", "F9", "F10", "F11", "F12", "PAUSE"),
            ("~", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "="),
            ("TAB", "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "[", "]"),
            ("CAPS", "A", "S", "D", "F", "G", "H", "J", "K", "L", ";", "'"),
            ("SHIFT", "Z", "X", "C", "V", "B", "N", "M", ",", ".", "/", "ENTER"),
            ("CTRL", "WIN", "ALT", "SPACE", "ALT", "CTRL")
        )

        key_map = {
            "win": "windows",
            "~": "`",
            "pause": "pause",
            "caps": "caps lock"
        }

        kb_frame = tk.Frame(hot_card, bg=CARD)
        kb_frame.pack(pady=(2, 8))

        for row in rows:
            r_frame = tk.Frame(kb_frame, bg=CARD)
            r_frame.pack(pady=2)
            for label in row:
                raw = label.lower()
                key_name = key_map.get(raw, raw)

                width = 4
                if label == "SPACE":
                    width = 16
                elif label in ("SHIFT", "ENTER", "CAPS", "CTRL", "TAB", "ALT", "WIN", "PAUSE"):
                    width = 6

                btn = tk.Button(
                    r_frame, text=label, width=width, height=1,
                    command=lambda k=key_name: self.toggle_key(k),
                    bg=KEY_BG, fg=TEXT,
                    activebackground=KEY_ACTIVE, activeforeground=BG,
                    relief="flat", bd=0,
                    highlightbackground=BORDER, highlightthickness=1,
                    font=("Segoe UI", 8, "bold"), cursor="hand2", pady=5
                )
                btn.pack(side="left", padx=2)
                self.buttons.setdefault(key_name, list()).append(btn)

        hint_row = tk.Frame(hot_card, bg=CARD)
        hint_row.pack(fill="x", pady=(6, 0))

        tk.Label(
            hint_row,
            text="Выбери любую одну клавишу или любую комбинацию с модификаторами",
            bg=CARD, fg=MUTED, font=("Segoe UI", 8)
        ).pack(side="left")

        tk.Button(
            hint_row, text="Очистить", command=self.clear_selection,
            bg=KEY_BG, fg=TEXT, activebackground=KEY_HOVER, activeforeground=TEXT,
            relief="flat", bd=0, padx=10, pady=2,
            highlightbackground=BORDER, highlightthickness=1,
            font=("Segoe UI", 8), cursor="hand2"
        ).pack(side="right")

        mode_card = self.make_card(container, padx=18, pady=12)
        mode_card.pack(fill="x", pady=(0, 14))

        tk.Label(
            mode_card, text="ЕСЛИ ТЕКСТ НЕ ВЫДЕЛЕН", bg=CARD, fg=MUTED,
            font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", pady=(0, 6))

        self.mode_var = tk.StringVar(value=self.mode)
        modes = (
            ("Исправлять всю текущую строку", "line"),
            ("Исправлять только последнее слово перед курсором", "word")
        )
        for text, val in modes:
            tk.Radiobutton(
                mode_card, text=text, variable=self.mode_var, value=val,
                bg=CARD, fg=TEXT, activebackground=CARD, activeforeground=TEXT,
                selectcolor=BG, font=("Segoe UI", 9), cursor="hand2"
            ).pack(anchor="w", pady=2)

        action_row = tk.Frame(container, bg=BG)
        action_row.pack(fill="x", pady=(0, 10))

        save_btn = tk.Button(
            action_row, text="ПРИМЕНИТЬ И СОХРАНИТЬ",
            command=self.save_settings,
            bg=TEXT, fg=BG,
            activebackground="#d4d4d4", activeforeground=BG,
            relief="flat", bd=0, pady=11,
            font=("Segoe UI", 9, "bold"), cursor="hand2"
        )
        save_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.autostart_btn = tk.Button(
            action_row, text="",
            command=self.toggle_autostart,
            bg=KEY_BG, fg=TEXT,
            activebackground=KEY_HOVER, activeforeground=TEXT,
            relief="flat", bd=0, pady=11,
            font=("Segoe UI", 9, "bold"), cursor="hand2"
        )
        self.autostart_btn.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.update_autostart_button()

        self.status_label = tk.Label(
            container, text="●  Готов к работе", bg=BG, fg=MUTED,
            font=("Segoe UI", 8, "bold")
        )
        self.status_label.pack(anchor="w")

        self.refresh_keyboard()

    def toggle_key(self, key):
        if key in self.MODIFIERS:
            if key in self.selected_modifiers:
                self.selected_modifiers.remove(key)
            else:
                self.selected_modifiers.append(key)
        else:
            self.selected_key = "" if self.selected_key == key else key
        self.refresh_keyboard()

    def clear_selection(self):
        self.selected_modifiers = []
        self.selected_key = ""
        self.refresh_keyboard()

    def format_hotkey_display(self):
        names = {"windows": "WIN", "space": "SPACE", "caps lock": "CAPS", "`": "~"}
        parts = [names.get(m, m.upper()) for m in self.MODIFIERS if m in self.selected_modifiers]
        if self.selected_key:
            parts.append(names.get(self.selected_key, self.selected_key.upper()))
        return " + ".join(parts) if parts else "НЕ ВЫБРАНО"

    def refresh_keyboard(self):
        active_set = set(self.selected_modifiers)
        if self.selected_key:
            active_set.add(self.selected_key)
        for key_name, btn_list in self.buttons.items():
            is_active = key_name in active_set
            for btn in btn_list:
                btn.configure(
                    bg=KEY_ACTIVE if is_active else KEY_BG,
                    fg=BG if is_active else TEXT
                )
        self.hotkey_label.configure(text=self.format_hotkey_display())

    def build_hotkey_string(self):
        parts = [m for m in self.MODIFIERS if m in self.selected_modifiers]
        if self.selected_key:
            parts.append(self.selected_key)
        return "+".join(parts)

    def save_settings(self):
        self.mode = self.mode_var.get()
        combo = self.build_hotkey_string()
        if not self.selected_key:
            messagebox.showwarning(APP_NAME, "Выбери основную клавишу.")
            return
        try:
            self.write_settings_to_registry()
            self.apply_hotkey()
            self.set_status("Настройки сохранены", SUCCESS)
        except Exception as exc:
            messagebox.showerror(APP_NAME, str(exc))

    def apply_hotkey(self):
        try:
            if self.hotkey_handle is not None:
                keyboard.remove_hotkey(self.hotkey_handle)
                self.hotkey_handle = None
            combo = self.build_hotkey_string()
            if not self.selected_key:
                self.set_status("Горячая клавиша не задана", MUTED)
                return
            self.hotkey_handle = keyboard.add_hotkey(
                combo, self.trigger_fix, suppress=True
            )
            self.set_status(f"Активно: {self.format_hotkey_display()}", TEXT)
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"Ошибка назначения клавиши:\\n{exc}")

    def trigger_fix(self):
        with self.lock:
            if self.busy:
                return
            self.busy = True
        threading.Thread(target=self.fix_worker, daemon=True).start()

    def fix_worker(self):
        old_clipboard = ""
        has_backup = False
        marker = "KEYFIX_TMP_9481"
        try:
            try:
                old_clipboard = pyperclip.paste()
                has_backup = True
            except Exception:
                pass
            time.sleep(0.03)
            release_user_modifiers()
            pyperclip.copy(marker)
            send_vk_combo(VK_CONTROL, VK_INSERT)
            selected = wait_clipboard_change(marker, timeout=0.22)
            if not selected:
                if self.mode == "word":
                    send_vk_combo(VK_CONTROL, VK_SHIFT, VK_LEFT)
                else:
                    send_vk_combo(VK_HOME)
                    send_vk_combo(VK_SHIFT, VK_END)
                time.sleep(0.02)
                pyperclip.copy(marker)
                send_vk_combo(VK_CONTROL, VK_INSERT)
                selected = wait_clipboard_change(marker, timeout=0.25)
            if not selected:
                self.set_status("Текст не найден", MUTED)
                return
            converted, direction = convert_layout(selected)
            if not direction or converted == selected:
                self.set_status("Изменения не требуются", MUTED)
                return
            pyperclip.copy(converted)
            time.sleep(0.02)
            release_user_modifiers()
            send_vk_combo(VK_SHIFT, VK_INSERT)
            switch_system_layout(direction)
            self.set_status("Раскладка исправлена", SUCCESS)
        except Exception as exc:
            self.set_status(f"Ошибка: {exc}", MUTED)
        finally:
            time.sleep(0.15)
            if has_backup:
                try:
                    pyperclip.copy(old_clipboard)
                except Exception:
                    pass
            with self.lock:
                self.busy = False

    def set_status(self, text, color=MUTED):
        self.events.put((text, color))

    def process_events(self):
        try:
            while True:
                text, color = self.events.get_nowait()
                self.status_label.configure(text=f"●  {text}", fg=color)
        except queue.Empty:
            pass
        self.root.after(50, self.process_events)

    def close(self):
        try:
            if self.hotkey_handle is not None:
                keyboard.remove_hotkey(self.hotkey_handle)
        except Exception:
            pass
        self.root.destroy()


def ensure_single_instance():
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, r"Global\KEYFIX_SINGLE_INSTANCE_MUTEX")
    if ctypes.windll.kernel32.GetLastError() == 183:
        hwnd = user32.FindWindowW(None, "KEYFIX")
        if hwnd:
            user32.ShowWindow(hwnd, 9)
            user32.SetForegroundWindow(hwnd)
        sys.exit(0)
    return mutex


if __name__ == "__main__":
    _mutex = ensure_single_instance()
    root = tk.Tk()
    app = KeyFixer(root)
    root.mainloop()
import tkinter as tk
from tkinter import messagebox
import keyboard
import pyperclip
import threading
import queue
import json
import time
import ctypes
import os
import sys
import winreg

APP_NAME = "KEYFIX"

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SETTINGS_REG_PATH = r"Software\KEYFIX"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "KEYFIX"

BG = "#0a0a0a"
CARD = "#121212"
BORDER = "#262626"
KEY_BG = "#181818"
KEY_HOVER = "#242424"
KEY_ACTIVE = "#ffffff"
TEXT = "#ffffff"
MUTED = "#7a7a7a"
SUCCESS = "#e5e5e5"

PAIRS = {
    "`": "ё", "~": "Ё",
    "q": "й", "w": "ц", "e": "у", "r": "к", "t": "е",
    "y": "н", "u": "г", "i": "ш", "o": "щ", "p": "з",
    "[": "х", "{": "Х", "]": "ъ", "}": "Ъ",
    "a": "ф", "s": "ы", "d": "в", "f": "а", "g": "п",
    "h": "р", "j": "о", "k": "л", "l": "д",
    ";": "ж", ":": "Ж", "'": "э", '"': "Э",
    "z": "я", "x": "ч", "c": "с", "v": "м", "b": "и",
    "n": "т", "m": "ь", ",": "б", "<": "Б", ".": "ю", ">": "Ю",
    "/": ".", "?": ",", "@": '"', "#": "№", "$": ";", "^": ":", "&": "?"
}

TRANSLATE = {}
for en, ru in PAIRS.items():
    TRANSLATE[en] = ru
    TRANSLATE[ru] = en
    if en.isalpha():
        TRANSLATE[en.upper()] = ru.upper()
        TRANSLATE[ru.upper()] = en.upper()

VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_INSERT = 0x2D
VK_HOME = 0x24
VK_END = 0x23
VK_LEFT = 0x25
VK_RIGHT = 0x27
KEYEVENTF_KEYUP = 0x0002

user32 = ctypes.windll.user32


def send_vk_combo(*vk_codes):
    for vk in vk_codes:
        user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.015)
    for vk in reversed(vk_codes):
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def release_user_modifiers():
    for vk in (VK_CONTROL, VK_SHIFT, VK_MENU, VK_LWIN):
        if user32.GetAsyncKeyState(vk) & 0x8000:
            user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def convert_layout(text):
    ru_chars = set("абвгдеёжзийклмнопрстуфхцчшщъыьэюя")
    en_chars = set("abcdefghijklmnopqrstuvwxyz")
    ru_count = sum(1 for ch in text.lower() if ch in ru_chars)
    en_count = sum(1 for ch in text.lower() if ch in en_chars)

    if ru_count == 0 and en_count == 0:
        return text, None

    direction = "en_to_ru" if en_count >= ru_count else "ru_to_en"
    converted = "".join(TRANSLATE.get(ch, ch) for ch in text)
    return converted, direction


def switch_system_layout(direction):
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return
        layout_id = "00000419" if direction == "en_to_ru" else "00000409"
        hkl = user32.LoadKeyboardLayoutW(layout_id, 0x00000001)
        user32.PostMessageW(hwnd, 0x0050, 0, hkl)

        thread_id = user32.GetWindowThreadProcessId(hwnd, None)
        curr_thread = ctypes.windll.kernel32.GetCurrentThreadId()
        if thread_id and thread_id != curr_thread:
            user32.AttachThreadInput(curr_thread, thread_id, True)
            focus_hwnd = user32.GetFocus()
            if focus_hwnd:
                user32.PostMessageW(focus_hwnd, 0x0050, 0, hkl)
            user32.AttachThreadInput(curr_thread, thread_id, False)
    except Exception:
        pass


def wait_clipboard_change(marker, timeout=0.35):
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        try:
            data = pyperclip.paste()
            if data != marker:
                return data
        except Exception:
            pass
        time.sleep(0.01)
    return ""


class KeyFixer:
    MODIFIERS = ("ctrl", "shift", "alt", "windows")

    def __init__(self, root):
        self.root = root
        self.root.title("KEYFIX")
        self.root.geometry("760x640")
        self.root.resizable(False, False)
        self.root.configure(bg=BG)

        self.selected_modifiers = list()
        self.selected_key = "pause"
        self.mode = "line"
        self.hotkey_handle = None
        self.busy = False
        self.lock = threading.Lock()
        self.events = queue.Queue()
        self.buttons = dict()

        self.load_settings()
        self.autostart_enabled = self.is_autostart_enabled()
        self.build_ui()
        self.apply_hotkey()

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(50, self.process_events)

    def load_settings(self):
        # файл не создаётся.
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SETTINGS_REG_PATH) as key:
                raw, _ = winreg.QueryValueEx(key, "Settings")
            data = json.loads(raw)
            self.selected_modifiers = [
                m for m in data.get("modifiers", []) if m in self.MODIFIERS
            ]
            self.selected_key = data.get("key", "pause")
            self.mode = data.get("mode", "line")
        except (OSError, ValueError, TypeError):
            self.selected_modifiers = []
            self.selected_key = "pause"
            self.mode = "line"

    def write_settings_to_registry(self):
        data = {
            "modifiers": self.selected_modifiers,
            "key": self.selected_key,
            "mode": self.mode
        }
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, SETTINGS_REG_PATH) as key:
            winreg.SetValueEx(
                key, "Settings", 0, winreg.REG_SZ,
                json.dumps(data, ensure_ascii=False)
            )

    def startup_command(self):
        if getattr(sys, "frozen", False):
            executable = sys.executable
            return f'"{executable}"'

        python_exe = sys.executable
        folder = os.path.dirname(python_exe)
        pythonw_exe = os.path.join(folder, "pythonw.exe")
        if os.path.exists(pythonw_exe):
            python_exe = pythonw_exe
        script_path = os.path.abspath(__file__)
        return f'"{python_exe}" "{script_path}"'

    def is_autostart_enabled(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH) as key:
                command, _ = winreg.QueryValueEx(key, RUN_VALUE_NAME)
            return bool(command)
        except OSError:
            return False

    def toggle_autostart(self):
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH) as key:
                if self.autostart_enabled:
                    try:
                        winreg.DeleteValue(key, RUN_VALUE_NAME)
                    except FileNotFoundError:
                        pass
                    self.autostart_enabled = False
                    self.set_status("Автозапуск выключен", MUTED)
                else:
                    winreg.SetValueEx(
                        key, RUN_VALUE_NAME, 0, winreg.REG_SZ,
                        self.startup_command()
                    )
                    self.autostart_enabled = True
                    self.set_status("KEYFIX будет запускаться вместе с Windows", SUCCESS)
            self.update_autostart_button()
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"Не удалось изменить автозапуск:\\n{exc}")

    def update_autostart_button(self):
        if hasattr(self, "autostart_btn"):
            state = "ВКЛ" if self.autostart_enabled else "ВЫКЛ"
            self.autostart_btn.configure(
                text=f"АВТОЗАПУСК: {state}",
                bg=KEY_ACTIVE if self.autostart_enabled else KEY_BG,
                fg=BG if self.autostart_enabled else TEXT
            )

    def make_card(self, parent, padx=18, pady=14):
        return tk.Frame(
            parent, bg=CARD,
            highlightbackground=BORDER, highlightthickness=1,
            padx=padx, pady=pady
        )

    def build_ui(self):
        container = tk.Frame(self.root, bg=BG, padx=24, pady=20)
        container.pack(fill="both", expand=True)

        header = tk.Frame(container, bg=BG)
        header.pack(fill="x", pady=(0, 16))

        tk.Label(
            header, text="KEYFIX", bg=BG, fg=TEXT,
            font=("Segoe UI", 20, "bold")
        ).pack(side="left")

        tk.Label(
            header, text="ИСПРАВИТЕЛЬ РАСКЛАДКИ", bg=BG, fg=MUTED,
            font=("Segoe UI", 8, "bold")
        ).pack(side="right", pady=(10, 0))

        hot_card = self.make_card(container)
        hot_card.pack(fill="x", pady=(0, 12))

        top_row = tk.Frame(hot_card, bg=CARD)
        top_row.pack(fill="x", pady=(0, 12))

        tk.Label(
            top_row, text="ГОРЯЧАЯ КЛАВИША", bg=CARD, fg=MUTED,
            font=("Segoe UI", 8, "bold")
        ).pack(side="left")

        self.hotkey_label = tk.Label(
            top_row, text="", bg=CARD, fg=TEXT,
            font=("Segoe UI", 13, "bold")
        )
        self.hotkey_label.pack(side="right")

        rows = (
            ("ESC", "F1", "F2", "F3", "F4", "F8", "F9", "F10", "F11", "F12", "PAUSE"),
            ("~", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "="),
            ("TAB", "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "[", "]"),
            ("CAPS", "A", "S", "D", "F", "G", "H", "J", "K", "L", ";", "'"),
            ("SHIFT", "Z", "X", "C", "V", "B", "N", "M", ",", ".", "/", "ENTER"),
            ("CTRL", "WIN", "ALT", "SPACE", "ALT", "CTRL")
        )

        key_map = {
            "win": "windows",
            "~": "`",
            "pause": "pause",
            "caps": "caps lock"
        }

        kb_frame = tk.Frame(hot_card, bg=CARD)
        kb_frame.pack(pady=(2, 8))

        for row in rows:
            r_frame = tk.Frame(kb_frame, bg=CARD)
            r_frame.pack(pady=2)
            for label in row:
                raw = label.lower()
                key_name = key_map.get(raw, raw)

                width = 4
                if label == "SPACE":
                    width = 16
                elif label in ("SHIFT", "ENTER", "CAPS", "CTRL", "TAB", "ALT", "WIN", "PAUSE"):
                    width = 6

                btn = tk.Button(
                    r_frame, text=label, width=width, height=1,
                    command=lambda k=key_name: self.toggle_key(k),
                    bg=KEY_BG, fg=TEXT,
                    activebackground=KEY_ACTIVE, activeforeground=BG,
                    relief="flat", bd=0,
                    highlightbackground=BORDER, highlightthickness=1,
                    font=("Segoe UI", 8, "bold"), cursor="hand2", pady=5
                )
                btn.pack(side="left", padx=2)
                self.buttons.setdefault(key_name, list()).append(btn)

        hint_row = tk.Frame(hot_card, bg=CARD)
        hint_row.pack(fill="x", pady=(6, 0))

        tk.Label(
            hint_row,
            text="Выбери любую одну клавишу или любую комбинацию с модификаторами",
            bg=CARD, fg=MUTED, font=("Segoe UI", 8)
        ).pack(side="left")

        tk.Button(
            hint_row, text="Очистить", command=self.clear_selection,
            bg=KEY_BG, fg=TEXT, activebackground=KEY_HOVER, activeforeground=TEXT,
            relief="flat", bd=0, padx=10, pady=2,
            highlightbackground=BORDER, highlightthickness=1,
            font=("Segoe UI", 8), cursor="hand2"
        ).pack(side="right")

        mode_card = self.make_card(container, padx=18, pady=12)
        mode_card.pack(fill="x", pady=(0, 14))

        tk.Label(
            mode_card, text="ЕСЛИ ТЕКСТ НЕ ВЫДЕЛЕН", bg=CARD, fg=MUTED,
            font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", pady=(0, 6))

        self.mode_var = tk.StringVar(value=self.mode)
        modes = (
            ("Исправлять всю текущую строку", "line"),
            ("Исправлять только последнее слово перед курсором", "word")
        )
        for text, val in modes:
            tk.Radiobutton(
                mode_card, text=text, variable=self.mode_var, value=val,
                bg=CARD, fg=TEXT, activebackground=CARD, activeforeground=TEXT,
                selectcolor=BG, font=("Segoe UI", 9), cursor="hand2"
            ).pack(anchor="w", pady=2)

        action_row = tk.Frame(container, bg=BG)
        action_row.pack(fill="x", pady=(0, 10))

        save_btn = tk.Button(
            action_row, text="ПРИМЕНИТЬ И СОХРАНИТЬ",
            command=self.save_settings,
            bg=TEXT, fg=BG,
            activebackground="#d4d4d4", activeforeground=BG,
            relief="flat", bd=0, pady=11,
            font=("Segoe UI", 9, "bold"), cursor="hand2"
        )
        save_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.autostart_btn = tk.Button(
            action_row, text="",
            command=self.toggle_autostart,
            bg=KEY_BG, fg=TEXT,
            activebackground=KEY_HOVER, activeforeground=TEXT,
            relief="flat", bd=0, pady=11,
            font=("Segoe UI", 9, "bold"), cursor="hand2"
        )
        self.autostart_btn.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.update_autostart_button()

        self.status_label = tk.Label(
            container, text="●  Готов к работе", bg=BG, fg=MUTED,
            font=("Segoe UI", 8, "bold")
        )
        self.status_label.pack(anchor="w")

        self.refresh_keyboard()

    def toggle_key(self, key):
        if key in self.MODIFIERS:
            if key in self.selected_modifiers:
                self.selected_modifiers.remove(key)
            else:
                self.selected_modifiers.append(key)
        else:
            self.selected_key = "" if self.selected_key == key else key
        self.refresh_keyboard()

    def clear_selection(self):
        self.selected_modifiers = []
        self.selected_key = ""
        self.refresh_keyboard()

    def format_hotkey_display(self):
        names = {"windows": "WIN", "space": "SPACE", "caps lock": "CAPS", "`": "~"}
        parts = [names.get(m, m.upper()) for m in self.MODIFIERS if m in self.selected_modifiers]
        if self.selected_key:
            parts.append(names.get(self.selected_key, self.selected_key.upper()))
        return " + ".join(parts) if parts else "НЕ ВЫБРАНО"

    def refresh_keyboard(self):
        active_set = set(self.selected_modifiers)
        if self.selected_key:
            active_set.add(self.selected_key)
        for key_name, btn_list in self.buttons.items():
            is_active = key_name in active_set
            for btn in btn_list:
                btn.configure(
                    bg=KEY_ACTIVE if is_active else KEY_BG,
                    fg=BG if is_active else TEXT
                )
        self.hotkey_label.configure(text=self.format_hotkey_display())

    def build_hotkey_string(self):
        parts = [m for m in self.MODIFIERS if m in self.selected_modifiers]
        if self.selected_key:
            parts.append(self.selected_key)
        return "+".join(parts)

    def save_settings(self):
        self.mode = self.mode_var.get()
        combo = self.build_hotkey_string()
        if not self.selected_key:
            messagebox.showwarning(APP_NAME, "Выбери основную клавишу.")
            return
        try:
            self.write_settings_to_registry()
            self.apply_hotkey()
            self.set_status("Настройки сохранены", SUCCESS)
        except Exception as exc:
            messagebox.showerror(APP_NAME, str(exc))

    def apply_hotkey(self):
        try:
            if self.hotkey_handle is not None:
                keyboard.remove_hotkey(self.hotkey_handle)
                self.hotkey_handle = None
            combo = self.build_hotkey_string()
            if not self.selected_key:
                self.set_status("Горячая клавиша не задана", MUTED)
                return
            self.hotkey_handle = keyboard.add_hotkey(
                combo, self.trigger_fix, suppress=True
            )
            self.set_status(f"Активно: {self.format_hotkey_display()}", TEXT)
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"Ошибка назначения клавиши:\\n{exc}")

    def trigger_fix(self):
        with self.lock:
            if self.busy:
                return
            self.busy = True
        threading.Thread(target=self.fix_worker, daemon=True).start()

    def fix_worker(self):
        old_clipboard = ""
        has_backup = False
        marker = "KEYFIX_TMP_9481"
        try:
            try:
                old_clipboard = pyperclip.paste()
                has_backup = True
            except Exception:
                pass
            time.sleep(0.03)
            release_user_modifiers()
            pyperclip.copy(marker)
            send_vk_combo(VK_CONTROL, VK_INSERT)
            selected = wait_clipboard_change(marker, timeout=0.22)
            if not selected:
                if self.mode == "word":
                    send_vk_combo(VK_CONTROL, VK_SHIFT, VK_LEFT)
                else:
                    send_vk_combo(VK_HOME)
                    send_vk_combo(VK_SHIFT, VK_END)
                time.sleep(0.02)
                pyperclip.copy(marker)
                send_vk_combo(VK_CONTROL, VK_INSERT)
                selected = wait_clipboard_change(marker, timeout=0.25)
            if not selected:
                self.set_status("Текст не найден", MUTED)
                return
            converted, direction = convert_layout(selected)
            if not direction or converted == selected:
                self.set_status("Изменения не требуются", MUTED)
                return
            pyperclip.copy(converted)
            time.sleep(0.02)
            release_user_modifiers()
            send_vk_combo(VK_SHIFT, VK_INSERT)
            switch_system_layout(direction)
            self.set_status("Раскладка исправлена", SUCCESS)
        except Exception as exc:
            self.set_status(f"Ошибка: {exc}", MUTED)
        finally:
            time.sleep(0.15)
            if has_backup:
                try:
                    pyperclip.copy(old_clipboard)
                except Exception:
                    pass
            with self.lock:
                self.busy = False

    def set_status(self, text, color=MUTED):
        self.events.put((text, color))

    def process_events(self):
        try:
            while True:
                text, color = self.events.get_nowait()
                self.status_label.configure(text=f"●  {text}", fg=color)
        except queue.Empty:
            pass
        self.root.after(50, self.process_events)

    def close(self):
        try:
            if self.hotkey_handle is not None:
                keyboard.remove_hotkey(self.hotkey_handle)
        except Exception:
            pass
        self.root.destroy()


def ensure_single_instance():
    mutex = ctypes.windll.kernel32.CreateMutexW(
        None, False, r"Global\KEYFIX_SINGLE_INSTANCE_MUTEX"
    )

    if ctypes.windll.kernel32.GetLastError() == 183:
        hwnd = user32.FindWindowW(None, "KEYFIX")
        if hwnd:
            user32.ShowWindow(hwnd, 9)
            user32.SetForegroundWindow(hwnd)
        sys.exit(0)

    return mutex


if __name__ == "__main__":
    _mutex = ensure_single_instance()
    root = tk.Tk()
    app = KeyFixer(root)
    root.mainloop()