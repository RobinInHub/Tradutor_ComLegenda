"""Captura do audio do sistema (loopback) -> quadros de 30 ms, 16 kHz, mono, float32."""
from __future__ import annotations

import logging
import queue
import sys
import time
from typing import Any, Optional

import numpy as np

log = logging.getLogger("captura")
SR = 16000
FRAME = 480  # 30 ms


def put_drop_oldest(q: "queue.Queue", item: Any) -> None:
    """Coloca item na fila; se estiver cheia, descarta o mais antigo (evita atraso acumulado)."""
    while True:
        try:
            q.put_nowait(item)
            return
        except queue.Full:
            try:
                q.get_nowait()
            except queue.Empty:
                pass


class Resampler:
    """Reamostra mono float32 para 16 kHz, mantendo o resto entre chamadas."""

    def __init__(self, rate: int) -> None:
        self.rate = rate
        self.buf = np.empty(0, dtype=np.float32)

    def process(self, x: np.ndarray) -> np.ndarray:
        if self.rate == SR:
            return x
        self.buf = np.concatenate([self.buf, x])
        if self.rate % SR == 0:
            f = self.rate // SR
            n = len(self.buf) // f * f
            out = self.buf[:n].reshape(-1, f).mean(axis=1)
            self.buf = self.buf[n:]
            return out.astype(np.float32)
        n_out = int(len(self.buf) * SR / self.rate)
        idx = np.arange(n_out) * (self.rate / SR)
        out = np.interp(idx, np.arange(len(self.buf)), self.buf)
        self.buf = self.buf[int(n_out * self.rate / SR):]
        return out.astype(np.float32)


class AudioCapture:
    def __init__(self, device_hint: str, out_q: "queue.Queue") -> None:
        self.hint = device_hint.lower()
        self.out_q = out_q
        self._stream: Any = None
        self._pa: Any = None
        self._res: Optional[Resampler] = None
        self._rest = np.empty(0, dtype=np.float32)
        self.device_name = ""

    # ---- conversao comum -------------------------------------------------
    def _feed(self, mono: np.ndarray) -> None:
        assert self._res is not None
        x = np.concatenate([self._rest, self._res.process(mono)])
        n = len(x) // FRAME
        for i in range(n):
            put_drop_oldest(self.out_q, (x[i * FRAME:(i + 1) * FRAME].copy(), time.monotonic()))
        self._rest = x[n * FRAME:]

    # ---- Windows: WASAPI loopback ------------------------------------------
    def _start_windows(self) -> None:
        try:
            import pyaudiowpatch as pa
        except ImportError as e:
            raise RuntimeError("Instale: pip install pyaudiowpatch") from e
        self._pa = pa.PyAudio()
        loops = list(self._pa.get_loopback_device_info_generator())
        dev = None
        if self.hint:
            dev = next((d for d in loops if self.hint in d["name"].lower()), None)
            if dev is None:
                raise RuntimeError(f"Dispositivo '{self.hint}' nao encontrado. Use --list-devices.")
        else:
            wasapi = self._pa.get_host_api_info_by_type(pa.paWASAPI)
            saida = self._pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
            dev = saida if saida.get("isLoopbackDevice") else next(
                (d for d in loops if saida["name"] in d["name"]), None)
            if dev is None:
                raise RuntimeError("Nenhum loopback WASAPI para a saida padrao.")
        ch, rate = int(dev["maxInputChannels"]), int(dev["defaultSampleRate"])
        self.device_name = dev["name"]
        self._res = Resampler(rate)

        def cb(data, frames, t, status):
            x = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
            if ch > 1:
                x = x[: len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
            self._feed(x)
            return (None, pa.paContinue)

        self._stream = self._pa.open(format=pa.paInt16, channels=ch, rate=rate, input=True,
                                     input_device_index=dev["index"],
                                     frames_per_buffer=int(rate * 0.03), stream_callback=cb)

    # ---- Linux: monitor do PulseAudio/PipeWire -----------------------------
    def _start_linux(self) -> None:
        try:
            import sounddevice as sd
        except ImportError as e:
            raise RuntimeError("Instale: pip install sounddevice (e libportaudio2)") from e
        devs = [(i, d) for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0]
        key = self.hint or "monitor"
        found = next(((i, d) for i, d in devs if key in d["name"].lower()), None)
        if found is None:
            raise RuntimeError("Nenhum dispositivo 'monitor' encontrado. Use --list-devices.")
        idx, d = found
        rate, ch = int(d["default_samplerate"]), min(2, d["max_input_channels"])
        self.device_name = d["name"]
        self._res = Resampler(rate)

        def cb(indata, frames, t, status):
            self._feed(indata.mean(axis=1).astype(np.float32))

        self._stream = sd.InputStream(device=idx, channels=ch, samplerate=rate, dtype="float32",
                                      blocksize=int(rate * 0.03), callback=cb)
        self._stream.start()

    def start(self) -> None:
        if sys.platform == "win32":
            self._start_windows()
        else:
            self._start_linux()
        log.info("Capturando de: %s", self.device_name)

    def stop(self) -> None:
        try:
            if self._stream is not None:
                if hasattr(self._stream, "stop_stream"):
                    self._stream.stop_stream()
                else:
                    self._stream.stop()
                self._stream.close()
            if self._pa is not None:
                self._pa.terminate()
        except Exception:
            log.exception("erro ao parar captura")


def list_devices() -> None:
    if sys.platform == "win32":
        import pyaudiowpatch as pa
        p = pa.PyAudio()
        for d in p.get_loopback_device_info_generator():
            print(f"[loopback] {d['name']}  ({int(d['defaultSampleRate'])} Hz)")
        p.terminate()
    else:
        import sounddevice as sd
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0:
                print(f"[{i}] {d['name']}")
