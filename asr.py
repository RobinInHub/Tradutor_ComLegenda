"""Reconhecimento em streaming com faster-whisper (CUDA float16 -> CPU int8)."""
from __future__ import annotations

import importlib.util
import logging
import os
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

from audio_capture import FRAME, SR, put_drop_oldest
from config import Config

log = logging.getLogger("asr")
FRAME_S = FRAME / SR
LIMIAR_IDIOMA = 0.3  # com idioma fixo: abaixo desta probabilidade do idioma escolhido, a fala e ignorada


@dataclass
class Utterance:
    kind: str          # "partial" | "final"
    text: str
    lang: str
    t0: float          # inicio (s desde o comeco do stream)
    t1: float
    t_cap: float       # monotonic do ultimo quadro de audio usado
    wait_ms: float     # fila de audio -> inicio da decodificacao
    asr_ms: float


def _add_cuda_dlls() -> None:
    """Expoe cuBLAS/cuDNN instalados via pip (nvidia-*-cu12) no Windows."""
    if os.name != "nt":
        return
    for name in ("nvidia.cublas", "nvidia.cudnn"):
        try:
            spec = importlib.util.find_spec(name)
        except Exception:
            continue
        for loc in (spec.submodule_search_locations or []) if spec else []:
            b = os.path.join(loc, "bin")
            if os.path.isdir(b):
                os.add_dll_directory(b)
                os.environ["PATH"] = b + os.pathsep + os.environ.get("PATH", "")


def load_model(cfg: Config) -> tuple[Any, str]:
    """Carrega o modelo e faz warm-up. Erros de DLL da GPU so aparecem na 1a inferencia."""
    _add_cuda_dlls()
    from faster_whisper import WhisperModel
    import ctranslate2

    opcoes: list[tuple[str, str]] = []
    if cfg.device in ("auto", "cuda"):
        try:
            if ctranslate2.get_cuda_device_count() > 0:
                opcoes.append(("cuda", "float16"))
            elif cfg.device == "cuda":
                log.warning("CUDA pedido, mas nenhuma GPU foi detectada.")
        except Exception:
            log.exception("falha ao consultar CUDA")
    if cfg.device != "cuda" or not opcoes:
        opcoes.append(("cpu", "int8"))

    for dev, ctype in opcoes:
        try:
            log.info("Carregando '%s' em %s/%s ...", cfg.model, dev, ctype)
            m = WhisperModel(cfg.model, device=dev, compute_type=ctype)
            t = time.perf_counter()
            list(m.transcribe(np.zeros(SR * 2, dtype=np.float32), language="en", beam_size=1)[0])
            log.info("Warm-up ok (%.0f ms) em %s", (time.perf_counter() - t) * 1000, dev)
            return m, dev
        except Exception as e:
            log.error("Falha em %s/%s: %s", dev, ctype, e, exc_info=True)
    raise RuntimeError("Nao foi possivel carregar o modelo (veja legenda.log).")


class StreamingTranscriber(threading.Thread):
    """Consome quadros de 30 ms, gera textos parciais e finais."""

    def __init__(self, cfg: Config, model: Any, audio_q: "queue.Queue", out_q: "queue.Queue",
                 stop: threading.Event) -> None:
        super().__init__(daemon=True, name="asr")
        self.cfg, self.model, self.audio_q, self.out_q, self.stop = cfg, model, audio_q, out_q, stop
        self.task = "translate" if (cfg.translator == "whisper") else "transcribe"
        self.lang: Optional[str] = None if cfg.source_lang == "auto" else cfg.source_lang
        self.n_frames = 0  # contador global para timestamps

    @staticmethod
    def _prob(info: Any, lang: str) -> float:
        for l, p in (getattr(info, "all_language_probs", None) or []):
            if l == lang:
                return float(p)
        return 0.0

    def _decode(self, audio: np.ndarray) -> tuple[str, str]:
        def run(lang: Optional[str]) -> tuple[Any, Any]:
            return self.model.transcribe(
                audio, language=lang, task=self.task, beam_size=self.cfg.beam_size,
                vad_filter=True, vad_parameters={"min_silence_duration_ms": 300},
                condition_on_previous_text=False, without_timestamps=True, temperature=0.0)

        # Detecta o idioma antes (o texto so e decodificado ao percorrer os segmentos).
        segs, info = run(None)
        lang = info.language
        if self.lang is not None and lang != self.lang:
            # Idioma fixo escolhido: ignora a fala de outros idiomas.
            if self._prob(info, self.lang) < LIMIAR_IDIOMA:
                return "", self.lang
            segs, info = run(self.lang)
            lang = self.lang
        return " ".join(s.text.strip() for s in segs).strip(), lang

    def _emit(self, kind: str, frames: list, t_cap: float, first_idx: int) -> None:
        audio = np.concatenate(frames)
        t_start = time.monotonic()
        text, lang = self._decode(audio)
        t_end = time.monotonic()
        if not text:
            return
        if self.task == "translate":
            lang = "en"
        self.out_q.put(Utterance(kind, text, lang, first_idx * FRAME_S,
                                 (first_idx + len(frames)) * FRAME_S, t_cap,
                                 (t_start - t_cap) * 1000, (t_end - t_start) * 1000))

    def run(self) -> None:
        c = self.cfg
        pre: deque = deque(maxlen=max(1, int(c.preroll_s / FRAME_S)))
        utt: list = []
        first_idx = 0
        speech_s = silence_s = 0.0
        last_partial = 0.0
        t_cap = time.monotonic()
        max_frames = int(c.max_utterance_s / FRAME_S)
        while not self.stop.is_set():
            try:
                frame, t_cap = self.audio_q.get(timeout=0.2)
            except queue.Empty:
                continue
            idx, self.n_frames = self.n_frames, self.n_frames + 1
            is_speech = float(np.sqrt(np.mean(frame ** 2))) > c.energy_threshold
            if not utt:
                pre.append(frame)
                if not is_speech:
                    continue
                utt, first_idx = list(pre), idx - len(pre) + 1
                pre.clear()
                speech_s, silence_s, last_partial = 0.0, 0.0, time.monotonic()
            else:
                utt.append(frame)
            if is_speech:
                speech_s += FRAME_S
                silence_s = 0.0
            else:
                silence_s += FRAME_S
            fim = silence_s >= c.endpoint_silence_s or len(utt) >= max_frames
            try:
                if fim:
                    if speech_s >= 0.25:
                        self._emit("final", utt, t_cap, first_idx)
                    utt = []
                elif is_speech and time.monotonic() - last_partial >= c.step_s \
                        and self.audio_q.qsize() < 10:  # sem atraso acumulado -> vale a pena
                    self._emit("partial", utt, t_cap, first_idx)
                    last_partial = time.monotonic()
            except Exception:
                log.exception("erro de transcricao")
                utt = []
