"""Catalogo e download dos modelos Whisper. Os modelos ficam na pasta modelos/ ao lado do programa."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from config import BASE

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

log = logging.getLogger("modelos")
PASTA = BASE / "modelos"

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


def _curl() -> str:
    exe = shutil.which("curl.exe") or shutil.which("curl")
    if not exe:
        raise RuntimeError("curl.exe nao encontrado (ele vem com o Windows 10 e 11).")
    return exe


def _baixar_arquivo(repo: str, arq: str, destino: Path, obrigatorio: bool, tentativas: int = 4) -> bool:
    """Baixa um arquivo com curl.exe (mostra o progresso e retoma se cair). False se nao existe no repositorio."""
    final = destino / arq
    if final.is_file() and final.stat().st_size > 0:
        log.info("%s ja existe, pulando.", arq)
        return True
    parcial = destino / (arq + ".part")
    url = f"https://huggingface.co/{repo}/resolve/main/{arq}"
    cmd = [_curl(), "-f", "-L", "-C", "-", "--connect-timeout", "30", "--retry", "3",
           "--retry-delay", "3", "-o", str(parcial), url]
    rc = 1
    for i in range(1, tentativas + 1):
        log.info("Baixando %s (tentativa %d/%d): %s", arq, i, tentativas, url)
        rc = subprocess.run(cmd).returncode
        if rc == 0 or rc == 22:  # 22 = HTTP 404 e semelhantes
            break
    if rc == 0:
        parcial.replace(final)
        log.info("%s baixado.", arq)
        return True
    if rc == 22 and not obrigatorio:
        log.info("%s nao existe neste modelo, pulando.", arq)
        return False
    raise RuntimeError(f"curl falhou em {arq} (codigo {rc}).")


def baixar(nome: str) -> Path:
    """Baixa o modelo para modelos/<nome> com curl.exe e marca como instalado no fim."""
    if nome not in CATALOGO:
        raise ValueError(f"Modelo desconhecido: {nome}")
    repo = CATALOGO[nome][0]
    destino = caminho(nome)
    destino.mkdir(parents=True, exist_ok=True)
    for arq in ("config.json", "tokenizer.json"):
        _baixar_arquivo(repo, arq, destino, True)
    _baixar_arquivo(repo, "preprocessor_config.json", destino, False)
    if not _baixar_arquivo(repo, "vocabulary.json", destino, False):
        _baixar_arquivo(repo, "vocabulary.txt", destino, True)
    _baixar_arquivo(repo, "model.bin", destino, True)
    modelo = destino / "model.bin"
    if not modelo.is_file() or modelo.stat().st_size < 10_000_000:
        raise RuntimeError(f"Download incompleto: {modelo}")
    (destino / ".ok").write_text("ok", encoding="utf-8")
    log.info("Modelo '%s' instalado em %s", nome, destino)
    return destino
