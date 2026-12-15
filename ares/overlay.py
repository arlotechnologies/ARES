"""The on-screen avatar: when ARES does something, a small glowing ARES avatar flies to where it happens
(the window it opened or switched to), hops, shows a one-line bubble, and flies back to its corner.

ARES never moves the real mouse; the avatar shows the user what was done and where. The window is
always on top, never takes the keyboard focus, and lets clicks pass through it.
"""
from __future__ import annotations

import ctypes
import math
import queue
import threading
import time

from . import winutil
from .avatars import shade, spec

SIZE_W, SIZE_H = 300, 120           # the avatar window: orb on the left, bubble on the right
ORB = 64
KEY = "#010203"                     # this colour is made fully transparent
FOLLOW_WINDOW = {"open_app", "open_url", "open_folder", "web_search", "window_switch", "window_snap",
                 "settings_open", "youtube_play", "maps_search", "maps_directions", "github_repo", "translate_text"}


def _ease(t: float) -> float:
    return 1 - (1 - t) ** 3


class Overlay:
    def __init__(self):
        self._jobs: queue.Queue = queue.Queue()
        self._ready: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if winutil.IS_WIN and self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True, name="ares-avatar")
            self._thread.start()

    def show(self, text: str, tool: str = "", connector: str | None = None) -> None:
        """Fly to the action. For actions that open or focus a window, wait for that window first."""
        self._jobs.put((text[:70], tool, spec(connector)))

    # ------------------------------------------------------------ the window (its own thread)
    def _run(self) -> None:
        import tkinter as tk
        self.tk = tk
        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=KEY)
        root.attributes("-transparentcolor", KEY)
        root.geometry(f"{SIZE_W}x{SIZE_H}+-1000+-1000")
        self.canvas = tk.Canvas(root, width=SIZE_W, height=SIZE_H, bg=KEY, highlightthickness=0)
        self.canvas.pack()
        self.root = root
        root.update_idletasks()
        self._no_focus_click_through()
        self.dock = self._dock()
        self._look = spec(None)
        root.title("ARES avatar")
        root.withdraw()                                   # nothing on screen until a task runs
        root.after(100, self._poll)
        root.mainloop()

    def _rest(self) -> None:
        """Between tasks: a small ARES orb resting in the bottom-right corner."""
        c = self.canvas
        c.delete("all")
        x, y = SIZE_W - 30, SIZE_H - 30
        for radius, colour in ((22, "#1b1d3a"), (18, "#3d3fd8"), (13, "#6f73ff"), (7, "#a8adff")):
            c.create_oval(x - radius, y - radius, x + radius, y + radius, fill=colour, outline="")
        self.root.geometry(f"+{self.dock[0]}+{self.dock[1]}")
        self.root.deiconify()
        self._no_focus_click_through()

    def _no_focus_click_through(self) -> None:
        user32 = ctypes.windll.user32
        user32.GetParent.restype = ctypes.c_void_p
        hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        GWL_EXSTYLE, LAYERED, TRANSPARENT, TOOLWINDOW, NOACTIVATE = -20, 0x80000, 0x20, 0x80, 0x08000000
        user32.GetWindowLongW.restype = ctypes.c_long
        style = user32.GetWindowLongW(ctypes.c_void_p(hwnd), GWL_EXSTYLE)
        user32.SetWindowLongW(ctypes.c_void_p(hwnd), GWL_EXSTYLE, style | LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE)

    def _dock(self) -> tuple[int, int]:
        """Bottom-right, above the taskbar."""
        import ctypes.wintypes as wt
        rect = wt.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0)   # SPI_GETWORKAREA
        return rect.right - SIZE_W - 16, rect.bottom - SIZE_H - 12

    def _target(self, tool: str) -> tuple[int, int]:
        """Where to fly: the centre-top of the front window for window actions, else near the top middle."""
        import ctypes.wintypes as wt
        if tool in FOLLOW_WINDOW:
            time.sleep(1.2)                                     # give the app a moment to open or come forward
            front = winutil.foreground_window()
            if front:
                rect = wt.RECT()
                ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(front[0]), ctypes.byref(rect))
                if rect.right - rect.left > 200 and rect.bottom - rect.top > 120:
                    return (rect.left + rect.right) // 2 - ORB // 2 - 8, max(rect.top + 40, 8)
        area = wt.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)
        return (area.left + area.right) // 2 - ORB // 2 - 8, area.top + 60

    def _poll(self) -> None:
        # Tk may only be touched from this thread: work out the target elsewhere, collect it here.
        try:
            text, target, look = self._ready.get_nowait()
        except queue.Empty:
            pass
        else:
            self._look = look
            self._fly(text, target, wave=text.startswith("Hey"))
            return
        try:
            text, tool, look = self._jobs.get_nowait()
        except queue.Empty:
            pass
        else:
            threading.Thread(target=lambda: self._ready.put((text, self._target(tool), look)), daemon=True).start()
        self.root.after(80, self._poll)

    # ------------------------------------------------------------ drawing
    def _body(self, shape: str, cx: float, cy: float, r: float, color: str) -> None:
        """The connector's body: its own shape, lit from the upper left (shadow, body, highlight)."""
        c = self.canvas
        dark, light = shade(color, 0.62), shade(color, 1.28)

        def oval(x, y, rx, ry, fill):
            c.create_oval(x - rx, y - ry, x + rx, y + ry, fill=fill, outline="")

        def poly(points, fill, smooth=True):
            c.create_polygon(*[v for xy in points for v in xy], fill=fill, outline="", smooth=smooth)

        def regular(n, radius, start=-math.pi / 2, inner=None):
            pts = []
            for i in range(n * (2 if inner else 1)):
                rad = (inner if inner and i % 2 else radius)
                ang = start + i * math.pi / (n if inner else n / 2)
                pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
            return pts

        for layer, (fill, dx, dy, k) in enumerate(((dark, 2, 3, 1.0), (color, 0, 0, 0.96))):
            x, y, rr = cx + dx, cy + dy, r * k
            if shape in ("circle", "blob", "pebble", "puddle", "ghost", "alien", "cat", "droid", "orb"):
                rx, ry = {"pebble": (1.2, 0.8), "puddle": (0.92, 1.08), "blob": (1.05, 0.95), "alien": (1.1, 0.95)}.get(shape, (1, 1))
                oval(x, y, rr * rx, rr * ry, fill)
                if shape == "cat":
                    poly([(x - rr * 0.85, y - rr * 0.35), (x - rr * 0.6, y - rr * 1.25), (x - rr * 0.15, y - rr * 0.85)], fill, False)
                    poly([(x + rr * 0.85, y - rr * 0.35), (x + rr * 0.6, y - rr * 1.25), (x + rr * 0.15, y - rr * 0.85)], fill, False)
                if shape == "ghost":
                    poly([(x - rr, y), (x - rr, y + rr), (x - rr * 0.5, y + rr * 0.8), (x, y + rr), (x + rr * 0.5, y + rr * 0.8),
                          (x + rr, y + rr), (x + rr, y)], fill, False)
            elif shape in ("square", "mech", "pill"):
                w = rr * (1.35 if shape == "pill" else 1.05)
                h = rr * (0.75 if shape == "pill" else 0.95)
                poly([(x - w, y - h), (x + w, y - h), (x + w, y + h), (x - w, y + h)], fill)
            elif shape == "hexagon":
                poly([(x + rr * math.cos(i * math.pi / 3), y + rr * math.sin(i * math.pi / 3)) for i in range(6)], fill)
            elif shape == "triangle":
                poly([(x, y - rr * 1.15), (x + rr * 1.1, y + rr * 0.85), (x - rr * 1.1, y + rr * 0.85)], fill)
            elif shape == "star":
                poly([(px + dx, py + dy) for px, py in regular(5, rr * 1.15, inner=rr * 0.62)], fill)
            elif shape == "drop":
                poly([(x, y - rr * 1.25), (x + rr * 0.9, y + rr * 0.1), (x + rr * 0.7, y + rr * 0.85), (x, y + rr),
                      (x - rr * 0.7, y + rr * 0.85), (x - rr * 0.9, y + rr * 0.1)], fill)
            elif shape == "cloud":
                for ox, oy, k2 in ((-0.55, 0.15, 0.62), (0.55, 0.15, 0.62), (0, -0.2, 0.75), (0, 0.3, 0.7)):
                    oval(x + rr * ox, y + rr * oy, rr * k2, rr * k2, fill)
            elif shape in ("clover", "flower"):
                petals = 4 if shape == "clover" else 6
                for i in range(petals):
                    ang = i * 2 * math.pi / petals + (math.pi / 4 if shape == "clover" else 0)
                    oval(x + rr * 0.48 * math.cos(ang), y + rr * 0.48 * math.sin(ang), rr * 0.55, rr * 0.55, fill)
                oval(x, y, rr * 0.6, rr * 0.6, fill)
            else:
                oval(x, y, rr, rr, fill)
        # a soft highlight on the upper left, like the plush avatars' key light
        oval(cx - r * 0.35, cy - r * 0.42, r * 0.28, r * 0.18, light)
        if shape == "droid":
            c.create_line(cx, cy - r, cx, cy - r * 1.45, fill=dark, width=3)
            oval(cx, cy - r * 1.5, 5, 5, light)
        if shape == "mech":
            for side in (-1, 1):
                c.create_line(cx + side * r * 0.5, cy - r * 0.95, cx + side * r * 0.7, cy - r * 1.4, fill=dark, width=3)

    def _wear(self, look: dict, cx: float, cy: float, r: float) -> None:
        c = self.canvas
        hat = look.get("hat")
        if hat == "party":
            c.create_polygon(cx - r * 0.45, cy - r * 0.8, cx + r * 0.45, cy - r * 0.8, cx + r * 0.1, cy - r * 1.7, fill="#FFD23F", outline="")
            c.create_oval(cx + r * 0.02, cy - r * 1.82, cx + r * 0.2, cy - r * 1.64, fill="#FF5C8A", outline="")
        elif hat == "crown":
            c.create_polygon(cx - r * 0.55, cy - r * 0.85, cx - r * 0.55, cy - r * 1.35, cx - r * 0.25, cy - r * 1.1, cx, cy - r * 1.45,
                             cx + r * 0.25, cy - r * 1.1, cx + r * 0.55, cy - r * 1.35, cx + r * 0.55, cy - r * 0.85, fill="#F2C14E", outline="")
        elif hat in ("beanie", "beret"):
            c.create_arc(cx - r * 0.85, cy - r * 1.55, cx + r * 0.85, cy - r * 0.3, start=0, extent=180,
                         fill="#2B2B33" if hat == "beret" else "#E2574C", outline="")
        if look.get("headphones"):
            c.create_arc(cx - r * 1.05, cy - r * 1.25, cx + r * 1.05, cy + r * 0.6, start=15, extent=150, style="arc", outline="#22222A", width=4)
            for side in (-1, 1):
                c.create_oval(cx + side * r * 1.0 - 7, cy - 8, cx + side * r * 1.0 + 7, cy + 12, fill="#22222A", outline="")
        if look.get("bowTie"):
            by = cy + r * 0.95
            c.create_polygon(cx, by, cx - 11, by - 7, cx - 11, by + 7, fill="#22222A", outline="")
            c.create_polygon(cx, by, cx + 11, by - 7, cx + 11, by + 7, fill="#22222A", outline="")

    def _draw(self, phase: float, bubble: str, hop: float, wave: float | None = None) -> None:
        c = self.canvas
        c.delete("all")
        look = self._look
        cx, cy, r = 14 + ORB // 2, SIZE_H // 2 + 12 - hop, ORB // 2 - 4
        if look["type"] == "orb":                              # ARES itself: the glowing orb
            for radius, colour in ((ORB // 2 + 10, "#1b1d3a"), (ORB // 2 + 5, "#2c2f6b"), (ORB // 2, "#3d3fd8"),
                                   (ORB // 2 - 8, "#6f73ff"), (ORB // 2 - 18, "#a8adff")):
                c.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, fill=colour, outline="")
        else:                                                  # a connector: its own body, colour and accessory
            self._body(look["type"], cx, cy, r, look["color"])
        if wave is not None:                                   # a little hand waving hello beside the body
            angle = math.radians(-35 + 40 * math.sin(wave * 9))
            hx, hy = cx + (r + 10) * math.cos(angle - 1.2), cy - (r + 10) * math.sin(1.2 - angle) * 0.9
            c.create_oval(hx - 9, hy - 9, hx + 9, hy + 9, fill=shade(look["color"], 1.25), outline="")
        # eyes that glance about and blink; dark eyes on a pale body
        pale = sum(int(look["color"][i:i + 2], 16) for i in (1, 3, 5)) > 600
        glance = math.sin(phase * 2.1) * 4
        blink = abs(math.sin(phase * 0.7)) > 0.985
        white, pupil = ("#22222A", "#ffffff") if pale else ("#ffffff", "#121220")
        for dx in (-11, 11):
            if blink:
                c.create_line(cx + dx - 5 + glance, cy - 4, cx + dx + 5 + glance, cy - 4, fill=white, width=3)
            else:
                c.create_oval(cx + dx - 5 + glance, cy - 10, cx + dx + 5 + glance, cy + 2, fill=white, outline="")
                c.create_oval(cx + dx - 2 + glance * 1.3, cy - 6, cx + dx + 2 + glance * 1.3, cy - 2, fill=pupil, outline="")
        glasses = look.get("glasses")
        if glasses:
            for dx in (-11, 11):
                box = (cx + dx - 9, cy - 13, cx + dx + 9, cy + 5)
                if glasses == "shades":
                    c.create_rectangle(*box, fill="#111116", outline="")
                elif glasses == "square":
                    c.create_rectangle(*box, outline="#22222A", width=2)
                else:
                    c.create_oval(*box, outline="#22222A", width=2)
            c.create_line(cx - 2, cy - 5, cx + 2, cy - 5, fill="#22222A", width=2)
        self._wear(look, cx, cy, r)
        if bubble:
            x0, y0, x1, y1 = ORB + 34, 26, SIZE_W - 6, SIZE_H - 26
            c.create_polygon(x0 - 9, (y0 + y1) / 2, x0 + 2, (y0 + y1) / 2 - 7, x0 + 2, (y0 + y1) / 2 + 7, fill="#f6f3ee", outline="")
            c.create_rectangle(x0, y0, x1, y1, fill="#f6f3ee", outline="")
            c.create_text(x0 + 10, (y0 + y1) / 2, text=bubble, anchor="w", fill="#17161a", width=x1 - x0 - 18,
                          font=("Segoe UI", 10))

    def _fly(self, text: str, target: tuple[int, int], wave: bool = False) -> None:
        self._wave = wave
        root = self.root
        start = self.dock
        root.geometry(f"+{start[0]}+{start[1]}")
        root.deiconify()
        self._no_focus_click_through()
        t0 = time.perf_counter()
        wave = self._wave
        out, stay, back = 0.75, (4.2 if wave else 1.9), 0.6

        def frame() -> None:
            t = time.perf_counter() - t0
            if t < out:                                         # fly to the action
                k = _ease(t / out)
                x = start[0] + (target[0] - start[0]) * k
                y = start[1] + (target[1] - start[1]) * k - math.sin(k * math.pi) * 60
                self._draw(t * 6, "", 0)
            elif t < out + stay:                                # hop and say what was done
                s = t - out
                x, y = target
                if wave:
                    self._draw(t * 6, text, abs(math.sin(s * 5)) * 6 if s < 0.6 else 0, s)
                else:
                    self._draw(t * 6, text, abs(math.sin(s * 7)) * 12 if s < 0.9 else 0)
            elif t < out + stay + back:                         # fly home
                k = _ease((t - out - stay) / back)
                x = target[0] + (start[0] - target[0]) * k
                y = target[1] + (start[1] - target[1]) * k
                self._draw(t * 6, "", 0)
            else:
                root.withdraw()
                root.after(120, self._poll)
                return
            root.geometry(f"+{int(x)}+{int(y)}")
            root.after(16, frame)

        frame()
