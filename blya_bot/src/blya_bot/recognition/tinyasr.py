"""Offline recognition through TinyASR's file API (include/tinyasr.h, version 10)."""

from __future__ import annotations

import asyncio
import ctypes as ct
import json
import os
import weakref
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import chain
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import av
import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, Field

from .interface import BaseSpeechRecognizer, TempFile

SAMPLE_RATE = 16_000
API_VERSION = 10
_PositiveUint32 = Annotated[int, Field(strict=True, gt=0, lt=2**32)]


class _Options(BaseModel, extra="forbid"):
    model_path: Path
    language: Literal["ru", "en", "uk"]
    threads: _PositiveUint32 | None = None
    beam_size: _PositiveUint32 | None = None
    retry_beam_size: _PositiveUint32 | None = None
    hints: str = ""
    hint_score: float | None = Field(default=None, gt=0, allow_inf_nan=False)


def _load_library(path: Path) -> ct.CDLL:
    lib = ct.CDLL(str(path))
    lib.tinyasr_version.restype = ct.c_uint32
    version = lib.tinyasr_version()
    if version != API_VERSION:
        raise RuntimeError(f"Expected TinyASR API {API_VERSION}, got {version}")

    handle, string, size = ct.c_void_p, ct.c_char_p, ct.c_size_t
    samples = np.ctypeslib.ndpointer(dtype=np.float32, ndim=1, flags="C_CONTIGUOUS")
    signatures = {
        "tinyasr_load_file": (handle, [string, string, string, size]),
        "tinyasr_set_threads": (None, [handle, ct.c_uint32]),
        "tinyasr_free": (None, [handle]),
        "tinyasr_file_new": (handle, [handle, string, ct.c_uint32, string, size]),
        "tinyasr_file_set_context": (None, [handle, string, string, string, ct.c_float]),
        "tinyasr_file_push": (None, [handle, samples, size]),
        "tinyasr_file_next": (string, [handle]),
        "tinyasr_file_finish": (None, [handle]),
        "tinyasr_file_free": (None, [handle]),
    }
    for name, (result, args) in signatures.items():
        function = getattr(lib, name)
        function.restype = result
        function.argtypes = args
    return lib


def _decode_audio(path: str) -> Iterator[NDArray[np.float32]]:
    # Keep one second of PCM at a time. Resampling to s16 matches the evaluated audio.
    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE, frame_size=SAMPLE_RATE)
    with av.open(path, options={"protocol_whitelist": "file"}) as media:
        if not media.streams.audio:
            raise ValueError("No audio stream in Telegram media")
        # A final None flushes the partial frame at the end of the recording.
        for frame in chain(media.decode(audio=0), [None]):
            for out in resampler.resample(frame):
                yield out.to_ndarray()[0].astype(np.float32) / 32768


class TinyASRSpeechRecognizer(BaseSpeechRecognizer):
    """Share one model and serialize CPU work outside the Telegram event loop."""

    def __init__(self, options: _Options) -> None:
        self._options = options
        root = options.model_path.resolve()
        self._lib = _load_library(root / "libtinyasr.so")
        error = ct.create_string_buffer(512)
        self._model = self._lib.tinyasr_load_file(
            os.fsencode(root / "en-ru-uk.tzf"),
            os.fsencode(root / "silero_vad.onnx"),
            error,
            len(error),
        )
        if not self._model:
            raise RuntimeError(f"Could not load TinyASR model: {error.value.decode()}")
        weakref.finalize(self, self._lib.tinyasr_free, self._model)
        if options.threads is not None:
            self._lib.tinyasr_set_threads(self._model, options.threads)
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tinyasr")

    @classmethod
    def from_options(cls, **options: Any) -> Self:
        """Load the checkpoint once at startup."""
        return cls(_Options.model_validate(options))

    async def recognize(self, file: TempFile) -> str:
        """Decode and transcribe a voice or video note."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._worker, self._recognize, file.name)

    def _recognize(self, path: str) -> str:
        # Zero requests the library's default beam width.
        text = self._transcribe(path, self._options.beam_size or 0)
        retry = self._options.retry_beam_size
        if not text and retry is not None and retry != self._options.beam_size:
            # A narrower beam can recover short utterances that decoded to silence.
            text = self._transcribe(path, retry)
        return text

    def _transcribe(self, path: str, beam: int) -> str:
        lib = self._lib
        opts = self._options
        error = ct.create_string_buffer(512)
        decoder = lib.tinyasr_file_new(self._model, opts.language.encode(), beam, error, len(error))
        if not decoder:
            raise RuntimeError(f"Could not open TinyASR decoder: {error.value.decode()}")
        parts: list[str] = []

        def drain() -> None:
            while payload := lib.tinyasr_file_next(decoder):
                for word in json.loads(payload):
                    if parts and not word.get("join"):
                        parts.append(" ")
                    parts.append(word["text"])

        try:
            if opts.hints:
                lib.tinyasr_file_set_context(decoder, None, opts.hints.encode(), None, opts.hint_score or 0)
            for chunk in _decode_audio(path):
                lib.tinyasr_file_push(decoder, chunk, len(chunk))
                drain()
            lib.tinyasr_file_finish(decoder)
            drain()
            return "".join(parts).strip()
        finally:
            lib.tinyasr_file_free(decoder)
