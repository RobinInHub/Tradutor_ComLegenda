"""Configuracao: carrega config.yaml e aplica argumentos de linha de comando."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Optional

import yaml

BASE = Path(__file__).resolve().parent


@dataclass
class Config:
    source_lang: str = "auto"         # idioma falado ("auto" = detectar)
    target_lang: str = "pt-BR"        # idioma da legenda
    model: str = "small"              # tiny | base | small | distil-large-v3 | pasta local
    device: str = "auto"              # auto | cuda | cpu
    audio_device: str = ""            # parte do nome do dispositivo ("" = padrao)
    translator: str = "argos"         # argos | whisper | deepl | google | none
    beam_size: int = 1
    step_s: float = 0.7               # de quanto em quanto tempo gerar texto parcial
    max_utterance_s: float = 6.0      # janela maxima por frase (trecho fecha ao atingir)
    endpoint_silence_s: float = 0.5   # silencio que fecha a frase
    preroll_s: float = 0.3            # audio guardado antes do inicio da fala
    energy_threshold: float = 0.006   # RMS minimo para considerar fala (porta de entrada barata)
    max_queue_s: float = 3.0          # audio mais antigo que isso e descartado
    show_original: bool = True
    font_size: int = 28
    max_lines: int = 2
    max_chars_line: int = 55
    hide_after_s: float = 4.0
    overlay_bottom_margin: int = 90
    save_srt: bool = True
    save_txt: bool = True
    output_dir: str = "transcricoes"


def load_config(argv: Optional[list] = None) -> tuple[Config, argparse.Namespace]:
    ap = argparse.ArgumentParser(description="Legendas ao vivo do audio do sistema")
    ap.add_argument("--config", default=str(BASE / "config.yaml"))
    ap.add_argument("--list-devices", action="store_true", help="lista dispositivos e sai")
    ap.add_argument("--no-overlay", action="store_true", help="so console")
    for f in fields(Config):
        flag = "--" + f.name.replace("_", "-")
        if f.type in ("bool", bool):
            continue
        ap.add_argument(flag, default=None)
    args = ap.parse_args(argv)

    data: dict = {}
    p = Path(args.config)
    if p.exists():
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    cfg = Config()
    for f in fields(Config):
        v = data.get(f.name, getattr(cfg, f.name))
        cli = getattr(args, f.name, None)
        if cli is not None:
            v = cli
        default = getattr(cfg, f.name)
        if isinstance(default, bool):
            v = bool(v)
        elif isinstance(default, int):
            v = int(v)
        elif isinstance(default, float):
            v = float(v)
        setattr(cfg, f.name, v)
    return cfg, args
