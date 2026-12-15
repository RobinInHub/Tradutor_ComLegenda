"""Traducao: Argos (offline), Whisper (ingles), DeepL ou Google (online), com cache."""
from __future__ import annotations

import json
import logging
import os
import queue
import sys
import threading
import time
import urllib.parse
import urllib.request
from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional

# Antes de importar o Argos: usa MiniSBD e nao o Stanza (cujos arquivos estavam com permissao negada).
os.environ.setdefault("ARGOS_CHUNK_TYPE", "MINISBD")
os.environ.setdefault("ARGOS_STANZA_AVAILABLE", "false")

from asr import Utterance
from config import Config

log = logging.getLogger("traducao")

# False: so aparece a legenda ja traduzida (a frase final). True: mostra tambem os textos
# parciais, no idioma original, enquanto a frase ainda esta sendo falada.
MOSTRAR_PARCIAIS = False
PAUSA_APOS_FALHA_S = 8.0


@dataclass
class Subtitle:
    kind: str
    original: str
    translated: str
    lang: str
    t0: float
    t1: float
    t_cap: float
    wait_ms: float
    asr_ms: float
    tr_ms: float


def base(code: str) -> str:
    return code.split("-")[0].lower()


class Translator:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.target = cfg.target_lang
        self.mode = cfg.translator
        self.cache: "OrderedDict[tuple, str]" = OrderedDict()
        self._argos_ok: dict[str, bool] = {}  # so guarda sucessos: se falhar, tenta de novo depois
        self._fail_until = 0.0  # apos uma falha, nao tenta de novo por alguns segundos

    # ---- Argos ------------------------------------------------------------
    def _argos_ready(self, src: str) -> bool:
        if self._argos_ok.get(src):
            return True
        ok = False
        try:
            import argostranslate.package as pkg
            import argostranslate.translate as tr
            tgt = base(self.target)

            def have() -> bool:
                langs = tr.get_installed_languages()
                a = next((x for x in langs if x.code == src), None)
                b = next((x for x in langs if x.code == tgt), None)
                return bool(a and b and a.get_translation(b))

            if not have():
                log.info("Baixando pacotes Argos %s -> %s ...", src, tgt)
                pkg.update_package_index()
                avail = pkg.get_available_packages()
                pares = [(src, tgt)] if any(p.from_code == src and p.to_code == tgt for p in avail) \
                    else [(src, "en"), ("en", tgt)]  # pivo via ingles
                for a, b in pares:
                    p = next((x for x in avail if x.from_code == a and x.to_code == b), None)
                    if p:
                        pkg.install_from_path(p.download())
            ok = have()
        except Exception:
            log.exception("Argos indisponivel")
        if ok:
            self._argos_ok[src] = True
        return ok

    def _argos(self, text: str, src: str) -> str:
        if not self._argos_ready(src):
            raise RuntimeError(f"Argos sem pacote de idioma {src} -> {base(self.target)}")
        import argostranslate.translate as tr
        return tr.translate(text, src, base(self.target))

    def warmup(self, src: str) -> None:
        """Carrega o Argos antes da primeira fala (a primeira traducao carrega modelo e divisor de frases)."""
        if self.mode != "argos" or src in ("auto", "") or base(src) == base(self.target):
            return
        t = time.monotonic()
        try:
            self._argos("Hello.", src)
            log.info("Argos pronto (%.0f ms).", (time.monotonic() - t) * 1000)
        except Exception as e:
            log.error("Argos nao ficou pronto: %s", e)

    # ---- Online -----------------------------------------------------------
    def _deepl(self, text: str, src: str) -> str:
        key = os.environ.get("DEEPL_API_KEY", "")
        host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
        data = urllib.parse.urlencode({"text": text, "target_lang": self.target.upper()}).encode()
        req = urllib.request.Request(f"https://{host}/v2/translate", data=data,
                                     headers={"Authorization": f"DeepL-Auth-Key {key}"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)["translations"][0]["text"]

    def _google(self, text: str, src: str) -> str:
        key = os.environ.get("GOOGLE_API_KEY", "")
        data = urllib.parse.urlencode({"q": text, "target": base(self.target), "source": src,
                                       "format": "text", "key": key}).encode()
        with urllib.request.urlopen("https://translation.googleapis.com/language/translate/v2",
                                    data=data, timeout=5) as r:
            return json.load(r)["data"]["translations"][0]["translatedText"]

    # ---- API --------------------------------------------------------------
    def translate(self, text: str, src: str) -> str:
        if self.mode in ("none", "whisper") or base(src) == base(self.target):
            return text
        if time.monotonic() < self._fail_until:
            return text
        k = (text, src)
        if k in self.cache:
            self.cache.move_to_end(k)
            return self.cache[k]
        try:
            fn = {"argos": self._argos, "deepl": self._deepl, "google": self._google}[self.mode]
            out = fn(text, src)
        except Exception:
            log.error("falha na traducao (%s): %s | nova tentativa em %.0f s",
                      self.mode, sys.exc_info()[1], PAUSA_APOS_FALHA_S)
            self._fail_until = time.monotonic() + PAUSA_APOS_FALHA_S
            return text
        self.cache[k] = out
        if len(self.cache) > 2000:
            self.cache.popitem(last=False)
        return out


class TranslatorWorker(threading.Thread):
    """Le Utterance, entrega Subtitle. Parciais velhos sao descartados; finais nunca."""

    def __init__(self, cfg: Config, in_q: "queue.Queue", out_q: "queue.Queue",
                 stop: threading.Event) -> None:
        super().__init__(daemon=True, name="traducao")
        self.cfg = cfg
        self.tr, self.in_q, self.out_q, self.stop = Translator(cfg), in_q, out_q, stop

    def run(self) -> None:
        self.tr.warmup(self.cfg.source_lang)
        while not self.stop.is_set():
            try:
                items = [self.in_q.get(timeout=0.2)]
            except queue.Empty:
                continue
            while True:
                try:
                    items.append(self.in_q.get_nowait())
                except queue.Empty:
                    break
            finais = [u for u in items if u.kind == "final"]
            if not finais:
                if MOSTRAR_PARCIAIS:
                    u = items[-1]
                    self.out_q.put(Subtitle(u.kind, u.text, u.text, u.lang, u.t0, u.t1, u.t_cap,
                                            u.wait_ms, u.asr_ms, 0.0))
                continue
            for u in finais:
                t = time.monotonic()
                out = self.tr.translate(u.text, u.lang)
                self.out_q.put(Subtitle(u.kind, u.text, out, u.lang, u.t0, u.t1, u.t_cap,
                                        u.wait_ms, u.asr_ms, (time.monotonic() - t) * 1000))
