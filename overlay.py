"""Janela de legendas: sem borda, sempre no topo, transparente, arrastavel (Tkinter)."""
from __future__ import annotations

import queue
import sys
import textwrap
import time
import tkinter as tk
from typing import Callable, Optional

from config import Config
from translator import Subtitle

KEY = "#010101"  # cor tornada transparente no Windows


def wrap(text: str, width: int, max_lines: int) -> str:
    linhas = textwrap.wrap(text, width) or [""]
    return "\n".join(linhas[-max_lines:])  # mostra sempre o final (o mais recente)


class Overlay:
    def __init__(self, cfg: Config, sub_q: "queue.Queue", on_final: Callable[[Subtitle], None],
                 on_close: Callable[[], None], master: Optional[tk.Misc] = None) -> None:
        self.cfg, self.q, self.on_final, self.on_close = cfg, sub_q, on_final, on_close
        self.alive = True
        r = self.root = tk.Toplevel(master) if master is not None else tk.Tk()
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.configure(bg=KEY)
        if sys.platform == "win32":
            r.attributes("-transparentcolor", KEY)
        else:
            r.attributes("-alpha", 0.9)
        w, h = int(r.winfo_screenwidth() * 0.8), int(cfg.font_size * 2.6 * cfg.max_lines
                                                     * (2 if cfg.show_original else 1)) + 20
        x, y = (r.winfo_screenwidth() - w) // 2, r.winfo_screenheight() - h - cfg.overlay_bottom_margin
        r.geometry(f"{w}x{h}+{x}+{y}")
        self.cv = tk.Canvas(r, width=w, height=h, bg=KEY, highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.w, self.h = w, h
        self.last = time.monotonic()
        for wd in (r, self.cv):
            wd.bind("<Button-1>", lambda e: setattr(self, "_d", (e.x, e.y)))
            wd.bind("<B1-Motion>", self._drag)
            wd.bind("<Button-3>", lambda e: self.close())
        r.bind("<Escape>", lambda e: self.close())
        r.after(40, self.tick)

    def _drag(self, e: tk.Event) -> None:
        dx, dy = self._d
        self.root.geometry(f"+{self.root.winfo_x() + e.x - dx}+{self.root.winfo_y() + e.y - dy}")

    def close(self) -> None:
        """Fechar pela janela (Esc ou botao direito): avisa o dono e destroi."""
        if not self.alive:
            return
        self.alive = False
        self.on_close()
        self.root.destroy()

    def destroy(self) -> None:
        """Fechar por codigo (botao Parar)."""
        if self.alive:
            self.alive = False
            self.root.destroy()

    def _text(self, x: int, y: int, txt: str, size: int, color: str, anchor: str) -> None:
        if not txt:
            return
        font = ("Segoe UI", size, "bold")
        for dx in (-2, 0, 2):  # contorno preto
            for dy in (-2, 0, 2):
                if dx or dy:
                    self.cv.create_text(x + dx, y + dy, text=txt, font=font, fill="black",
                                        anchor=anchor, justify="center")
        self.cv.create_text(x, y, text=txt, font=font, fill=color, anchor=anchor, justify="center")

    def draw(self, orig: str, trad: str, partial: bool) -> None:
        c = self.cfg
        self.cv.delete("all")
        cor = "#ffe9a8" if partial else "white"
        n = c.max_chars_line
        y = self.h - 6
        self._text(self.w // 2, y, wrap(trad, n, c.max_lines), c.font_size, cor, "s")
        if c.show_original and orig and orig != trad:
            n_tr = len(wrap(trad, n, c.max_lines).split("\n"))
            y2 = y - n_tr * int(c.font_size * 1.9)
            self._text(self.w // 2, y2, wrap(orig, int(n * 1.3), c.max_lines),
                       int(c.font_size * 0.6), "#b8d8ff", "s")

    def tick(self) -> None:
        if not self.alive:
            return
        try:
            while True:
                s = self.q.get_nowait()
                self.draw(s.original, s.translated, s.kind == "partial")
                self.last = time.monotonic()
                if s.kind == "final":
                    self.on_final(s)
        except queue.Empty:
            pass
        if time.monotonic() - self.last > self.cfg.hide_after_s:
            self.cv.delete("all")
        self.root.after(40, self.tick)

    def run(self) -> None:
        self.root.mainloop()
