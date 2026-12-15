"""Liga captura -> ASR -> traducao e grava as transcricoes. Usado pelo main.py e pela interface."""
from __future__ import annotations

import logging
import os
import queue
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

# Evita o Stanza do Argos (baixa metadados e falhou por permissao/rede). Antes de importar o Argos.
os.environ.setdefault("ARGOS_CHUNK_TYPE", "MINISBD")

import modelos
from asr import StreamingTranscriber, load_model
from audio_capture import AudioCapture
from config import BASE, Config
from translator import Subtitle, TranslatorWorker

log = logging.getLogger("pipeline")
_MODELOS: dict = {}  # cache: o modelo nao e recarregado ao parar e iniciar de novo


def srt_t(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


class Transcript:
    """Grava .srt e .txt incrementalmente."""

    def __init__(self, cfg: Config) -> None:
        d = Path(cfg.output_dir)
        d = d if d.is_absolute() else BASE / d
        d.mkdir(parents=True, exist_ok=True)
        nome = time.strftime("%Y%m%d_%H%M%S")
        self.n = 0
        self.srt = open(d / f"{nome}.srt", "w", encoding="utf-8") if cfg.save_srt else None
        self.txt = open(d / f"{nome}.txt", "w", encoding="utf-8") if cfg.save_txt else None

    def add(self, s: Subtitle) -> None:
        self.n += 1
        if self.srt:
            self.srt.write(f"{self.n}\n{srt_t(s.t0)} --> {srt_t(s.t1)}\n{s.translated}\n\n")
            self.srt.flush()
        if self.txt:
            self.txt.write(f"[{srt_t(s.t0)}] ({s.lang}) {s.original}\n   -> {s.translated}\n")
            self.txt.flush()

    def close(self) -> None:
        for f in (self.srt, self.txt):
            if f:
                f.close()


class Pipeline:
    def __init__(self, cfg: Config) -> None:
        self.cfg = replace(cfg, model=modelos.resolver(cfg.model))  # nome do catalogo -> pasta local
        self.stop_ev = threading.Event()
        self.sub_q: queue.Queue = queue.Queue()
        self.audio_q: queue.Queue = queue.Queue(maxsize=max(10, int(cfg.max_queue_s / 0.03)))
        self.asr_q: queue.Queue = queue.Queue()
        self.cap: Any = None
        self.transcript: Any = None
        self.device = ""
        self.device_name = ""

    def start(self) -> None:
        """Carrega o modelo (pode demorar), abre a captura e inicia as threads."""
        c = self.cfg
        if any(ch in c.model for ch in "/\\") and not os.path.isdir(c.model):
            raise RuntimeError(f"A pasta do modelo nao existe: {c.model}")
        key = (c.model, c.device)
        if key not in _MODELOS:
            _MODELOS[key] = load_model(c)
        model, self.device = _MODELOS[key]
        self.cap = AudioCapture(c.audio_device, self.audio_q)
        self.cap.start()
        self.device_name = self.cap.device_name
        self.transcript = Transcript(c)
        StreamingTranscriber(c, model, self.audio_q, self.asr_q, self.stop_ev).start()
        TranslatorWorker(c, self.asr_q, self.sub_q, self.stop_ev).start()
        log.info("Rodando: modelo '%s' em %s, audio '%s'", c.model, self.device, self.device_name)

    def on_final(self, s: Subtitle) -> None:
        """Chamado a cada frase finalizada: grava e registra latencias."""
        if self.transcript:
            self.transcript.add(s)
        total = (time.monotonic() - s.t_cap) * 1000
        log.info("[%s] %s\n   -> %s\n   latencia: fila %.0f ms | ASR %.0f ms | traducao %.0f ms | total ~%.0f ms",
                 s.lang, s.original, s.translated, s.wait_ms, s.asr_ms, s.tr_ms, total)

    def stop(self) -> None:
        self.stop_ev.set()
        if self.cap:
            self.cap.stop()
            self.cap = None
        if self.transcript:
            self.transcript.close()
            self.transcript = None


def audio_device_names() -> list:
    """Nomes dos dispositivos de captura (para a interface)."""
    try:
        if sys.platform == "win32":
            import pyaudiowpatch as pa
            pa_ = pa.PyAudio()
            nomes = [d["name"] for d in pa_.get_loopback_device_info_generator()]
            pa_.terminate()
            return nomes
        import sounddevice as sd
        return [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0]
    except Exception:
        log.exception("nao foi possivel listar dispositivos")
        return []
