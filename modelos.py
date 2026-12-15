"""Catalogo e download dos modelos Whisper. Os modelos ficam na pasta modelos/ ao lado do programa."""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Optional

from config import BASE

# Definidos antes de qualquer import do huggingface_hub. O backend Xet pode travar em 0 MB no
# Windows; com ele desligado o download usa HTTPS comum e o andamento aparece na pasta.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "30")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

log = logging.getLogger("modelos")
PASTA = BASE / "modelos"
ARQUIVOS = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]

# nome: (repositorio no Hugging Face, multilingue, tamanho aproximado em MB, descricao)
# Os tamanhos sao estimativas (parametros x 2 bytes); small e medido (483 MB).
CATALOGO: dict = {
    "tiny": ("Systran/faster-whisper-tiny", True, 75, "mais rapido, menos preciso"),
    "tiny.en": ("Systran/faster-whisper-tiny.en", False, 75, "so ingles"),
    "base": ("Systran/faster-whisper-base", True, 145, "rapido"),
    "base.en": ("Systran/faster-whisper-base.en", False, 145, "so ingles"),
    "small": ("Systran/faster-whisper-small", True, 485, "equilibrado"),
    "small.en": ("Systran/faster-whisper-small.en", False, 485, "so ingles"),
    "medium": ("Systran/faster-whisper-medium", True, 1530, "mais preciso, mais pesado"),
    "medium.en": ("Systran/faster-whisper-medium.en", False, 1530, "so ingles"),
    "turbo": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", True, 1600, "large-v3 mais rapido"),
    "large-v2": ("Systran/faster-whisper-large-v2", True, 3100, "o mais pesado"),
    "large-v3": ("Systran/faster-whisper-large-v3", True, 3100, "o mais preciso, pesado"),
    "distil-small.en": ("Systran/faster-distil-whisper-small.en", False, 330, "so ingles, rapido"),
    "distil-medium.en": ("Systran/faster-distil-whisper-medium.en", False, 790, "so ingles"),
    "distil-large-v3": ("Systran/faster-distil-whisper-large-v3", False, 1500, "so ingles, rapido e preciso"),
}


def nomes() -> list:
    return list(CATALOGO)


def caminho(nome: str) -> Path:
    return PASTA / nome


def instalado(nome: str) -> bool:
    d = caminho(nome)
    return (d / ".ok").is_file() and (d / "model.bin").is_file()


def resolver(nome: str) -> str:
    """Se o nome esta no catalogo e instalado, devolve a pasta local; senao, devolve o proprio valor."""
    if nome in CATALOGO and instalado(nome):
        return str(caminho(nome))
    return nome


def multilingue(nome: str) -> Optional[bool]:
    return CATALOGO[nome][1] if nome in CATALOGO else None


def descricao(nome: str) -> str:
    if nome not in CATALOGO:
        return "modelo personalizado (nome ou pasta)"
    _, multi, mb, desc = CATALOGO[nome]
    tam = f"~{mb / 1000:.1f} GB" if mb >= 1000 else f"~{mb} MB"
    estado = "instalado" if instalado(nome) else "nao instalado"
    return f"{'multilingue' if multi else 'so ingles'} | {tam} | {desc} | {estado}"


def _tamanho(d: Path) -> int:
    total = 0
    for p in d.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return total


def baixar(nome: str, tentativas: int = 3) -> Path:
    """Baixa o modelo para modelos/<nome>, registrando o andamento no log."""
    if nome not in CATALOGO:
        raise ValueError(f"Modelo desconhecido: {nome}")
    from huggingface_hub import snapshot_download

    repo, _, mb, _ = CATALOGO[nome]
    destino = caminho(nome)
    destino.mkdir(parents=True, exist_ok=True)
    parar = threading.Event()

    def acompanhar() -> None:
        ultimo, parado = -1, 0
        while not parar.wait(3):
            atual = _tamanho(destino)
            parado = parado + 3 if atual == ultimo else 0
            ultimo = atual
            aviso = f" (sem progresso ha {parado} s)" if parado >= 30 else ""
            log.info("Baixando %s: %.0f MB de ~%d MB%s", nome, atual / 1e6, mb, aviso)

    threading.Thread(target=acompanhar, daemon=True).start()
    try:
        for i in range(1, tentativas + 1):
            try:
                log.info("Baixando '%s' de %s (tentativa %d/%d) ...", nome, repo, i, tentativas)
                snapshot_download(repo, local_dir=str(destino), allow_patterns=ARQUIVOS)
                break
            except Exception as e:
                log.error("Falha no download (%s): %s", nome, e)
                if i == tentativas:
                    raise
                time.sleep(3)
    finally:
        parar.set()
    if not (destino / "model.bin").is_file():
        raise RuntimeError(f"Download incompleto: {destino / 'model.bin'} nao foi criado.")
    (destino / ".ok").write_text("ok", encoding="utf-8")
    log.info("Modelo '%s' instalado em %s", nome, destino)
    return destino
