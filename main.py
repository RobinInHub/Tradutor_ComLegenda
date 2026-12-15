"""Legendas ao vivo do audio do sistema.  Uso: python main.py [--model base] [--list-devices]"""
from __future__ import annotations

import logging
import queue
import sys
import threading
import time
from pathlib import Path

from audio_capture import AudioCapture, list_devices
from asr import StreamingTranscriber, load_model
from config import BASE, load_config
from translator import Subtitle, TranslatorWorker

log = logging.getLogger("main")


def srt_t(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


class Transcript:
    """Grava .srt e .txt incrementalmente (nao perde nada se fechar de repente)."""

    def __init__(self, cfg) -> None:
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


def report(s: Subtitle) -> None:
    total = (time.monotonic() - s.t_cap) * 1000
    print(f"[{s.lang}] {s.original}\n   -> {s.translated}\n   latencia: fila {s.wait_ms:.0f} ms | "
          f"ASR {s.asr_ms:.0f} ms | traducao {s.tr_ms:.0f} ms | total ~{total:.0f} ms", flush=True)


def main() -> int:
    cfg, args = load_config()
    logging.basicConfig(filename=BASE / "legenda.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger().addHandler(logging.StreamHandler(sys.stderr))
    if args.list_devices:
        list_devices()
        return 0

    stop = threading.Event()
    audio_q: queue.Queue = queue.Queue(maxsize=max(10, int(cfg.max_queue_s / 0.03)))
    asr_q: queue.Queue = queue.Queue()
    sub_q: queue.Queue = queue.Queue()

    try:
        model, dev = load_model(cfg)
        cap = AudioCapture(cfg.audio_device, audio_q)
        cap.start()
    except Exception as e:
        log.exception("falha ao iniciar")
        print(f"Erro: {e}", file=sys.stderr)
        return 1
    print(f"Modelo '{cfg.model}' em {dev}. Audio: {cap.device_name}. Toque algo (Ctrl+C ou Esc sai).")

    transcript = Transcript(cfg)
    asr = StreamingTranscriber(cfg, model, audio_q, asr_q, stop)
    tr = TranslatorWorker(cfg, asr_q, sub_q, stop)
    asr.start()
    tr.start()

    def on_final(s: Subtitle) -> None:
        transcript.add(s)
        report(s)

    try:
        if args.no_overlay:
            while True:
                s = sub_q.get()
                if s.kind == "final":
                    on_final(s)
        else:
            from overlay import Overlay
            Overlay(cfg, sub_q, on_final, stop.set).run()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        cap.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
