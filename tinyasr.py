"""tinyasr in Python: a thin ctypes wrapper over the C API (libtinyasr).

tinyasr (https://github.com/dkaraush/tinyasr) is a small multilingual speech recogniser: INT4
Zipformer models of 30-40 MB per model, 75 languages, run on plain CPU (~30x realtime on 4
threads). It never guesses the language: you load a model and name one of its languages.

Two ways to use it:

    from tinyasr import TinyAsr, load_audio

    model = TinyAsr.for_lang("ro")                  # picks models/ro-sq.tzf
    pcm, seconds = load_audio("samples/ro_01.wav")   # 16 kHz mono float32
    print(model.transcribe(pcm, "ro"))

    with model.stream("ro") as s:                    # live: partials + end of turn
        for chunk in chunks_of_100ms(pcm):
            for event in s.push(chunk):
                ...

Both want 16 kHz mono float32 audio in [-1, 1]. load_audio() reads anything soundfile or ffmpeg
can open and resamples to 16 kHz with a proper band-limited filter (a plain np.interp costs
about 8 points of word error rate on 8 kHz telephone audio).

Setup (build the library, download the models, make a venv): ./setup.sh on macOS/Linux,
setup.bat on Windows.
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path
from typing import Iterator

import numpy as np

HERE = Path(__file__).resolve().parent
SAMPLE_RATE = 16000
ERR_LEN = 512
VERSION = 10                       # C API version this wrapper was written for
IS_WINDOWS = sys.platform == "win32"
SETUP_HINT = "setup.bat" if IS_WINDOWS else "./setup.sh"

# Handles returned by os.add_dll_directory (Windows); kept alive so the search path stays active.
_DLL_DIRS: list = []

# Which model covers which language. Files are <name>.tzf in models/ (see setup.py).
LANG_MODELS = {
    "ro": "ro-sq", "sq": "ro-sq",
    "en": "en-ru-uk", "ru": "en-ru-uk", "uk": "en-ru-uk",
}


def default_lib() -> Path:
    """lib/libtinyasr.dylib on macOS, lib/libtinyasr.so on Linux, lib/tinyasr.dll on Windows.

    Rust names a cdylib `tinyasr.dll` on Windows (no `lib` prefix) and `libtinyasr.*` elsewhere.
    TINYASR_LIB overrides the path on every platform.
    """
    if os.environ.get("TINYASR_LIB"):
        return Path(os.environ["TINYASR_LIB"])
    if IS_WINDOWS:
        names = ("tinyasr.dll", "libtinyasr.dll")
    elif sys.platform == "darwin":
        names = ("libtinyasr.dylib",)
    else:
        names = ("libtinyasr.so",)
    lib_dir = HERE / "lib"
    for name in names:
        candidate = lib_dir / name
        if candidate.is_file():
            return candidate
    return lib_dir / names[0]


def _err(buf) -> str:
    return buf.value.decode("utf-8", "replace")


def utf8_stdio() -> None:
    """Print UTF-8 (Romanian diacritics, JSON) on Windows consoles and redirected output."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):  # not a TextIOWrapper (pytest, IDEs, ...)
            pass


def _bind(lib: ctypes.CDLL) -> None:
    """Argument and return types for every C entry point this wrapper uses."""
    c = ctypes
    P = c.c_void_p
    lib.tinyasr_version.restype = c.c_uint32
    lib.tinyasr_load_file.restype = P
    lib.tinyasr_load_file.argtypes = [c.c_char_p, c.c_char_p, c.c_char_p, c.c_size_t]
    lib.tinyasr_free.argtypes = [P]
    lib.tinyasr_set_threads.argtypes = [P, c.c_uint32]
    lib.tinyasr_set_para_file.restype = c.c_int
    lib.tinyasr_set_para_file.argtypes = [P, c.c_char_p, c.c_char_p, c.c_size_t]
    lib.tinyasr_lang_count.restype = c.c_uint32
    lib.tinyasr_lang_count.argtypes = [P]
    lib.tinyasr_lang.restype = c.c_char_p
    lib.tinyasr_lang.argtypes = [P, c.c_uint32]
    # whole-file recogniser
    lib.tinyasr_file_new.restype = P
    lib.tinyasr_file_new.argtypes = [P, c.c_char_p, c.c_uint32, c.c_char_p, c.c_size_t]
    lib.tinyasr_file_set_context.argtypes = [P, c.c_char_p, c.c_char_p, c.c_char_p, c.c_float]
    lib.tinyasr_file_push.argtypes = [P, c.POINTER(c.c_float), c.c_size_t]
    lib.tinyasr_file_finish.argtypes = [P]
    lib.tinyasr_file_next.restype = c.c_char_p
    lib.tinyasr_file_next.argtypes = [P]
    lib.tinyasr_file_free.argtypes = [P]
    # live session
    lib.tinyasr_session_new.restype = P
    lib.tinyasr_session_new.argtypes = [P, c.c_char_p, P, c.c_uint32, c.c_int, c.c_char_p, c.c_size_t]
    lib.tinyasr_session_set_context.argtypes = [P, c.c_char_p, c.c_char_p, c.c_char_p, c.c_float]
    lib.tinyasr_session_push.restype = c.c_char_p
    lib.tinyasr_session_push.argtypes = [P, c.POINTER(c.c_float), c.c_size_t]
    lib.tinyasr_session_finish.restype = c.c_char_p
    lib.tinyasr_session_finish.argtypes = [P]
    lib.tinyasr_session_free.argtypes = [P]


def _words_text(words: list[dict]) -> str:
    """Join word dicts into text: `join` marks a word written without a space before it."""
    return "".join(("" if w.get("join") else " ") + w["text"] for w in words).strip()


class TinyAsr:
    """One loaded model set (recogniser + VAD, optionally the paragraph model).

    Read-only after loading, so one instance can serve many calls; each transcribe() or
    stream() builds its own recogniser and may run on any thread. Free it implicitly (dtor)
    or call close().
    """

    def __init__(self, model: str | Path, vad: str | Path | None = None, para: str | Path | None = None, *,
                 threads: int = 4, beam: int = 4, lib: str | Path | None = None) -> None:
        lib_path = Path(lib or default_lib())
        if IS_WINDOWS and hasattr(os, "add_dll_directory") and lib_path.parent.is_dir():
            # Python 3.8+ on Windows does not search PATH for DLL dependencies; add the library's dir.
            _DLL_DIRS.append(os.add_dll_directory(str(lib_path.parent)))
        try:
            self._lib = ctypes.CDLL(str(lib_path))
        except OSError as e:
            raise OSError(f"cannot load {lib_path}: {e} — run {SETUP_HINT} to build it, or set TINYASR_LIB") from e
        _bind(self._lib)
        if self._lib.tinyasr_version() != VERSION:
            raise RuntimeError(f"libtinyasr is C API v{self._lib.tinyasr_version()}, this wrapper wants v{VERSION}")
        vad = Path(vad) if vad else Path(model).with_name("silero_vad.onnx")
        err = ctypes.create_string_buffer(ERR_LEN)
        self._m = self._lib.tinyasr_load_file(str(model).encode(), str(vad).encode(), err, ERR_LEN)
        if not self._m:
            raise RuntimeError(f"cannot load {model}: {_err(err)}")
        if para is None:
            guess = Path(model).with_name("tinypar.tpar")
            para = guess if guess.is_file() else None
        if para and Path(para).is_file():
            if not self._lib.tinyasr_set_para_file(self._m, str(para).encode(), err, ERR_LEN):
                raise RuntimeError(f"cannot load {para}: {_err(err)}")
        self.threads = max(1, int(threads))
        self._lib.tinyasr_set_threads(self._m, self.threads)
        self.beam = max(1, int(beam))
        self.model_path = Path(model)
        self.langs = [
            self._lib.tinyasr_lang(self._m, i).decode()
            for i in range(self._lib.tinyasr_lang_count(self._m))
        ]

    # -- construction helpers ------------------------------------------------

    @classmethod
    def for_lang(cls, lang: str, models_dir: str | Path | None = None, **kw) -> "TinyAsr":
        """Load the model that has `lang` ("ro", "en", ...): models/<name>.tzf, per LANG_MODELS."""
        models = Path(models_dir) if models_dir else HERE / "models"
        name = LANG_MODELS.get(lang)
        if name and (models / f"{name}.tzf").is_file():
            return cls(models / f"{name}.tzf", **kw)
        for path in sorted(models.glob("*.tzf")):        # a model we have no entry for: ask it
            try:
                candidate = cls(path, **kw)
            except RuntimeError:
                continue
            if lang in candidate.langs:
                return candidate
            candidate.close()
        raise FileNotFoundError(
            f"no model in {models} has language {lang!r}; run {SETUP_HINT} (downloads ro-sq and en-ru-uk)")

    def close(self) -> None:
        m, self._m = getattr(self, "_m", None), None
        if m:
            self._lib.tinyasr_free(m)

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:  # noqa: BLE001 - interpreter shutdown
            pass

    # -- recognition ---------------------------------------------------------

    def _check_lang(self, language: str) -> bytes:
        if language.lower() not in [c.lower() for c in self.langs]:
            raise ValueError(f"model {self.model_path.stem} does not have {language!r}; it has: {', '.join(self.langs)}")
        return language.lower().encode()

    def transcribe_words(self, pcm: np.ndarray, language: str, prompt: str = "") -> list[dict]:
        """One finished utterance: 16 kHz mono float32 in, words out.

        Returns [{"text", "start", "end"[, "join"]}, ...] with seconds from the start of the audio.
        Empty list when no speech was found (tinyasr's Silero VAD never starts a piece without it).

        `prompt` is context biasing: its rare words are preferred by the decoder (names, shop
        names, product words). Plain common words in it are ignored.
        """
        pcm = np.ascontiguousarray(pcm, dtype=np.float32)
        if pcm.size == 0:
            return []
        lang = self._check_lang(language)
        err = ctypes.create_string_buffer(ERR_LEN)
        f = self._lib.tinyasr_file_new(self._m, lang, self.beam, err, ERR_LEN)
        if not f:
            raise RuntimeError(f"tinyasr_file_new: {_err(err)}")
        try:
            if prompt:
                self._lib.tinyasr_file_set_context(f, None, prompt.encode(), None, 0.0)
            self._lib.tinyasr_file_push(f, pcm.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), pcm.size)
            self._lib.tinyasr_file_finish(f)
            words: list[dict] = []
            while (raw := self._lib.tinyasr_file_next(f)) is not None:
                words.extend(json.loads(raw))
            return words
        finally:
            self._lib.tinyasr_file_free(f)

    def transcribe(self, pcm: np.ndarray, language: str, prompt: str = "") -> str:
        """One finished utterance: text (with punctuation and capitals), "" if there was no speech."""
        return _words_text(self.transcribe_words(pcm, language, prompt))

    def stream(self, language: str, *, prompt: str = "", low_cpu: bool = False) -> "Stream":
        """A live session: push 16 kHz audio as it arrives, read partial results and end-of-turn.

            with model.stream("ro") as s:
                for event in s.push(chunk_100ms):
                    if event["type"] == "partial": ...
        """
        return Stream(self, language, prompt=prompt, low_cpu=low_cpu)


class Stream:
    """A live tinyasr session (tinyasr_session_*): push audio, get events.

    Events, in order of arrival (see the tinyasr.h comments):
      {"type": "commit",  "words": [...]}  final words, after all earlier ones
      {"type": "partial", "open": [...], "tail": [...]}  not final yet: `open` from the full-context
                                          re-decode, `tail` from the streaming pass after it
      {"type": "eou",     "at": s, "p": p}  the end-of-turn head at a pause: p > 0.5 means the speaker
                                          has finished; only with a model that has the head
    """

    def __init__(self, model: TinyAsr, language: str, *, prompt: str = "", low_cpu: bool = False) -> None:
        self._model = model
        lang = model._check_lang(language)
        err = ctypes.create_string_buffer(ERR_LEN)
        # beam 0 = the library default (4); clock NULL = re-decodes are spaced by estimate, fine here
        self._s = model._lib.tinyasr_session_new(model._m, lang, None, 0 if model.beam == 4 else model.beam,
                                                 1 if low_cpu else 0, err, ERR_LEN)
        if not self._s:
            raise RuntimeError(f"tinyasr_session_new: {_err(err)}")
        if prompt:
            model._lib.tinyasr_session_set_context(self._s, None, prompt.encode(), None, 0.0)

    def push(self, pcm: np.ndarray) -> list[dict]:
        """Feed 16 kHz mono float32 audio (any length; 20-100 ms chunks are typical)."""
        pcm = np.ascontiguousarray(pcm, dtype=np.float32)
        if pcm.size == 0:
            return []
        raw = self._model._lib.tinyasr_session_push(
            self._s, pcm.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), pcm.size)
        return json.loads(raw) if raw else []

    def finish(self) -> list[dict]:
        """End of audio: the last events, everything final."""
        raw = self._model._lib.tinyasr_session_finish(self._s)
        return json.loads(raw) if raw else []

    def close(self) -> None:
        s, self._s = getattr(self, "_s", None), None
        if s:
            self._model._lib.tinyasr_session_free(s)

    def __enter__(self) -> "Stream":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:  # noqa: BLE001
            pass

    def words_so_far(self, events: list[dict]) -> str:
        """Text from the newest `partial` event's `open` words (a snapshot of the open sentence)."""
        for ev in reversed(events):
            if ev["type"] == "partial":
                return _words_text(ev.get("open", []))
        return ""


# -- audio -------------------------------------------------------------------

def resample_16k(audio: np.ndarray, rate: int) -> np.ndarray:
    """Band-limited resample to 16 kHz (windowed sinc, 16 lobes each side).

    Worth it for 8 kHz phone audio: plain np.interp loses about 8 points of WER.
    """
    if rate == SAMPLE_RATE:
        return audio
    ratio = SAMPLE_RATE / rate
    cutoff = 0.5 * min(1.0, ratio)
    half = int(math.ceil(16 / min(1.0, ratio)))
    k = np.arange(-half, half + 1)
    taper = np.hamming(2 * half + 1)
    padded = np.concatenate([np.zeros(half, np.float32), audio, np.zeros(half + 1, np.float32)])
    n_out = int(round(len(audio) * ratio))
    pos = np.arange(n_out) / ratio
    out = np.empty(n_out, dtype=np.float32)
    for start in range(0, n_out, 8192):
        p = pos[start:start + 8192]
        base = np.floor(p).astype(np.int64) + half
        w = np.sinc(2 * cutoff * (p[:, None] - np.floor(p)[:, None] - k[None, :])) * taper[None, :]
        w /= w.sum(axis=1, keepdims=True)
        out[start:start + 8192] = (padded[base[:, None] + k[None, :]] * w).sum(axis=1)
    return out


def _read_wav_pcm(path: Path) -> tuple[np.ndarray, int] | None:
    """Minimal fallback for plain PCM WAV, for when neither soundfile nor ffmpeg is there."""
    try:
        with wave.open(str(path)) as w:
            if w.getsampwidth() != 2 or w.getnframes() == 0:
                return None
            x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
            if w.getnchannels() > 1:
                x = x.reshape(-1, w.getnchannels()).mean(axis=1)
            return x, w.getframerate()
    except (wave.Error, EOFError):
        return None


def load_audio(path: str | Path) -> tuple[np.ndarray, float]:
    """Read any audio file -> (16 kHz mono float32 samples, seconds). Needs soundfile or ffmpeg."""
    path = Path(path)
    audio = rate = None
    try:
        import soundfile as sf
        audio, rate = sf.read(str(path), dtype="float32", always_2d=False)
    except Exception:  # noqa: BLE001 - no soundfile, or a format it cannot read (mp3 without libsndfile)
        if shutil.which("ffmpeg") is None:
            pcm = _read_wav_pcm(path)
            if pcm is None:
                raise
            audio, rate = pcm
        else:
            raw = subprocess.run(
                ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"],
                check=True, capture_output=True).stdout
            audio, rate = np.frombuffer(raw, dtype=np.float32), SAMPLE_RATE
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    audio = np.ascontiguousarray(resample_16k(audio.astype(np.float32), int(rate)), dtype=np.float32)
    return audio, len(audio) / SAMPLE_RATE


def chunks(pcm: np.ndarray, ms: int = 100) -> Iterator[np.ndarray]:
    """Split audio into chunks of `ms` milliseconds (what a live session is fed)."""
    step = int(SAMPLE_RATE * ms / 1000)
    for i in range(0, len(pcm), step):
        yield pcm[i:i + step]
