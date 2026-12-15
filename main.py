"""Versao de linha de comando.  Uso: python main.py [--model base] [--list-devices] [--no-overlay]
Para a interface grafica sem console, use Legenda.vbs (ou app.pyw)."""
from __future__ import annotations

import logging
import queue
import sys

from audio_capture import list_devices
from config import BASE, load_config
from pipeline import Pipeline

log = logging.getLogger("main")


def main() -> int:
    cfg, args = load_config()
    logging.basicConfig(filename=BASE / "legenda.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger().addHandler(logging.StreamHandler(sys.stderr))
    if args.list_devices:
        list_devices()
        return 0
    pipe = Pipeline(cfg)
    try:
        pipe.start()
    except Exception as e:
        log.exception("falha ao iniciar")
        print(f"Erro: {e}", file=sys.stderr)
        return 1
    try:
        if args.no_overlay:
            while True:
                try:
                    s = pipe.sub_q.get(timeout=0.5)
                except queue.Empty:
                    continue
                if s.kind == "final":
                    pipe.on_final(s)
        else:
            from overlay import Overlay
            Overlay(cfg, pipe.sub_q, pipe.on_final, pipe.stop_ev.set).run()
    except KeyboardInterrupt:
        pass
    finally:
        pipe.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
