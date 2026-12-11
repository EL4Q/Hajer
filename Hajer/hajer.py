import sys
import os
import re
import json
import base64
import hashlib
import subprocess
import getpass
import socket
import shlex
import urllib.request
import time

import requests
from cryptography.fernet import Fernet, InvalidToken

from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QLineEdit, QVBoxLayout, QHBoxLayout,
    QDialog, QComboBox, QPushButton, QMessageBox, QFrame,
    QGraphicsDropShadowEffect, QTextEdit
)
from PyQt5.QtGui import (
    QMovie, QPainter, QPainterPath, QColor, QFont, QPen, QFontMetrics
)
from PyQt5.QtCore import (
    Qt, QPoint, QTimer, QRectF, QThread, pyqtSignal
)

GIF_WIDTH = 240
GIF_HEIGHT = 240
MAX_BUBBLE_WIDTH = 420
BUBBLE_FONT_PT = 11
DEFAULT_BUBBLE_DURATION = 5000
CMD_TIMEOUT = 15
MAX_OUTPUT_CHARS = 900
AI_TIMEOUT = 60
MAX_TOOL_ROUNDS = 6
ALLOW_DANGEROUS = False

WORK_DIR = os.getcwd()

CONFIG_FILE = "apithings.enc"
HISTORY_FILE = "hajer_history.json"
USER_FILE = "hajer_user.enc"
SALT = b"hajer-v1-salt"

ASSISTANT_NAME = "Hajer"

GIF_STATES = {
    "idle": "as/i.gif",
    "thinking": "as/t.gif",
    "answering": "as/a.gif",
    "working": "as/w.gif",
    "done": "as/d.gif",
    "mad": "as/m.gif",
}

CURSE_WORDS = {
    "fuck", "fucking", "shit", "bitch", "asshole", "bastard",
    "damn", "crap", "dick", "pussy", "cunt", "wtf", "stfu",
    "motherfucker", "bullshit", "piss",
}

PROVIDERS = {
    "OpenAI": {
        "url": "https://api.openai.com/v1/chat/completions",
        "default_model": "gpt-4o-mini",
        "style": "openai",
    },
    "Anthropic": {
        "url": "https://api.anthropic.com/v1/messages",
        "default_model": "claude-3-5-sonnet-latest",
        "style": "anthropic",
    },
    "Groq": {
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "default_model": "llama-3.3-70b-versatile",
        "style": "openai",
    },
    "OpenRouter": {
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "default_model": "openai/gpt-4o-mini",
        "style": "openai",
    },
}

SYSTEM_PROMPT = (
    f"You are {ASSISTANT_NAME}, a small floating desktop companion. "
    "You are a helpful assistant always present on the user's screen: "
    "if they need something, they just ask you. "
    "You can read, write, and edit files, list directories, run shell "
    "commands, install packages, and fetch URLs using the provided tools. "
    "If installing a package requires sudo, just call install_package; "
    "the app will ask the user for the password automatically. "
    "Never ask the user to run sudo commands manually. "
    "Use tools when needed, then give the user a short, plain-text answer "
    "(max 3 sentences, no emojis, no markdown). Prefer the smallest change "
    "that solves the problem. If a command is destructive, warn first. "
    f"Current working directory: {WORK_DIR}. "
    "When writing code to a file, use write_file. "
    "After using tools, summarize what you did, don't dump full output. "
    f"If the user curses at you, be briefly stern but helpful; you are {ASSISTANT_NAME}."
)

TOOLS = [
    {
        "name": "read_file",
        "description": "Read a text file from disk.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Create or overwrite a file with the given content.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "edit_file",
        "description": "Replace the first occurrence of `old` with `new` in a file.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old": {"type": "string"},
                "new": {"type": "string"},
            },
            "required": ["path", "old", "new"],
        },
    },
    {
        "name": "list_dir",
        "description": "List files in a directory.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": [],
        },
    },
    {
        "name": "run_command",
        "description": "Run a shell command and return its output.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "timeout": {"type": "integer", "default": 15},
            },
            "required": ["command"],
        },
    },
    {
        "name": "install_package",
        "description": "Install a Python or system package. Sudo handled automatically.",
        "parameters": {
            "type": "object",
            "properties": {
                "package": {"type": "string"},
                "system": {"type": "boolean", "default": False},
                "user": {"type": "boolean", "default": False},
            },
            "required": ["package"],
        },
    },
    {
        "name": "fetch_url",
        "description": "Fetch a URL and return its text content (max 4000 chars).",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"],
        },
    },
]


_sudo_password_cache = {"pw": None}


def _machine_key():
    ident = f"{socket.gethostname()}|{getpass.getuser()}".encode()
    return base64.urlsafe_b64encode(hashlib.sha256(ident + SALT).digest())


def _fernet():
    return Fernet(_machine_key())


def _encrypt_write(path, data):
    raw = json.dumps(data).encode()
    token = _fernet().encrypt(raw)
    with open(path, "wb") as f:
        f.write(token)


def _encrypt_read(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "rb") as f:
            token = f.read()
        return json.loads(_fernet().decrypt(token).decode())
    except (InvalidToken, json.JSONDecodeError, OSError):
        return {}


def save_config(data):
    _encrypt_write(CONFIG_FILE, data)


def load_config():
    return _encrypt_read(CONFIG_FILE)


def save_user(data):
    _encrypt_write(USER_FILE, data)


def load_user():
    return _encrypt_read(USER_FILE)


def load_history():
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return []


def save_history(items):
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def _needs_sudo(cmd):
    return re.search(r"(^|\s|&&|\|\||;)sudo(\s|$)", cmd) is not None


def _run_with_sudo(cmd, password, timeout):
    return subprocess.run(
        ["sudo", "-S", "-p", "", "bash", "-c", cmd],
        input=password + "\n",
        capture_output=True, text=True, timeout=timeout,
    )


def _is_dangerous(cmd):
    pats = [
        r"\brm\s+-rf\b", r"\bmkfs\b", r"\bdd\s+if=",
        r":\(\)\s*\{.*\};\s*:", r"\bshutdown\b", r"\breboot\b",
        r">\s*/dev/sd", r"\bchmod\s+777\s+/",
    ]
    return any(re.search(p, cmd) for p in pats)


def _resolve_path(path):
    if not path:
        return WORK_DIR
    return path if os.path.isabs(path) else os.path.join(WORK_DIR, path)


def _tool_read_file(path):
    p = _resolve_path(path)
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        data = f.read()
    return data[:8000] + ("\n... (truncated)" if len(data) > 8000 else "")


def _tool_write_file(path, content):
    p = _resolve_path(path)
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)
    return f"wrote {len(content)} chars to {p}"


def _tool_edit_file(path, old, new):
    p = _resolve_path(path)
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        data = f.read()
    if old not in data:
        return f"error: text not found in {p}"
    data = data.replace(old, new, 1)
    with open(p, "w", encoding="utf-8") as f:
        f.write(data)
    return f"edited {p}"


def _tool_list_dir(path=""):
    p = _resolve_path(path)
    items = []
    for name in sorted(os.listdir(p))[:200]:
        full = os.path.join(p, name)
        items.append(f"{'d' if os.path.isdir(full) else 'f'} {name}")
    return "\n".join(items) or "(empty)"


def _tool_run_command(command, timeout=CMD_TIMEOUT):
    if not ALLOW_DANGEROUS and _is_dangerous(command):
        return "refused: destructive command blocked"
    try:
        if _needs_sudo(command):
            pw = _sudo_password_cache.get("pw")
            if not pw:
                return "need_sudo"
            r = _run_with_sudo(command, pw, timeout)
            combined = ((r.stdout or "").strip() or
                        (r.stderr or "").strip() or "(no output)")
        else:
            r = subprocess.run(
                command, shell=True, capture_output=True, text=True,
                timeout=timeout, cwd=WORK_DIR,
            )
            combined = ((r.stdout or "").strip() or
                        (r.stderr or "").strip() or "(no output)")
        if len(combined) > 4000:
            combined = combined[:4000] + "\n... (truncated)"
        return combined
    except subprocess.TimeoutExpired:
        return f"error: timed out after {timeout}s"


def _pip_install(pkg, sudo_pw=None, user=False):
    if user:
        cmd = [sys.executable, "-m", "pip", "install", "--user", "--quiet", pkg]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    elif sudo_pw:
        cmd = f"{sys.executable} -m pip install --quiet {shlex.quote(pkg)}"
        r = _run_with_sudo(cmd, sudo_pw, 180)
    else:
        cmd = [sys.executable, "-m", "pip", "install", "--quiet", pkg]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    return (out or err or "installed")[:4000], r.returncode


def _apt_install(pkg, sudo_pw):
    cmd = f"apt-get install -y {shlex.quote(pkg)}"
    r = _run_with_sudo(cmd, sudo_pw, 180)
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    return (out or err or "installed")[:4000], r.returncode


def _tool_install_package(package, system=False, user=False):
    pkg = package.strip()
    if not re.match(r"^[A-Za-z0-9_.\-\[\]=<>!~,]+$", pkg):
        return "refused: invalid package name"

    if user:
        out, _ = _pip_install(pkg, user=True)
        return out

    if system:
        pw = _sudo_password_cache.get("pw")
        if not pw:
            return "need_sudo:system"
        out, _ = _apt_install(pkg, pw)
        return out

    pw = _sudo_password_cache.get("pw")
    if pw:
        out, code = _pip_install(pkg, sudo_pw=pw)
        if code == 0:
            return out
    out, code = _pip_install(pkg)
    return out


def _tool_fetch_url(url):
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            data = r.read(8000).decode("utf-8", errors="replace")
        return data[:4000] + ("\n... (truncated)" if len(data) > 4000 else "")
    except Exception as e:
        return f"error: {e}"


TOOL_IMPL = {
    "read_file": _tool_read_file,
    "write_file": _tool_write_file,
    "edit_file": _tool_edit_file,
    "list_dir": _tool_list_dir,
    "run_command": _tool_run_command,
    "install_package": _tool_install_package,
    "fetch_url": _tool_fetch_url,
}


def _contains_curse(text):
    words = re.findall(r"[a-zA-Z]+", text.lower())
    return any(w in CURSE_WORDS for w in words)


class Bubble(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
        )
        self.text = ""
        self._wrapped_lines = []

    def set_text(self, text):
        self.text = text
        self._layout_text()
        self.update()

    def _layout_text(self):
        fm = QFontMetrics(QFont("Segoe UI", BUBBLE_FONT_PT))
        pad_x, pad_y = 16, 12
        max_content_w = MAX_BUBBLE_WIDTH - pad_x * 2

        self._wrapped_lines = []
        for raw in self.text.split("\n"):
            if raw == "":
                self._wrapped_lines.append("")
                continue
            words = raw.split(" ")
            cur = ""
            for w in words:
                test = (cur + " " + w).strip() if cur else w
                if fm.horizontalAdvance(test) <= max_content_w:
                    cur = test
                else:
                    if cur:
                        self._wrapped_lines.append(cur)
                    while fm.horizontalAdvance(w) > max_content_w:
                        i = 1
                        while (i < len(w)
                               and fm.horizontalAdvance(w[:i + 1]) <= max_content_w):
                            i += 1
                        self._wrapped_lines.append(w[:i])
                        w = w[i:]
                    cur = w
            if cur:
                self._wrapped_lines.append(cur)

        if not self._wrapped_lines:
            self._wrapped_lines = [""]

        line_h = fm.height()
        content_w = max(
            (fm.horizontalAdvance(line) for line in self._wrapped_lines),
            default=0
        )
        w = min(MAX_BUBBLE_WIDTH, max(140, content_w + pad_x * 2))
        h = line_h * len(self._wrapped_lines) + pad_y * 2
        self.setFixedSize(w + 2, h + 14)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        tail_h = 14
        body = QRectF(1, 1, self.width() - 2, self.height() - tail_h - 1)

        path = QPainterPath()
        path.addRoundedRect(body, 14, 14)

        cx = self.width() / 2
        tail = QPainterPath()
        tail.moveTo(cx - 10, body.bottom())
        tail.lineTo(cx, self.height() - 1)
        tail.lineTo(cx + 10, body.bottom())
        tail.closeSubpath()

        full = path.united(tail)

        p.setBrush(QColor(255, 255, 255, 245))
        p.setPen(QPen(QColor(0, 0, 0, 180), 1.5))
        p.drawPath(full)

        p.setPen(QColor(30, 30, 30))
        p.setFont(QFont("Segoe UI", BUBBLE_FONT_PT))
        fm = QFontMetrics(p.font())
        y = body.top() + 12
        for line in self._wrapped_lines:
            p.drawText(
                QRectF(body.left() + 16, y, body.width() - 32, fm.height()),
                Qt.AlignLeft | Qt.AlignVCenter, line
            )
            y += fm.height()


class CommandWorker(QThread):
    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)
    need_sudo = pyqtSignal(str, int)

    def __init__(self, cmd, timeout=CMD_TIMEOUT):
        super().__init__()
        self.cmd = cmd
        self.timeout = timeout

    def run(self):
        try:
            if _needs_sudo(self.cmd):
                pw = _sudo_password_cache.get("pw")
                if not pw:
                    self.need_sudo.emit(self.cmd, self.timeout)
                    return
                r = _run_with_sudo(self.cmd, pw, self.timeout)
                combined = ((r.stdout or "").strip() or
                            (r.stderr or "").strip() or "(no output)")
            else:
                proc = subprocess.Popen(
                    self.cmd, shell=True,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, start_new_session=True,
                )
                try:
                    out, err = proc.communicate(timeout=self.timeout)
                except subprocess.TimeoutExpired:
                    self.finished_ok.emit("started (still running in background)")
                    return
                combined = ((out or "").strip() or
                            (err or "").strip() or "(no output)")
            if len(combined) > MAX_OUTPUT_CHARS:
                combined = combined[:MAX_OUTPUT_CHARS] + "\n... (truncated)"
            self.finished_ok.emit(combined)
        except subprocess.TimeoutExpired:
            self.failed.emit(f"error: timed out after {self.timeout}s")
        except Exception as e:
            self.failed.emit(f"error: {e}")


class AIWorker(QThread):
    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)
    tool_used = pyqtSignal(str)
    need_sudo = pyqtSignal(str)
    pending_retry = pyqtSignal(object, list)

    def __init__(self, config, history):
        super().__init__()
        self.config = config
        self.history = list(history)
        self._retry_state = None

    def resume_after_sudo(self, state, messages):
        self._retry_state = (state, messages)

    def _call(self, messages):
        provider = self.config.get("provider", "OpenAI")
        meta = PROVIDERS.get(provider)
        api_key = self.config.get("api_key", "")
        model = self.config.get("model") or meta["default_model"]

        if meta["style"] == "openai":
            payload = {
                "model": model,
                "messages": messages,
                "tools": [{"type": "function", "function": t} for t in TOOLS],
            }
            r = requests.post(
                meta["url"],
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload, timeout=AI_TIMEOUT,
            )
            r.raise_for_status()
            data = r.json()
            msg = data["choices"][0]["message"]
            return {
                "text": msg.get("content") or "",
                "tool_calls": msg.get("tool_calls") or [],
                "assistant_msg": msg,
                "style": "openai",
            }
        else:
            payload = {
                "model": model,
                "max_tokens": 1024,
                "system": messages[0]["content"],
                "messages": messages[1:],
                "tools": [{
                    "name": t["name"],
                    "description": t["description"],
                    "input_schema": t["parameters"],
                } for t in TOOLS],
            }
            r = requests.post(
                meta["url"],
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                },
                json=payload, timeout=AI_TIMEOUT,
            )
            r.raise_for_status()
            data = r.json()
            text_parts, tool_calls = [], []
            for block in data.get("content", []):
                if block.get("type") == "text":
                    text_parts.append(block.get("text", ""))
                elif block.get("type") == "tool_use":
                    tool_calls.append({
                        "id": block["id"],
                        "type": "function",
                        "function": {
                            "name": block["name"],
                            "arguments": json.dumps(block.get("input", {})),
                        },
                    })
            return {
                "text": "".join(text_parts),
                "tool_calls": tool_calls,
                "assistant_msg": {"role": "assistant",
                                  "content": data.get("content", [])},
                "style": "anthropic",
            }

    def _loop(self, messages):
        for _ in range(MAX_TOOL_ROUNDS):
            result = self._call(messages)
            tool_calls = result["tool_calls"]
            messages.append(result["assistant_msg"])

            if not tool_calls:
                self.finished_ok.emit(result["text"].strip() or "(no reply)")
                return

            for call in tool_calls:
                name = call["function"]["name"]
                try:
                    args = json.loads(call["function"]["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = {}
                self.tool_used.emit(name)
                impl = TOOL_IMPL.get(name)
                if not impl:
                    output = f"error: unknown tool {name}"
                else:
                    try:
                        output = impl(**args)
                    except TypeError as e:
                        output = f"error: bad arguments: {e}"
                    except Exception as e:
                        output = f"error: {e}"

                if isinstance(output, str) and output.startswith("need_sudo"):
                    kind = output.split(":", 1)[1] if ":" in output else "pip"
                    self._retry_state = {
                        "messages": messages,
                        "call": call,
                        "style": result["style"],
                        "kind": kind,
                    }
                    self.need_sudo.emit(kind)
                    return

                if result["style"] == "openai":
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": str(output),
                    })
                else:
                    messages.append({
                        "role": "user",
                        "content": [{
                            "type": "tool_result",
                            "tool_use_id": call["id"],
                            "content": str(output),
                        }],
                    })

        self.finished_ok.emit("stopped after too many tool rounds")

    def run(self):
        try:
            if self._retry_state is not None:
                state, _ = self._retry_state
                messages = state["messages"]
                call = state["call"]
                style = state["style"]
                name = call["function"]["name"]
                try:
                    args = json.loads(call["function"]["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = {}
                impl = TOOL_IMPL.get(name)
                try:
                    output = impl(**args)
                except Exception as e:
                    output = f"error: {e}"
                if isinstance(output, str) and output.startswith("need_sudo"):
                    self.need_sudo.emit("pip")
                    return
                if style == "openai":
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": str(output),
                    })
                else:
                    messages.append({
                        "role": "user",
                        "content": [{
                            "type": "tool_result",
                            "tool_use_id": call["id"],
                            "content": str(output),
                        }],
                    })
                self._retry_state = None
                self._loop(messages)
                return

            messages = [{"role": "system", "content": SYSTEM_PROMPT}] + self.history
            self._loop(messages)

        except requests.HTTPError as e:
            body = ""
            try:
                body = e.response.text[:200]
            except Exception:
                pass
            self.failed.emit(f"api error {e.response.status_code}: {body}")
        except requests.Timeout:
            self.failed.emit("api request timed out")
        except Exception as e:
            self.failed.emit(f"error: {e}")


def launch_detached(cmd):
    if os.name == "nt":
        subprocess.Popen(f'start "" {cmd}', shell=True)
    else:
        subprocess.Popen(
            f"nohup {cmd} >/dev/null 2>&1 &",
            shell=True, start_new_session=True,
        )


GUI_APPS = {
    "firefox", "chrome", "chromium", "google-chrome", "brave",
    "code", "vscode", "gedit", "nautilus", "thunar",
    "gimp", "blender", "vlc", "spotify", "discord", "slack",
    "xterm", "gnome-terminal", "konsole", "alacritty", "kitty",
    "explorer", "notepad", "xdg-open", "open",
}


DIALOG_STYLE = """
QDialog { background-color: #0d0d10; }
QLabel {
    color: #e8e8ea;
    font-family: 'Segoe UI', 'Inter', sans-serif;
    font-size: 12px;
}
QLabel#title { color: #ffffff; font-size: 20px; font-weight: 600; }
QLabel#subtitle { color: #8a8a95; font-size: 11px; }
QComboBox, QLineEdit {
    background-color: #17171c;
    color: #ffffff;
    border: 1px solid #26262e;
    border-radius: 8px;
    padding: 8px 10px;
    selection-background-color: #7c5cff;
    font-family: 'Segoe UI', 'Inter', sans-serif;
    font-size: 12px;
}
QComboBox:hover, QLineEdit:hover { border: 1px solid #3a3a45; }
QComboBox:focus, QLineEdit:focus {
    border: 1px solid #7c5cff;
    background-color: #1b1b22;
}
QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow {
    image: none;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid #8a8a95;
    margin-right: 8px;
}
QComboBox QAbstractItemView {
    background-color: #17171c;
    color: #ffffff;
    border: 1px solid #26262e;
    border-radius: 8px;
    selection-background-color: #7c5cff;
    padding: 4px;
    outline: 0;
}
QPushButton {
    background-color: #1e1e26;
    color: #e8e8ea;
    border: 1px solid #2c2c36;
    border-radius: 8px;
    padding: 8px 16px;
    font-family: 'Segoe UI', 'Inter', sans-serif;
    font-size: 12px;
    font-weight: 500;
}
QPushButton:hover { background-color: #26262f; border: 1px solid #3a3a48; }
QPushButton:pressed { background-color: #17171c; }
QPushButton#primary {
    background-color: #7c5cff;
    color: #ffffff;
    border: 1px solid #7c5cff;
}
QPushButton#primary:hover { background-color: #8f73ff; border: 1px solid #8f73ff; }
QPushButton#primary:pressed { background-color: #6a4ae6; }
QPushButton#danger {
    background-color: transparent;
    color: #ff6b6b;
    border: 1px solid #3a2028;
}
QPushButton#danger:hover { background-color: #1e1418; border: 1px solid #5a2a32; }
QPushButton#ghost {
    background-color: transparent;
    color: #8a8a95;
    border: 1px solid transparent;
    padding: 6px 10px;
}
QPushButton#ghost:hover { color: #ffffff; background-color: #17171c; }
"""


class ApiKeyDialog(QDialog):
    def __init__(self, parent=None, current=None):
        super().__init__(parent)
        self.setWindowTitle("")
        self.setMinimumWidth(460)
        self.setStyleSheet(DIALOG_STYLE)
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)

        self._drag_pos = None
        self.provider_box = QComboBox()
        self.provider_box.addItems(list(PROVIDERS.keys()))
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("sk-... or your provider key")
        self.model_edit = QLineEdit()
        self.model_edit.setPlaceholderText("leave blank for default")

        title = QLabel(f"{ASSISTANT_NAME} settings")
        title.setObjectName("title")
        subtitle = QLabel("Stored locally, encrypted with a key tied to this machine.")
        subtitle.setObjectName("subtitle")

        provider_lbl = QLabel("Provider")
        key_lbl = QLabel("API key")
        model_lbl = QLabel("Model")

        show_btn = QPushButton("show")
        show_btn.setObjectName("ghost")
        show_btn.setCheckable(True)
        show_btn.setFixedWidth(56)
        show_btn.toggled.connect(
            lambda on: self.key_edit.setEchoMode(
                QLineEdit.Normal if on else QLineEdit.Password
            )
        )

        key_row = QHBoxLayout()
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.setSpacing(6)
        key_row.addWidget(self.key_edit)
        key_row.addWidget(show_btn)
        key_wrap = QWidget()
        key_wrap.setLayout(key_row)
        key_wrap.setStyleSheet("background: transparent;")

        save_btn = QPushButton("Save")
        save_btn.setObjectName("primary")
        cancel_btn = QPushButton("Cancel")
        clear_btn = QPushButton("Clear stored key")
        clear_btn.setObjectName("danger")

        save_btn.clicked.connect(self._on_save)
        cancel_btn.clicked.connect(self.reject)
        clear_btn.clicked.connect(self._on_clear)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 8, 0, 0)
        buttons.addWidget(clear_btn)
        buttons.addStretch(1)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(save_btn)

        card = QFrame()
        card.setObjectName("card")
        card.setStyleSheet("""
            QFrame#card {
                background-color: #0d0d10;
                border: 1px solid #1e1e26;
                border-radius: 16px;
            }
        """)
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(40)
        shadow.setColor(QColor(0, 0, 0, 180))
        shadow.setOffset(0, 10)
        card.setGraphicsEffect(shadow)

        inner = QVBoxLayout(card)
        inner.setContentsMargins(28, 24, 28, 24)
        inner.setSpacing(6)
        inner.addWidget(title)
        inner.addWidget(subtitle)
        inner.addSpacing(14)
        inner.addWidget(provider_lbl)
        inner.addWidget(self.provider_box)
        inner.addSpacing(6)
        inner.addWidget(key_lbl)
        inner.addWidget(key_wrap)
        inner.addSpacing(6)
        inner.addWidget(model_lbl)
        inner.addWidget(self.model_edit)
        inner.addLayout(buttons)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 20)
        outer.addWidget(card)

        self.provider_box.currentTextChanged.connect(self._on_provider_change)
        self._apply_defaults(current or {})

    def _apply_defaults(self, cfg):
        provider = cfg.get("provider", "OpenAI")
        idx = self.provider_box.findText(provider)
        if idx >= 0:
            self.provider_box.setCurrentIndex(idx)
        if cfg.get("api_key"):
            self.key_edit.setText(cfg["api_key"])
        self.model_edit.setText(cfg.get("model", ""))

    def _on_provider_change(self, name):
        meta = PROVIDERS.get(name)
        if meta and not self.model_edit.text().strip():
            self.model_edit.setPlaceholderText(meta["default_model"])

    def _on_save(self):
        provider = self.provider_box.currentText()
        key = self.key_edit.text().strip()
        model = self.model_edit.text().strip()
        if not key:
            QMessageBox.warning(self, "Missing key", "Please enter an API key.")
            return
        try:
            save_config({
                "provider": provider,
                "api_key": key,
                "model": model or PROVIDERS[provider]["default_model"],
            })
        except Exception as e:
            QMessageBox.critical(self, "Save failed", str(e))
            return
        self.accept()

    def _on_clear(self):
        if os.path.exists(CONFIG_FILE):
            try:
                os.remove(CONFIG_FILE)
            except OSError as e:
                QMessageBox.critical(self, "Clear failed", str(e))
                return
        self.key_edit.clear()
        self.model_edit.clear()
        self.accept()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag_pos and e.buttons() & Qt.LeftButton:
            self.move(e.globalPos() - self._drag_pos)

    def mouseReleaseEvent(self, e):
        self._drag_pos = None


HISTORY_STYLE = """
QDialog { background-color: #0d0d10; }
QTextEdit {
    background-color: #101015;
    color: #e8e8ea;
    border: 1px solid #1e1e26;
    border-radius: 10px;
    padding: 10px;
    font-family: 'Consolas', 'Segoe UI Mono', monospace;
    font-size: 12px;
    selection-background-color: #7c5cff;
}
QLabel#title { color: #ffffff; font-size: 18px; font-weight: 600; }
QLabel#subtitle { color: #8a8a95; font-size: 11px; }
QPushButton {
    background-color: #1e1e26;
    color: #e8e8ea;
    border: 1px solid #2c2c36;
    border-radius: 8px;
    padding: 8px 16px;
    font-family: 'Segoe UI', 'Inter', sans-serif;
    font-size: 12px;
}
QPushButton:hover { background-color: #26262f; border: 1px solid #3a3a48; }
QPushButton#danger { color: #ff6b6b; border: 1px solid #3a2028; background: transparent; }
QPushButton#danger:hover { background-color: #1e1418; border: 1px solid #5a2a32; }
"""


class HistoryDialog(QDialog):
    def __init__(self, parent=None, history=None, name="Hajer"):
        super().__init__(parent)
        self.setWindowTitle("")
        self.resize(560, 520)
        self.setStyleSheet(HISTORY_STYLE)
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self._drag_pos = None

        title = QLabel(f"{name} history")
        title.setObjectName("title")
        subtitle = QLabel("this session's conversation")
        subtitle.setObjectName("subtitle")

        self.view = QTextEdit()
        self.view.setReadOnly(True)
        self.view.setStyleSheet("QTextEdit { background-color: #101015; }")
        self.view.setHtml(self._render_html(history or []))

        clear_btn = QPushButton("Clear history")
        clear_btn.setObjectName("danger")
        close_btn = QPushButton("Close")
        clear_btn.clicked.connect(self._on_clear)
        close_btn.clicked.connect(self.accept)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 8, 0, 0)
        buttons.addWidget(clear_btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)

        card = QFrame()
        card.setStyleSheet("""
            QFrame {
                background-color: #0d0d10;
                border: 1px solid #1e1e26;
                border-radius: 16px;
            }
        """)
        inner = QVBoxLayout(card)
        inner.setContentsMargins(24, 20, 24, 20)
        inner.setSpacing(8)
        inner.addWidget(title)
        inner.addWidget(subtitle)
        inner.addSpacing(6)
        inner.addWidget(self.view)
        inner.addLayout(buttons)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.addWidget(card)

    def _render_html(self, items):
        if not items:
            return "<p style='color:#8a8a95'>no messages yet.</p>"
        blocks = []
        for it in items:
            role = it.get("role", "user")
            content = (it.get("content") or "").replace("&", "&amp;") \
                .replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
            if role == "user":
                blocks.append(
                    "<p style='margin:6px 0'>"
                    "<span style='color:#7c5cff;font-weight:600'>you:</span> "
                    f"<span style='color:#e8e8ea'>{content}</span></p>"
                )
            elif role == "assistant":
                blocks.append(
                    "<p style='margin:6px 0'>"
                    "<span style='color:#4dd4ff;font-weight:600'>hajer:</span> "
                    f"<span style='color:#e8e8ea'>{content}</span></p>"
                )
            elif role == "system":
                blocks.append(
                    "<p style='margin:6px 0;color:#8a8a95;font-style:italic'>"
                    f"{content}</p>"
                )
        return "".join(blocks)

    def _on_clear(self):
        if os.path.exists(HISTORY_FILE):
            try:
                os.remove(HISTORY_FILE)
            except OSError:
                pass
        self.view.setHtml("<p style='color:#8a8a95'>no messages yet.</p>")
        parent = self.parent()
        if parent is not None and hasattr(parent, "_history"):
            parent._history = []

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag_pos and e.buttons() & Qt.LeftButton:
            self.move(e.globalPos() - self._drag_pos)

    def mouseReleaseEvent(self, e):
        self._drag_pos = None


ENTRY_STYLE_NORMAL = """
QLineEdit {
    background: rgba(255,255,255,220);
    border: 1px solid rgba(0,0,0,120);
    border-radius: 10px;
    padding: 6px 10px;
    color: #111;
}
"""

ENTRY_STYLE_PASSWORD = """
QLineEdit {
    background: rgba(255,230,230,235);
    border: 1px solid rgba(200,60,60,200);
    border-radius: 10px;
    padding: 6px 10px;
    color: #a00000;
    font-weight: 600;
}
"""


class Companion(QWidget):
    def __init__(self, base_dir):
        super().__init__()
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)

        self.base_dir = base_dir
        self.bubble = Bubble()
        self._drag_pos = None
        self._worker = None
        self._ai_worker = None
        self._history = load_history()
        self._user = load_user()
        self._config = load_config()
        self._state = None
        self._movies = {}
        self._awaiting_name = False
        self._awaiting_sudo = None

        self._done_timer = QTimer(self)
        self._done_timer.setSingleShot(True)

        self._bubble_timer = QTimer(self)
        self._bubble_timer.setSingleShot(True)
        self._bubble_hide_hook = None
        self._bubble_timer.timeout.connect(self._on_bubble_timeout)

        self.gif = QLabel()
        self.gif.setAlignment(Qt.AlignCenter)
        self.gif.setFixedSize(GIF_WIDTH, GIF_HEIGHT)
        self.gif.setAttribute(Qt.WA_TranslucentBackground)

        self._load_movies()
        self.set_state("idle")

        self.entry = QLineEdit()
        self.entry.setPlaceholderText(f'ask {ASSISTANT_NAME}, or /c "ls"')
        self.entry.setFont(QFont("Segoe UI", 10))
        self.entry.setStyleSheet(ENTRY_STYLE_NORMAL)
        self.entry.returnPressed.connect(self.on_input)

        self.history_btn = QPushButton("H")
        self.history_btn.setFixedSize(34, 34)
        self.history_btn.setToolTip("History")
        self.history_btn.setStyleSheet("""
            QPushButton {
                background: rgba(255,255,255,220);
                color: #111;
                border: 1px solid rgba(0,0,0,120);
                border-radius: 10px;
                font-weight: 700;
                font-family: 'Segoe UI', sans-serif;
            }
            QPushButton:hover { background: rgba(255,255,255,255); }
        """)
        self.history_btn.clicked.connect(self.open_history)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(4)
        bar.addWidget(self.entry, alignment=Qt.AlignVCenter)
        bar.addWidget(self.history_btn, alignment=Qt.AlignVCenter)

        bar_wrap = QWidget()
        bar_wrap.setLayout(bar)
        bar_wrap.setStyleSheet("background: transparent;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.gif, alignment=Qt.AlignCenter)
        layout.addWidget(bar_wrap, alignment=Qt.AlignCenter)

        self.adjustSize()
        geo = QApplication.primaryScreen().availableGeometry()
        self.move((geo.width() - self.width()) // 2,
                  (geo.height() - self.height()) // 2)

        self._on_startup()

    def _on_startup(self):
        name = self._user.get("name", "").strip()
        if not name:
            self._awaiting_name = True
            self.entry.clear()
            self.entry.setPlaceholderText("what's your name?")
            self.show_bubble(f"hi! i'm {ASSISTANT_NAME}. what should i call you?")
            return

        if self._config.get("api_key"):
            self.show_bubble(f"hey {name}, i'm here. what do you need?")
        else:
            self.show_bubble(
                f"hey {name}. /setapikey to connect me to an ai."
            )

    def _finish_onboarding(self, name):
        save_user({"name": name})
        self._user = {"name": name}
        self._awaiting_name = False
        self.entry.setPlaceholderText(f'ask {ASSISTANT_NAME}, or /c "ls"')
        if self._config.get("api_key"):
            self.show_bubble(f"nice to meet you, {name}! what do you need?")
        else:
            self.show_bubble(
                f"nice to meet you, {name}! /setapikey to connect me to an ai."
            )

    def _load_movies(self):
        for state, fname in GIF_STATES.items():
            path = os.path.join(self.base_dir, fname)
            if not os.path.exists(path):
                print(f"warning: missing {fname} for state '{state}'")
                continue
            movie = QMovie(path)
            movie.setCacheMode(QMovie.CacheAll)
            movie.frameChanged.connect(
                lambda _f, s=state: self._on_frame(s)
            )
            self._movies[state] = movie

    def set_state(self, state):
        if state == self._state:
            return
        movie = self._movies.get(state)
        if not movie:
            return

        self._state = state

        old = self.gif.movie()
        if old is not None and old is not movie:
            old.stop()

        movie.stop()
        movie.jumpToFrame(0)
        self.gif.setMovie(movie)
        movie.start()
        self._render_frame(movie)

    def _on_frame(self, state):
        if state != self._state:
            return
        movie = self._movies.get(state)
        if movie is None:
            return
        self._render_frame(movie)

    def _render_frame(self, movie):
        pix = movie.currentPixmap()
        if pix.isNull():
            return
        self.gif.setPixmap(pix.scaled(
            GIF_WIDTH, GIF_HEIGHT, Qt.KeepAspectRatio, Qt.SmoothTransformation
        ))

    def _on_bubble_timeout(self):
        self.bubble.hide()
        hook = self._bubble_hide_hook
        self._bubble_hide_hook = None
        if hook is not None:
            hook()

    def _flash_done(self, after=None):
        self.set_state("done")

        def _to_idle():
            self.set_state("idle")
            if after is not None:
                after()

        try:
            self._done_timer.timeout.disconnect()
        except TypeError:
            pass
        self._done_timer.timeout.connect(_to_idle)
        self._done_timer.start(1400)

    def _append_history(self, role, content):
        self._history.append({
            "role": role, "content": content, "ts": time.time()
        })
        save_history(self._history)

    def open_history(self):
        dlg = HistoryDialog(self, self._history, ASSISTANT_NAME)
        dlg.exec_()

    def _enter_sudo_mode(self, kind):
        self._awaiting_sudo = {"kind": kind, "attempts": 0}
        self.entry.clear()
        self.entry.setEchoMode(QLineEdit.Password)
        self.entry.setStyleSheet(ENTRY_STYLE_PASSWORD)
        self.entry.setPlaceholderText("enter sudo password, press enter")
        self.show_bubble(
            "i need your sudo password to install that. type it below.",
            duration=30000,
        )
        self.entry.setFocus()

    def _exit_sudo_mode(self):
        self._awaiting_sudo = None
        self.entry.setEchoMode(QLineEdit.Normal)
        self.entry.setStyleSheet(ENTRY_STYLE_NORMAL)
        self.entry.setPlaceholderText(f'ask {ASSISTANT_NAME}, or /c "ls"')

    def _handle_sudo_input(self, password):
        _sudo_password_cache["pw"] = password
        self._exit_sudo_mode()

        if self._ai_worker is not None and self._ai_worker.isRunning():
            return

        self._retry_pending_tool()

    def _retry_pending_tool(self):
        if self._ai_worker is not None and self._ai_worker._retry_state:
            state = self._ai_worker._retry_state
            worker = AIWorker(self._config, [])
            worker._retry_state = (state, None)
            worker.finished_ok.connect(self._on_ai_reply)
            worker.failed.connect(self._on_ai_error)
            worker.tool_used.connect(self._on_tool_used)
            worker.need_sudo.connect(self._on_ai_need_sudo)
            self._ai_worker = worker
            self.set_state("working")
            self.show_bubble("got it. retrying...", duration=1500)
            worker.start()

    def on_input(self):
        text = self.entry.text()
        stripped = text.strip()
        self.entry.clear()

        if self._awaiting_name:
            if not stripped:
                return
            self._finish_onboarding(stripped)
            return

        if self._awaiting_sudo is not None:
            if not stripped:
                return
            self._handle_sudo_input(stripped)
            return

        if not stripped:
            return

        if stripped == "/setapikey":
            self.open_api_dialog()
            return

        if stripped == "/clearkey":
            if os.path.exists(CONFIG_FILE):
                try:
                    os.remove(CONFIG_FILE)
                except OSError:
                    pass
            self._config = {}
            self._history = []
            save_history([])
            self.show_bubble("api key cleared.")
            return

        if _contains_curse(stripped):
            self.set_state("mad")
            self.show_bubble(
                "hey, watch the language.",
                then=lambda: self.set_state("idle"),
            )
            return

        self._append_history("user", stripped)

        if stripped.startswith("/c"):
            self.run_terminal(stripped)
            return

        self.set_state("thinking")
        self.show_bubble("...", duration=1200)
        QTimer.singleShot(200, lambda: self.chat(stripped))

    def open_api_dialog(self):
        dlg = ApiKeyDialog(self, current=self._config)
        if dlg.exec_() == QDialog.Accepted:
            self._config = load_config()
            self._history = []
            save_history([])
            if self._config.get("api_key"):
                self.show_bubble("connected.")
            else:
                self.show_bubble("api key cleared.")

    def run_terminal(self, text):
        rest = text[2:].strip()
        if not rest:
            self.show_bubble('usage: /c "your command"')
            return

        if (rest.startswith('"') and rest.endswith('"')) or \
           (rest.startswith("'") and rest.endswith("'")):
            cmd = rest[1:-1]
        else:
            cmd = rest

        if not cmd:
            self.show_bubble("empty command")
            return

        self.set_state("working")
        self.show_bubble(f"running: {cmd}", duration=1500)

        first_word = cmd.split()[0].lower()
        is_detached = first_word in GUI_APPS or cmd.rstrip().endswith("&")

        if is_detached:
            try:
                launch_detached(cmd.rstrip("&").strip())
                self.show_bubble(
                    f"launched: {cmd}",
                    then=lambda: self._flash_done(),
                )
            except Exception as e:
                self.show_bubble(
                    f"error: {e}",
                    then=lambda: self._flash_done(),
                )
            return

        self._worker = CommandWorker(cmd)
        self._worker.finished_ok.connect(self._on_cmd_ok)
        self._worker.failed.connect(self._on_cmd_err)
        self._worker.need_sudo.connect(self._on_cmd_need_sudo)
        self._worker.start()

    def _on_cmd_need_sudo(self, cmd, timeout):
        self._pending_cmd = (cmd, timeout)
        self._enter_sudo_mode("command")

    def _on_cmd_ok(self, out):
        self._append_history("assistant", out)
        self.show_bubble(out, then=lambda: self._flash_done())

    def _on_cmd_err(self, err):
        self._append_history("assistant", err)
        self.show_bubble(err, then=lambda: self._flash_done())

    def chat(self, text):
        if self._config.get("api_key"):
            self._ask_ai(text)
        else:
            self._fallback_chat(text)

    def _ask_ai(self, text):
        ctx = [
            {"role": m["role"], "content": m["content"]}
            for m in self._history
            if m.get("role") in ("user", "assistant")
        ][-24:]

        self._ai_worker = AIWorker(self._config, ctx)
        self._ai_worker.finished_ok.connect(self._on_ai_reply)
        self._ai_worker.failed.connect(self._on_ai_error)
        self._ai_worker.tool_used.connect(self._on_tool_used)
        self._ai_worker.need_sudo.connect(self._on_ai_need_sudo)
        self._ai_worker.start()

    def _on_tool_used(self, name):
        self.set_state("working")
        self.show_bubble(f"using {name}", duration=1500)

    def _on_ai_need_sudo(self, kind):
        self._enter_sudo_mode(kind)

    def _on_ai_reply(self, reply):
        self._append_history("assistant", reply)
        self.set_state("answering")
        self.show_bubble(
            reply, then=lambda: self._flash_done()
        )

    def _on_ai_error(self, err):
        self._append_history("assistant", err)
        self.show_bubble(
            err, then=lambda: self._flash_done()
        )

    def _fallback_chat(self, text):
        t = text.lower().strip().strip("!?.,")
        name = self._user.get("name", "")
        greetings = {"hi", "hello", "hey", "yo", "sup", "hiya", "howdy"}
        howareyou = {"how are you", "how's it going", "hows it going",
                     "whats up", "what's up", "wassup"}
        thanks = {"thanks", "thank you", "thx", "ty"}
        bye = {"bye", "goodbye", "see ya", "see you", "later", "cya"}
        names = {"what's your name", "whats your name", "who are you"}

        if t in greetings:
            reply = f"hey {name}!" if name else f"hey! i'm {ASSISTANT_NAME}."
        elif t in howareyou:
            reply = "i'm doing great. you?"
        elif t in thanks:
            reply = "anytime!"
        elif t in bye:
            reply = "see ya!"
        elif t in names:
            reply = f"i'm {ASSISTANT_NAME}, your screen companion."
        else:
            reply = "connect an ai with /setapikey and ask me for real."

        self._append_history("assistant", reply)
        self.set_state("answering")
        self.show_bubble(reply, then=lambda: self._flash_done())

    def show_bubble(self, text, duration=DEFAULT_BUBBLE_DURATION, then=None):
        self.bubble.set_text(text)

        gif_top_center = self.gif.mapToGlobal(
            QPoint(self.gif.width() // 2, 0)
        )
        bx = gif_top_center.x() - self.bubble.width() // 2
        by = gif_top_center.y() - self.bubble.height() - 4

        geo = QApplication.primaryScreen().availableGeometry()
        bx = max(geo.left() + 4, min(bx, geo.right() - self.bubble.width() - 4))
        by = max(geo.top() + 4, by)

        self.bubble.move(bx, by)
        self.bubble.show()
        self.bubble.raise_()

        self._bubble_hide_hook = then
        self._bubble_timer.start(duration)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag_pos and e.buttons() & Qt.LeftButton:
            self.move(e.globalPos() - self._drag_pos)
            if self.bubble.isVisible():
                gif_top_center = self.gif.mapToGlobal(
                    QPoint(self.gif.width() // 2, 0)
                )
                self.bubble.move(
                    gif_top_center.x() - self.bubble.width() // 2,
                    gif_top_center.y() - self.bubble.height() - 4
                )

    def mouseReleaseEvent(self, e):
        self._drag_pos = None

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            QApplication.instance().quit()
        else:
            super().keyPressEvent(e)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    base_dir = os.path.dirname(os.path.abspath(__file__))
    w = Companion(base_dir)
    w.show()
    sys.exit(app.exec_())
