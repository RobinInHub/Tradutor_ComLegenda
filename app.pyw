"""Interface grafica do Legenda PT. Abra com Legenda.vbs (sem console) ou: pythonw app.pyw"""
import os
import sys

# pythonw nao tem console: sem isso, qualquer print/tqdm quebraria o programa
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

import logging
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import yaml
from dataclasses import asdict

import instalador
import modelos
from config import BASE, Config, load_config
from overlay import Overlay
from pipeline import Pipeline, audio_device_names

log = logging.getLogger("app")


class QueueHandler(logging.Handler):
    def __init__(self, q: "queue.Queue") -> None:
        super().__init__()
        self.q = q

    def emit(self, record: logging.LogRecord) -> None:
        self.q.put(self.format(record))


# (chave, rotulo, tipo, opcoes)
CAMPOS = [
    ("model", "Modelo (nome ou pasta)", "model", None),
    ("device", "Dispositivo", "combo", ["auto", "cuda", "cpu"]),
    ("source_lang", "Idioma falado", "combo", ["auto", "en", "es", "fr", "de", "it", "ja", "ko", "zh", "ru"]),
    ("target_lang", "Idioma da legenda", "combo", ["pt-BR", "en", "es", "fr"]),
    ("translator", "Tradutor", "combo", ["argos", "whisper", "deepl", "google", "none"]),
    ("audio_device", "Dispositivo de audio", "audio", None),
    ("font_size", "Tamanho da fonte", "entry", None),
    ("max_lines", "Linhas da legenda", "entry", None),
    ("hide_after_s", "Segundos na tela", "entry", None),
    ("step_s", "Intervalo dos parciais (s)", "entry", None),
    ("endpoint_silence_s", "Silencio que fecha a frase (s)", "entry", None),
    ("max_utterance_s", "Duracao maxima do trecho (s)", "entry", None),
    ("beam_size", "Precisao (beam, 1 a 5)", "entry", None),
    ("energy_threshold", "Sensibilidade (menor = mais)", "entry", None),
    ("show_original", "Mostrar o texto original", "check", None),
    ("save_srt", "Salvar .srt", "check", None),
    ("save_txt", "Salvar .txt", "check", None),
]


class App:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("Legenda PT")
        self.root.geometry("600x800")
        self.cfg, _ = load_config([])
        self.logq: queue.Queue = queue.Queue()
        self.events: queue.Queue = queue.Queue()
        self.pipe = None
        self.overlay = None
        self.state = "idle"
        self.baixando = None  # modelo sendo baixado na janela do CMD
        h = QueueHandler(self.logq)
        h.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
        logging.basicConfig(filename=BASE / "legenda.log", level=logging.INFO, encoding="utf-8",
                            format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        logging.getLogger().addHandler(h)
        sys.excepthook = self._excepthook
        self.root.report_callback_exception = self._excepthook
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(150, self.poll)

    def _excepthook(self, et, ev, tb) -> None:
        logging.getLogger("app").error("erro nao tratado", exc_info=(et, ev, tb))
        if self.state == "loading":
            self.state = "idle"
            self.btn.config(state="normal")
            self.set_status("Erro")
        messagebox.showerror("Erro", f"{ev}\n\nDetalhes em legenda.log")

    # ---- interface ------------------------------------------------------
    def _build(self) -> None:
        f = ttk.Frame(self.root, padding=10)
        f.pack(fill="x")
        self.vars: dict = {}
        linha = 0
        for key, rotulo, tipo, opcoes in CAMPOS:
            val = getattr(self.cfg, key)
            ttk.Label(f, text=rotulo).grid(row=linha, column=0, sticky="w", pady=2)
            if tipo == "check":
                v = tk.BooleanVar(value=bool(val))
                ttk.Checkbutton(f, variable=v).grid(row=linha, column=1, sticky="w")
            else:
                v = tk.StringVar(value=str(val))
                if tipo == "model":
                    w = ttk.Combobox(f, textvariable=v, values=modelos.nomes(), width=34)
                    w.bind("<<ComboboxSelected>>", lambda e: self.atualizar_modelo())
                    w.bind("<KeyRelease>", lambda e: self.atualizar_modelo())
                elif tipo == "combo":
                    w = ttk.Combobox(f, textvariable=v, values=opcoes, width=34)
                elif tipo == "audio":
                    w = ttk.Combobox(f, textvariable=v, values=[""] + audio_device_names(), width=34)
                else:
                    w = ttk.Entry(f, textvariable=v, width=37)
                w.grid(row=linha, column=1, sticky="we", pady=2)
                if tipo == "model":
                    bf = ttk.Frame(f)
                    bf.grid(row=linha, column=2, padx=4)
                    ttk.Button(bf, text="Pasta...", command=self.pick_model).pack(side="left")
                    self.btn_baixar = ttk.Button(bf, text="Baixar", command=self.baixar_modelo)
                    self.btn_baixar.pack(side="left", padx=(4, 0))
                    linha += 1
                    self.info_modelo = ttk.Label(f, text="", foreground="#555555")
                    self.info_modelo.grid(row=linha, column=1, columnspan=2, sticky="w")
            self.vars[key] = v
            linha += 1
        f.columnconfigure(1, weight=1)

        b = ttk.Frame(self.root, padding=(10, 4))
        b.pack(fill="x")
        self.btn = ttk.Button(b, text="Iniciar", command=self.toggle)
        self.btn.pack(side="left")
        ttk.Button(b, text="Salvar configuracoes", command=self.save).pack(side="left", padx=8)
        self.status = ttk.Label(b, text="Parado")
        self.status.pack(side="left", padx=8)

        self.text = tk.Text(self.root, height=14, wrap="word", state="disabled", font=("Consolas", 9))
        self.text.pack(fill="both", expand=True, padx=10, pady=(4, 10))
        self.atualizar_modelo()

    def pick_model(self) -> None:
        d = filedialog.askdirectory(title="Pasta do modelo (com model.bin)")
        if d:
            self.vars["model"].set(d)
            self.atualizar_modelo()

    def atualizar_modelo(self) -> None:
        self.info_modelo.config(text=modelos.descricao(self.vars["model"].get().strip()))

    def baixar_modelo(self) -> None:
        nome = self.vars["model"].get().strip()
        if nome not in modelos.CATALOGO:
            messagebox.showinfo("Baixar modelo", "Escolha um modelo da lista para baixar.")
            return
        if modelos.instalado(nome):
            messagebox.showinfo("Baixar modelo", f"O modelo '{nome}' ja esta instalado.")
            return
        if not instalador.abrir_cmd_admin(nome):
            messagebox.showerror("Baixar modelo",
                                 "Nao foi possivel abrir o CMD como administrador. "
                                 "Se o Windows pediu permissao, ela precisa ser aceita.")
            return
        self.baixando = nome
        self.set_status(f"Baixando {nome} na janela do CMD...")
        log.info("CMD aberto para baixar '%s' em %s", nome, modelos.caminho(nome))

    def _check_download(self) -> None:
        if self.baixando and modelos.instalado(self.baixando):
            log.info("Modelo '%s' instalado.", self.baixando)
            self.set_status(f"Modelo {self.baixando} instalado")
            self.baixando = None
            self.atualizar_modelo()

    def read_cfg(self) -> Config:
        cfg = Config()
        for key, v in self.vars.items():
            default = getattr(cfg, key)
            raw = v.get()
            if isinstance(default, bool):
                val = bool(raw)
            elif isinstance(default, int):
                val = int(float(raw))
            elif isinstance(default, float):
                val = float(raw)
            else:
                val = str(raw).strip()
            setattr(cfg, key, val)
        for key in ("preroll_s", "max_queue_s", "max_chars_line",
                    "overlay_bottom_margin", "output_dir"):
            setattr(cfg, key, getattr(self.cfg, key))
        return cfg

    @staticmethod
    def write_yaml(cfg: Config) -> None:
        (BASE / "config.yaml").write_text(
            yaml.safe_dump(asdict(cfg), allow_unicode=True, sort_keys=False), encoding="utf-8")

    def save(self) -> None:
        try:
            self.write_yaml(self.read_cfg())
            self.set_status("Configuracoes salvas")
        except ValueError as e:
            messagebox.showerror("Valor invalido", str(e))

    def set_status(self, t: str) -> None:
        self.status.config(text=t)

    # ---- controle -------------------------------------------------------
    def toggle(self) -> None:
        if self.state == "idle":
            self.start()
        elif self.state == "running":
            self.stop()

    def start(self) -> None:
        try:
            cfg = self.read_cfg()
        except ValueError as e:
            messagebox.showerror("Valor invalido", str(e))
            return
        nome = cfg.model
        if nome in modelos.CATALOGO:
            if not modelos.instalado(nome):
                messagebox.showinfo("Modelo nao instalado",
                                    f"O modelo '{nome}' ainda nao foi baixado. Clique em Baixar.")
                return
            if modelos.multilingue(nome) is False and cfg.source_lang != "en":
                messagebox.showinfo("Modelo so ingles",
                                    f"O modelo '{nome}' entende so ingles. Escolha 'Idioma falado' = en "
                                    "ou use um modelo multilingue.")
                return
        self.cfg = cfg
        self.state = "loading"
        self.btn.config(state="disabled")
        self.set_status("Carregando modelo...")
        threading.Thread(target=self._boot, args=(cfg,), daemon=True).start()

    def _boot(self, cfg: Config) -> None:
        try:
            p = Pipeline(cfg)
            p.start()
            self.events.put(("ready", p))
        except Exception as e:
            log.exception("falha ao iniciar")
            self.events.put(("error", str(e)))

    def stop(self) -> None:
        if self.overlay:
            self.overlay.destroy()
            self.overlay = None
        if self.pipe:
            self.pipe.stop()
            self.pipe = None
        self.state = "idle"
        self.btn.config(text="Iniciar", state="normal")
        self.set_status("Parado")

    def quit(self) -> None:
        self.stop()
        self.root.destroy()

    def poll(self) -> None:
        try:
            self._drain_log()
            self._drain_events()
            self._check_download()
        except Exception:
            log.exception("erro na interface")
        finally:
            self.root.after(150, self.poll)

    def _drain_log(self) -> None:
        while True:
            try:
                linha = self.logq.get_nowait()
            except queue.Empty:
                return
            self.text.config(state="normal")
            self.text.insert("end", linha + "\n")
            if int(self.text.index("end-1c").split(".")[0]) > 400:
                self.text.delete("1.0", "100.0")
            self.text.see("end")
            self.text.config(state="disabled")

    def _drain_events(self) -> None:
        while True:
            try:
                tipo, dado = self.events.get_nowait()
            except queue.Empty:
                return
            if tipo == "ready":
                self.pipe = dado
                try:
                    log.info("Abrindo a janela da legenda...")
                    self.overlay = Overlay(self.cfg, dado.sub_q, dado.on_final, self.stop, master=self.root)
                except Exception as e:
                    log.exception("falha ao abrir a legenda")
                    self.stop()
                    messagebox.showerror("Erro ao abrir a legenda", f"{type(e).__name__}: {e}")
                    continue
                self.state = "running"
                self.btn.config(text="Parar", state="normal")
                self.set_status(f"Rodando ({dado.device})")
                log.info("Legenda aberta. Toque um audio para ver o texto.")
            else:
                self.state = "idle"
                self.btn.config(state="normal")
                self.set_status("Erro ao iniciar")
                messagebox.showerror("Erro ao iniciar", dado)


if __name__ == "__main__":
    App().root.mainloop()
