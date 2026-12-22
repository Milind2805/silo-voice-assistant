"""On-screen "neural orb" shown while Jarvis is working.

The window runs in a child process, so it keeps moving while Jarvis is busy.
Try it with:  python orb.py --demo
"""
import ctypes
import json
import math
import os
import queue
import random
import signal
import subprocess
import sys
import threading
import time
from ctypes import wintypes

WINDOWS = sys.platform == "win32"


class Orb:
    """What Jarvis talks to. No method here raises or waits for the window."""

    def __init__(self, enabled=True):
        self.process = None
        self.warned = False
        if not enabled:
            return
        try:
            self.process = subprocess.Popen(
                [sys.executable, os.path.abspath(__file__), "--window"],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, bufsize=0,
                # keeps Ctrl+C in the terminal from reaching the window
                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
            self.outbox = queue.Queue(maxsize=100)
            self.writer = threading.Thread(target=self._write, args=(self.process,), daemon=True)
            self.writer.start()
        except Exception as e:
            self._warn(e)
            self.close()

    def show(self, state, text="", seconds=None):
        try:
            self._send({"state": state, "text": str(text)[:400],
                        "seconds": None if seconds is None else float(seconds)})
        except Exception as e:
            self._warn(e)

    def hide(self):
        try:
            self._send({"state": None})
        except Exception as e:
            self._warn(e)

    def close(self):
        process, self.process = self.process, None
        if process is None:
            return
        try:
            self.outbox.put_nowait(None)
            self.writer.join(1)
            process.wait(1)
        except Exception:
            try:
                process.kill()
                process.wait(1)
            except Exception:
                pass

    def _send(self, message):
        if self.process is None:
            return
        if self.process.poll() is not None:
            self._warn("the window has stopped")
            return
        try:
            self.outbox.put_nowait(message)
        except queue.Full:
            pass

    def _write(self, process):
        # a separate thread, so a stuck window can never block the caller
        try:
            while True:
                message = self.outbox.get()
                if message is None:
                    break
                process.stdin.write((json.dumps(message) + "\n").encode())
        except Exception:
            pass
        try:
            process.stdin.close()
        except Exception:
            pass

    def _warn(self, reason):
        if not self.warned:
            self.warned = True
            try:
                print("Orb disabled:", reason)
            except Exception:
                pass


# ---------- everything below runs in the child process ----------

WIDTH, HEIGHT = 304, 320
CENTRE_X, CENTRE_Y, RADIUS = 152, 124, 92
BACKGROUND = "#11131a"
TEXT_COLOUR = "#d9dbe3"
ALPHA = 0.92          # must stay below 1.0 or Windows stops passing clicks through
SHADES = 16
TILT = 0.38
STATES = {
    "listening": {"colour": "#5DCAA5", "spin": 0.35, "pulse": 0.03, "rate": 0.6},
    "thinking":  {"colour": "#AFA9EC", "spin": 1.3,  "pulse": 0.0,  "rate": 0.0},
    "speaking":  {"colour": "#F0997B", "spin": 0.7,  "pulse": 0.07, "rate": 1.8},
}


def blend(colour, amount):
    """Mix a colour with the background (0 = background, 1 = full colour)."""
    parts = []
    for i in (1, 3, 5):
        back = int(BACKGROUND[i:i + 2], 16)
        front = int(colour[i:i + 2], 16)
        parts.append(round(back + (front - back) * amount))
    return "#%02x%02x%02x" % tuple(parts)


def sphere_points(count=90):
    points = []
    for i in range(count):
        y = 1 - 2 * (i + 0.5) / count
        r = math.sqrt(1 - y * y)
        angle = i * 2.39996
        points.append((math.cos(angle) * r, y, math.sin(angle) * r))
    return points


def two_lines(text, fits):
    """Wrap text into at most two lines, ending with ... if it had to be cut."""
    rest = " ".join(text.split())
    lines = []
    while rest and len(lines) < 2:
        end = len(rest)
        while end > 1 and not fits(rest[:end]):
            end -= 1
        if end < len(rest):
            space = rest.rfind(" ", 0, end + 1)
            if space > 0:
                end = space
        lines.append(rest[:end].rstrip())
        rest = rest[end:].lstrip()
    if rest:
        last = lines[-1]
        while last and not fits(last + "\u2026"):
            last = last[:-1]
        lines[-1] = last.rstrip() + "\u2026"
    return "\n".join(lines)


def windows_api():
    user32 = ctypes.windll.user32
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    return user32


def make_dpi_aware():
    try:    # -4 = per monitor, version 2
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class Window:
    def __init__(self, inbox):
        import tkinter
        import tkinter.font

        self.inbox = inbox
        self.user32 = None
        previous = None
        if WINDOWS:
            make_dpi_aware()
            self.user32 = windows_api()
            previous = self.user32.GetForegroundWindow()

        # Stays withdrawn until the styles are set, so it can't grab focus.
        self.root = root = tkinter.Tk()
        root.withdraw()
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        if WINDOWS:     # before mapping, or Tk overwrites our styles later
            root.attributes("-alpha", 0.0)
        self.place()

        self.canvas = tkinter.Canvas(root, width=self.px(WIDTH), height=self.px(HEIGHT),
                                     bg=BACKGROUND, highlightthickness=0, takefocus=0)
        self.canvas.pack()
        self.title_font = tkinter.font.Font(family="Segoe UI", size=-self.px(14), weight="bold")
        self.text_font = tkinter.font.Font(family="Segoe UI", size=-self.px(13))
        self.create_items()

        self.state = None
        self.hide_at = None
        self.angle = 0.0
        self.last_frame = time.monotonic()

        if self.user32:
            # map it once, invisible; from here on only the alpha changes
            root.update_idletasks()
            self.set_styles()
            root.deiconify()
            root.update()
            self.set_styles()
            self.give_back_focus(previous)
            root.after(300, self.give_back_focus, previous)
        root.after(10, self.tick)

    def px(self, value):
        return round(value * self.scale)

    # ----- Windows details -----

    def handle(self):
        return self.user32.GetParent(self.root.winfo_id())

    def set_styles(self):
        layered, clicks_pass, no_activate, tool_window = 0x80000, 0x20, 0x08000000, 0x80
        app_window = 0x40000
        hwnd = self.handle()
        style = self.user32.GetWindowLongPtrW(hwnd, -20)
        style = (style | layered | clicks_pass | no_activate | tool_window) & ~app_window
        self.user32.SetWindowLongPtrW(hwnd, -20, style)
        # apply the change: NOSIZE | NOMOVE | NOZORDER | NOACTIVATE | FRAMECHANGED
        self.user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x37)

    def give_back_focus(self, previous):
        owner = wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(self.user32.GetForegroundWindow(), ctypes.byref(owner))
        if previous and owner.value == os.getpid():
            self.user32.SetForegroundWindow(previous)

    def place(self):
        """Bottom-right corner, just above the taskbar."""
        right = self.root.winfo_screenwidth()
        bottom = self.root.winfo_screenheight()
        if self.user32:
            area = wintypes.RECT()
            if self.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0):
                right, bottom = area.right, area.bottom
        width, height, gap = self.px(WIDTH), self.px(HEIGHT), self.px(16)
        self.root.geometry("%dx%d+%d+%d" % (width, height, right - width - gap, bottom - height - gap))

    def set_visible(self, visible):
        if visible:
            self.place()
        if not self.user32:
            self.root.deiconify() if visible else self.root.withdraw()
            return
        self.root.attributes("-alpha", ALPHA if visible else 0.0)
        self.set_styles()     # Tk may rewrite the styles when alpha changes
        if visible:
            # back on top of other windows, without activating: NOSIZE | NOMOVE | NOACTIVATE
            self.user32.SetWindowPos(self.handle(), -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    # ----- drawing -----

    def create_items(self):
        self.points = sphere_points()
        self.links = [(a, b) for a in range(len(self.points)) for b in range(a + 1, len(self.points))
                      if math.dist(self.points[a], self.points[b]) < 0.46]
        self.neighbours = [[] for _ in self.points]
        for a, b in self.links:
            self.neighbours[a].append(b)
            self.neighbours[b].append(a)

        # items are made once and moved around; lines first so dots sit on top
        self.lines = [self.canvas.create_line(0, 0, 0, 0) for _ in self.links]
        self.dots = [self.canvas.create_oval(0, 0, 0, 0) for _ in self.points]
        self.signals = []
        for _ in range(12):
            start = random.randrange(len(self.points))
            self.signals.append({
                "item": self.canvas.create_oval(0, 0, 0, 0, fill="#ffffff", outline="#ffffff",
                                                state="hidden"),
                "from": start, "to": random.choice(self.neighbours[start]),
                "done": random.random(), "speed": random.uniform(1.6, 3.2),
            })
        self.line_shade = [None] * len(self.lines)
        self.dot_shade = [None] * len(self.dots)
        self.title = self.canvas.create_text(self.px(CENTRE_X), self.px(244), text="J A R V I S",
                                             font=self.title_font)
        self.body = self.canvas.create_text(self.px(CENTRE_X), self.px(261), anchor="n",
                                            justify="center", fill=TEXT_COLOUR, font=self.text_font)

    def apply(self, message):
        state = message.get("state")
        if state not in STATES:
            if self.state:
                self.state = None
                self.set_visible(False)
            return
        was_hidden = self.state is None
        self.state = state
        seconds = message.get("seconds")
        self.hide_at = None if seconds is None else time.monotonic() + seconds

        colour = STATES[state]["colour"]
        self.line_colours = [blend(colour, 0.06 + 0.36 * i / (SHADES - 1)) for i in range(SHADES)]
        self.dot_colours = [blend(colour, 0.22 + 0.78 * i / (SHADES - 1)) for i in range(SHADES)]
        self.line_shade = [None] * len(self.lines)
        self.dot_shade = [None] * len(self.dots)
        self.canvas.itemconfig(self.title, fill=colour)
        fits = lambda line: self.text_font.measure(line) <= self.px(WIDTH - 32)
        text = str(message.get("text", "")).encode("utf-8", "replace").decode("utf-8")   # Tk rejects half emoji
        self.canvas.itemconfig(self.body, text=two_lines(text, fits))
        for signal_dot in self.signals:
            self.canvas.itemconfig(signal_dot["item"],
                                   state="normal" if state == "thinking" else "hidden")
        if was_hidden:
            self.last_frame = time.monotonic()
            self.draw()
            self.set_visible(True)

    def draw(self):
        now = time.monotonic()
        step = min(now - self.last_frame, 0.1)
        self.last_frame = now
        look = STATES[self.state]
        self.angle += look["spin"] * step

        wave = now * look["rate"] * 2 * math.pi
        swell = 1 + look["pulse"] * (math.sin(wave) + 0.4 * math.sin(wave * 2.7))
        radius = RADIUS * swell * self.scale
        cx, cy = self.px(CENTRE_X), self.px(CENTRE_Y)
        cos_spin, sin_spin = math.cos(self.angle), math.sin(self.angle)
        cos_tilt, sin_tilt = math.cos(TILT), math.sin(TILT)

        screen = []       # x, y, depth (0 = far, 1 = near)
        for x, y, z in self.points:
            x, z = x * cos_spin + z * sin_spin, z * cos_spin - x * sin_spin
            y, z = y * cos_tilt - z * sin_tilt, y * sin_tilt + z * cos_tilt
            screen.append((cx + x * radius, cy - y * radius, min(1.0, max(0.0, (z + 1) / 2))))

        # Far to near: the first item always draws the farthest thing, so depth
        # order stays right and colours rarely need changing.
        links = sorted((screen[a][2] + screen[b][2], a, b) for a, b in self.links)
        for i, (depth, a, b) in enumerate(links):
            item = self.lines[i]
            self.canvas.coords(item, screen[a][0], screen[a][1], screen[b][0], screen[b][1])
            shade = int(depth / 2 * (SHADES - 1))
            if shade != self.line_shade[i]:
                self.line_shade[i] = shade
                self.canvas.itemconfig(item, fill=self.line_colours[shade])

        for i, (x, y, depth) in enumerate(sorted(screen, key=lambda p: p[2])):
            item = self.dots[i]
            r = (1.0 + 2.2 * depth) * self.scale
            self.canvas.coords(item, x - r, y - r, x + r, y + r)
            shade = int(depth * (SHADES - 1))
            if shade != self.dot_shade[i]:
                self.dot_shade[i] = shade
                colour = self.dot_colours[shade]
                self.canvas.itemconfig(item, fill=colour, outline=colour)

        if self.state == "thinking":
            for dot in self.signals:
                dot["done"] += dot["speed"] * step
                if dot["done"] >= 1:
                    dot["from"], dot["to"] = dot["to"], random.choice(self.neighbours[dot["to"]])
                    dot["done"] = 0.0
                start, end, done = screen[dot["from"]], screen[dot["to"]], dot["done"]
                x = start[0] + (end[0] - start[0]) * done
                y = start[1] + (end[1] - start[1]) * done
                r = (1.0 + 1.4 * (start[2] + (end[2] - start[2]) * done)) * self.scale
                self.canvas.coords(dot["item"], x - r, y - r, x + r, y + r)

    def tick(self):
        started = time.monotonic()
        try:
            while not self.inbox.empty():
                message = self.inbox.get()
                if message is None:         # Jarvis closed the pipe
                    self.root.destroy()
                    return
                self.apply(message)
            if self.state:
                if self.hide_at and started >= self.hide_at:
                    self.apply({"state": None})
                else:
                    self.draw()
        except Exception as e:
            print("Orb window stopped:", e, file=sys.stderr)
            self.root.destroy()
            return
        if self.state:     # about 25 frames a second
            delay = max(5, 40 - int((time.monotonic() - started) * 1000))
        else:              # hidden: only look for new messages
            delay = 100
        self.root.after(delay, self.tick)


def read_messages(inbox):
    try:
        for line in sys.stdin:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict):
                inbox.put(message)
    finally:
        inbox.put(None)


def run_window():
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    inbox = queue.Queue()
    threading.Thread(target=read_messages, args=(inbox,), daemon=True).start()
    try:
        Window(inbox).root.mainloop()
    except Exception as e:
        print("Orb window failed:", e, file=sys.stderr)
    os._exit(0)     # don't wait for the thread that is still reading stdin


def demo():
    orb = Orb()
    samples = [
        ("listening", "Listening..."),
        ("thinking", "open notepad and write a shopping list for the weekend"),
        ("speaking", "Done. I opened Notepad and typed your list: milk, eggs, bread, "
                     "coffee and a few other things for the weekend."),
    ]
    try:
        for _ in range(3):
            for state, text in samples:
                orb.show(state, text)
                time.sleep(3)
            orb.hide()
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        orb.close()


if __name__ == "__main__":
    if "--window" in sys.argv:
        run_window()
    elif "--demo" in sys.argv:
        demo()
    else:
        print("Usage: python orb.py --demo")
