from __future__ import annotations

import asyncio
import re
from concurrent.futures import ThreadPoolExecutor

import structlog

from .interface import BaseSpeechRecognizer, TempFile

logger = structlog.getLogger(__name__)


try:
    from pywhispercpp.model import Model
except (ImportError, ModuleNotFoundError):
    logger.error("'pywhispercpp' recognition core dependencies not installed")
    raise


def add_space_after_punctuation(text):
    # This regex looks for punctuation followed directly by a letter or digit
    result = re.sub(r"([.,!?])(\w)", r"\1 \2", text)
    # Remove any double spaces that might appear
    result = re.sub(r"\s+", " ", result)
    return result.strip()


class PyWhisperCppSpeechRecognizer(BaseSpeechRecognizer):
    def __init__(self, model: "Model", lang: str) -> None:
        self.model = model
        self.lang = lang
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pywhispercpp")

    @classmethod
    def from_options(cls, **options) -> PyWhisperCppSpeechRecognizer:
        logger.info("Loading whisper model", options=options)
        model = Model(
            model=options["model"],
            models_dir=options.get("models_dir", None),
            params_sampling_strategy=options.get("params_sampling_strategy", 0),
        )
        logger.info("Whisper model loaded")
        return cls(model, lang=options.get("language", None))

    async def recognize(self, file: TempFile) -> str:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._worker, self._recognize, file.name)

    def _recognize(self, path: str) -> str:
        segments = self.model.transcribe(path, language=self.lang)
        return add_space_after_punctuation(" ".join(segment.text for segment in segments))
