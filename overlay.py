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
MAX_ITENS = 30


def wrap(text: str, width: int, max_lines: int) -> str:
    linhas = textwrap.wrap(text, width) or [""]
    return "\n".join(linhas[-max_lines:])  # mostra sempre o final (o mais recente)


class Overlay:
    def __init__(self, cfg: Config, sub_q: "queue.Queue", on_final: Callable[[Subtitle], None],
                 on_close: Callable[[], None], master: Optional[tk.Misc] = None) -> None:
        self.cfg, self.q, self.on_final, self.on_close = cfg, sub_q, on_final, on_close
        self.alive = True
        self.items: list = []      # frases finais: [t_chegada, original, traducao]
        self.partial: Optional[list] = None
        self._sig: object = None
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

    def draw(self) -> None:
        """Empilha as traducoes de baixo para cima: a mais nova embaixo; cada uma some no seu tempo."""
        c = self.cfg
        now = time.monotonic()
        self.items = [it for it in self.items if now - it[0] <= c.hide_after_s][-MAX_ITENS:]
        if self.partial and now - self.partial[0] > c.hide_after_s:
            self.partial = None
        vis = list(self.items) + ([self.partial] if self.partial else [])
        sig = tuple((id(it), it[2]) for it in vis)
        if sig == self._sig:
            return
        self._sig = sig
        self.cv.delete("all")
        n = c.max_chars_line
        lh = int(c.font_size * 1.9)   # altura de uma linha da traducao
        oh = int(c.font_size * 1.2)   # altura de uma linha do original
        y = self.h - 6
        for i, it in enumerate(reversed(vis)):
            _, orig, trad = it
            linhas = textwrap.wrap(trad, n) or [""]
            ol = []
            if c.show_original and orig and orig != trad:
                ol = textwrap.wrap(orig, int(n * 1.3))[-2:]
            altura = len(linhas) * lh + len(ol) * oh
            if altura > y:
                if i > 0:
                    break  # nao cabe mais: as frases mais antigas ficam de fora
                ol = []
                linhas = linhas[-max(1, y // lh):]  # a mais nova sempre aparece (o final dela)
            cor = "#ffe9a8" if it is self.partial else "white"
            self._text(self.w // 2, y, "\n".join(linhas), c.font_size, cor, "s")
            y -= len(linhas) * lh
            if ol:
                self._text(self.w // 2, y, "\n".join(ol), int(c.font_size * 0.6), "#b8d8ff", "s")
                y -= len(ol) * oh
            y -= 4

    def tick(self) -> None:
        if not self.alive:
            return
        try:
            while True:
                s = self.q.get_nowait()
                novo = [time.monotonic(), s.original, s.translated]
                if s.kind == "final":
                    self.items.append(novo)
                    self.partial = None
                    self.on_final(s)
                else:
                    self.partial = novo
        except queue.Empty:
            pass
        self.draw()
        self.root.after(40, self.tick)

    def run(self) -> None:
        self.root.mainloop()
