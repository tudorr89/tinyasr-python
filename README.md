# tinyasr in Python — Romanian & English

A small, self-contained way to run [tinyasr](https://github.com/dkaraush/tinyasr) from Python on a
Mac, Linux or Windows box, with the two models you asked for: **Romanian** (`ro-sq`) and
**English** (`en-ru-uk`).

tinyasr is an INT4-quantised Zipformer speech recogniser: 30–40 MB per model, 75 languages, runs
on plain CPU (~30–180× realtime depending on the machine), no GPU, no PyTorch, no network. It is
written in Rust with a C API; `tinyasr.py` here is a thin `ctypes` wrapper around that API.

```
tinyasr-python/
├── README.md               this file
├── setup.sh                macOS/Linux setup: builds libtinyasr + downloads models + makes .venv
├── setup.py                the same setup in cross-platform Python (no bash/curl/gzip needed)
├── setup.bat               Windows entry point: finds Python and runs setup.py
├── setup.ps1               PowerShell entry point for setup.py (use setup.bat if scripts are blocked)
├── tinyasr.py              the module: TinyAsr, Stream, load_audio, resample_16k
├── transcribe.py           CLI: audio file -> text (Romanian or English)
├── stream_demo.py          CLI: live/streaming mode, partials + end-of-turn, fed from a file
├── benchmark.py            CLI: WER + speed on the bundled samples
├── lib/                    built by setup: libtinyasr.dylib (macOS), libtinyasr.so (Linux), tinyasr.dll (Windows)
├── models/
│   ├── ro-sq.tzf           41 MB   languages: ro, sq
│   ├── en-ru-uk.tzf        38 MB   languages: en, ru, uk
│   ├── silero_vad.onnx     2.2 MB  voice activity detection (required by both)
│   └── tinypar.tpar        0.8 MB  paragraph / line-break model (optional, on by default)
├── samples/
│   ├── ro_01.wav ro_02.wav ro_03.wav     FLEURS Romanian, 16 kHz mono, 4.6–9.8 s
│   ├── en_01.wav en_02.wav en_03.wav     FLEURS English,  16 kHz mono, 4.6–12.6 s
│   └── transcripts.json                  ground truth for benchmark.py
└── .venv/                  numpy + soundfile
```

## Quick start

Setup is idempotent: re-running it skips whatever is already built or downloaded.

### macOS / Linux

```bash
cd ~/Downloads/tinyasr-python

# once: build the library, download the two models, make .venv
# needs git, cargo/rustc >= 1.85, python3 >= 3.10 (setup.sh also uses curl + gzip)
./setup.sh

# transcribe a file
.venv/bin/python transcribe.py samples/ro_01.wav --lang ro
.venv/bin/python transcribe.py samples/en_01.wav --lang en

# word timings, JSON, context biasing
.venv/bin/python transcribe.py samples/ro_01.wav --lang ro --words
.venv/bin/python transcribe.py samples/ro_01.wav --lang ro --json
.venv/bin/python transcribe.py call.wav --lang ro --context "gave.ro, Brichetă Zippo, Antonia"

# streaming (live) view of the same file
.venv/bin/python stream_demo.py samples/ro_02.wav --lang ro

# accuracy + speed on the six bundled sentences
.venv/bin/python benchmark.py
```

### Windows (cmd or PowerShell)

Needs `git`, Rust (`rustup`, rustc ≥ 1.85; the default MSVC toolchain also needs the Visual Studio
Build Tools "Desktop development with C++") and Python 3.10+ on `PATH`. Open a new terminal after
installing them.

```bat
cd %USERPROFILE%\Downloads\tinyasr-python

rem once: build lib\tinyasr.dll, download the two models, make .venv
setup.bat

rem transcribe a file
.venv\Scripts\python.exe transcribe.py samples\ro_01.wav --lang ro
.venv\Scripts\python.exe transcribe.py samples\en_01.wav --lang en

rem word timings, JSON, context biasing
.venv\Scripts\python.exe transcribe.py samples\ro_01.wav --lang ro --words
.venv\Scripts\python.exe transcribe.py samples\ro_01.wav --lang ro --json
.venv\Scripts\python.exe transcribe.py call.wav --lang ro --context "gave.ro, Brichetă Zippo, Antonia"

rem streaming (live) view of the same file
.venv\Scripts\python.exe stream_demo.py samples\ro_02.wav --lang ro

rem accuracy + speed on the six bundled sentences
.venv\Scripts\python.exe benchmark.py
```

In PowerShell the same commands work (`cd ~\Downloads\tinyasr-python`, `.\setup.bat`,
`.venv\Scripts\python.exe ...`). `setup.bat` just looks for Python (`py -3`, `python`, `python3`)
and runs `setup.py`; `setup.ps1` does the same if you prefer PowerShell
(`powershell -ExecutionPolicy Bypass -File setup.ps1`). `setup.py` is the cross-platform setup:
build `lib/`, download the models, create `.venv`.

`transcribe.py` accepts anything soundfile or ffmpeg can read (wav, mp3, m4a, ogg, flac) and
resamples to 16 kHz mono for you.

### Windows: building the Rust library by hand

`setup.py` already runs the build for you (see the cargo line below). Do it by hand when you want
the library without the setup script, a static lib for C/C++, or to see what failed:

1. Install **Rust for Windows** (`rustup`, toolchain `stable-x86_64-pc-windows-msvc`) and the
   **Visual Studio Build Tools** with the "Desktop development with C++" workload — that is what
   provides the linker `link.exe` (or choose the `stable-x86_64-pc-windows-gnu` toolchain with MSYS2
   instead). Upstream has no Windows docs of its own: the tinyasr README only shows
   `cargo build --release --features c-api` (Unix-style), the repo has no CI, no `.bat`/`.ps1` and no
   prebuilt releases. The only Windows-related history is the closed issue
   [#1](https://github.com/dkaraush/tinyasr/issues/1) (Windows ARM64 `sdot` detection via
   `IsProcessorFeaturePresent`, and a `rust_eh_personality` LNK2005 clash fixed for staticlibs).
   The crate is std-only with zero dependencies, and its OS-specific bits (thread affinity) are
   Linux/Android `cfg`s that fall back elsewhere, so an x86_64 MSVC build works.
2. Build the shared library (produces `target\release\tinyasr.dll`) — from `cmd` or PowerShell:

```powershell
git clone https://github.com/dkaraush/tinyasr
cd tinyasr
git checkout c2e03f26442ab2e4b9e14c3919a85eede2f86d84    # same commit setup.py pins
cargo rustc --lib --release --features c-api --crate-type cdylib
mkdir ..\tinyasr-python\lib -Force
copy target\release\tinyasr.dll ..\tinyasr-python\lib\
```

3. Models and `.venv`: run `setup.bat` once — it sees `lib\tinyasr.dll`, skips the build and only
   downloads the four model files and creates the venv. (`tinyasr.py` looks for `lib\tinyasr.dll` on
   `win32`; `TINYASR_LIB` overrides the path.)

For a C/C++ program instead of Python, build a static library with
`cargo rustc --lib --release --features c-api --crate-type staticlib` — it gives
`target\release\tinyasr.lib` on the MSVC toolchain (`libtinyasr.a` on the GNU one) — and include
`include\tinyasr.h`. A PyPI package `tinyasr` 0.2.0 exists (community, not upstream), but it ships
only macOS arm64 and Linux x86_64 wheels — there is no Windows wheel, hence the build.

## Using it from Python

### One finished recording

```python
from tinyasr import TinyAsr, load_audio

model = TinyAsr.for_lang("ro")          # loads models/ro-sq.tzf + silero_vad.onnx + tinypar.tpar
pcm, seconds = load_audio("samples/ro_01.wav")   # 16 kHz mono float32 in [-1, 1]

print(model.transcribe(pcm, "ro"))
# Mai apoi el a fost transferat la spitalul Edenbrook din Cambridge.
```

`load_audio()` returns `(samples, seconds)`. If you already have audio as a numpy array, make sure
it is **16 kHz, mono, float32, range [-1, 1]** — that is all tinyasr accepts:

```python
import soundfile as sf
pcm, rate = sf.read("clip.wav", dtype="float32")     # rate must be 16000
text = model.transcribe(pcm, "ro")
```

### Word timings

```python
for w in model.transcribe_words(pcm, "ro"):
    print(f"{w['start']:6.2f} – {w['end']:6.2f}  {w['text']}")
```

Each word is `{"text", "start", "end"}` (seconds from the start of the audio) plus `"join": true`
when it is written without a space before it (Chinese, Khmer syllables; not used for ro/en).

### The text you get back

Punctuation, capitalisation and diacritics are produced by the model — no post-processing needed:

| spoken | transcript |
|---|---|
| Romanian | `Urmați totuși sfaturile autorităților, respectați toate semnele și acordați o atenție sporită avertismentelor de siguranță.` |
| English | `However, that is not true, although there is something written on the back of the document, it is not a treasure map.` |

Numbers come out as digits or words depending on how they were said (`100%`, `nineteen`).

### Context biasing (names, shops, product words)

`prompt` is *context biasing*: rare words from that text are preferred by the decoder. Common
words are ignored automatically, so you can pass a whole sentence of vocabulary:

```python
text = model.transcribe(pcm, "ro", prompt="gave.ro, Brichetă Zippo, Antonia, Addenbrooke")
```

Keep it to rare words / domain nouns — it helps proper names a little and can hurt if you stuff
it with words that are not in the audio.

### Streaming (live audio)

For a call or a microphone: push audio in small chunks (20–100 ms), get partial hypotheses and an
end-of-turn signal while the speaker is still talking.

```python
from tinyasr import chunks

with model.stream("ro") as s:                 # context: prompt="..." also accepted
    for chunk in chunks(pcm, 100):            # or chunks straight from your microphone
        for event in s.push(chunk):
            if event["type"] == "partial":    # not final: re-decodes the open sentence
                print("open:", " ".join(w["text"] for w in event["open"]))
            elif event["type"] == "commit":   # final words, append them
                committed += event["words"]
            elif event["type"] == "eou":      # end-of-turn head at a pause
                if event["p"] > 0.5:
                    print("speaker finished")
    for event in s.finish():                  # end of audio: everything final
        ...
```

Event shapes (from `include/tinyasr.h`):

| event | fields | meaning |
|---|---|---|
| `commit` | `words: [...]` | final words, after all earlier ones |
| `partial` | `open: [...]`, `tail: [...]` | not final yet: `open` from the full-context re-decode, `tail` from the streaming pass after it |
| `replace` | `words: [...]` | at `finish` with tinypar: replaces all committed words (paragraph formatting) |
| `eou` | `at: s`, `p: 0..1` | end-of-turn head at a pause; `p > 0.5` = the speaker has finished |

With a real microphone (needs `pip install sounddevice`; Windows wheels bundle PortAudio, on
macOS/Linux you may need `brew install portaudio` / `apt install libportaudio2`):

```python
import queue, numpy as np, sounddevice as sd

q = queue.Queue()
with sd.RawInputStream(samplerate=16000, channels=1, dtype="float32",
                       callback=lambda data, n, t, s: q.put(np.frombuffer(data, np.float32).copy())):
    with model.stream("ro") as s:
        while True:
            for event in s.push(q.get()):
                ...   # same events as above
```

`stream(low_cpu=True)` saves CPU on weak devices (fewer re-decodes); on a laptop or server leave
it off. Streaming text is always greedy; `commit`ed words come from the full-context pass.

### One model object, many calls

A `TinyAsr` is read-only after loading and safe to share across threads; each `transcribe()` /
`stream()` creates its own recogniser. Keep one instance per model for the life of the process
(loading takes ~90 ms):

```python
models = {}                     # language -> TinyAsr

def get(lang):
    if lang not in models:
        models[lang] = TinyAsr.for_lang(lang, threads=4, beam=4)
    return models[lang]
```

Options: `threads=4` (more threads = faster, with diminishing returns on a 16-core x86 server:
1→13×, 2→20×, 4→26×, 8→34×, 16→35× realtime on a 9.8 s Romanian sentence), `beam=4` (1 = greedy,
fastest; 4 = default; 8 costs ~25% more time for ~nothing in accuracy), `para=None` to switch
paragraphing off.

## Models and languages

One model covers a small group of languages and **one language per recognition** — tinyasr never
guess a language, you name it:

| model file | languages (`langs`) | size (gz) | what it's for |
|---|---|---|---|
| `ro-sq.tzf` | `ro`, `sq` | 35.1 MB | Romanian + Albanian — **loaded by default for `--lang ro`** |
| `en-ru-uk.tzf` | `en`, `ru`, `uk` | 31.9 MB | English + Russian + Ukrainian — **default for `--lang en`** |
| `en-es-it-pt.tzf` | `en`, `es`, `it`, `pt` | 30.7 MB | English + Spanish + Italian + Portuguese |
| `en-fa.tzf` | `en`, `fa` | 28.7 MB | English + Persian |
| `en-km.tzf` | `en`, `km` | 28.7 MB | English + Khmer |
| `fr-de.tzf` | `fr`, `de` | 30.8 MB | French + German |
| `pl-cs-sk.tzf` | `pl`, `cs`, `sk` | 30.3 MB | Polish + Czech + Slovak |
| `nl-sv-no-da-is-af.tzf` | `nl`, `sv`, `no`, `da`, `is`, `af` | 36.5 MB | Dutch + Nordics + Afrikaans |
| `bg-sr-hr-bs-sl-mk.tzf` | `bg`, `sr`, `hr`, `bs`, `sl`, `mk` | 35.1 MB | Bulgarian + South Slavic |
| `hu-fi-et.tzf` | `hu`, `fi`, `et` | 36.0 MB | Hungarian + Finnish + Estonian |

38 model files in total (75 languages) at
`https://github.com/dkaraush/tinyasr/tree/main/models`. To add one:

```bash
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/fr-de.tzf.gz | gzip -d > models/fr-de.tzf
.venv/bin/python transcribe.py clip.wav --model models/fr-de.tzf --lang fr
# or name it in the LANG_MODELS dict in tinyasr.py so --lang fr finds it
```

```bat
rem Windows (no curl/gzip needed: setup.py has the downloader)
.venv\Scripts\python.exe -c "import setup; from pathlib import Path; setup.download_gz('https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/fr-de.tzf.gz', Path('models/fr-de.tzf'))"
.venv\Scripts\python.exe transcribe.py clip.wav --model models\fr-de.tzf --lang fr
```

`TinyAsr(path).langs` always tells you the exact codes in a model file (`['en', 'ru', 'uk']`), and
passing a language the model does not have raises `ValueError: model ro-sq does not have 'en'; it
has: ro, sq`.

## Audio: 16 kHz mono float32

* Anything else must be resampled first. `load_audio()` does it with a proper **windowed-sinc**
  filter (`resample_16k`), and `transcribe.py` uses that. Don't replace it with `np.interp` or
  simple decimation: on 8 kHz telephone audio linear interpolation costs **8 points of WER**
  (18.8% → 10.4% when we measured it on the FLEURS Romanian sentences).
* 8 kHz phone audio is fine once resampled properly: 10.4% WER versus 7.3% on the 16 kHz originals.
* Silence or noise with no speech gives `""` (Silero VAD never starts a piece without speech) — no
  hallucinated sentences, and no `no_speech_prob` / `avg_logprob` to look at.
* Stereo is mixed to mono by `load_audio()`; > 30 s is fine too (bounded memory, pieces are emitted
  as sentences end), but each sentence is decoded with up to 4 s of left context.

## What we measured

Bundled FLEURS samples (real human speech, 6 sentences, 97 words), Apple Silicon Mac, 4 threads,
`beam=4`:

| language | WER | latency | speed |
|---|---|---|---|
| Romanian (`ro-sq`) | **6.2%** (3/48 words) | 148 ms median | ~55–66× realtime |
| English (`en-ru-uk`) | **10.2%** (5/49 words) | 56 ms median | ~118–178× realtime |

On the x86 server (`ai`, 8-core, 4 threads) the same Romanian sentences: 7.3% WER at 16 kHz,
10.4% on 8 kHz phone audio, ~250–330 ms per 7–10 s utterance; model load 0.25 s; ~100–130 MB RAM.
Six sentences is a smoke test — the full per-language FLEURS / Common Voice table is in the
[tinyasr README](https://github.com/dkaraush/tinyasr#models).

## The C API under the wrapper

`tinyasr.py` binds these (see `include/tinyasr.h` in the tinyasr repo):

| Python | C function | notes |
|---|---|---|
| `TinyAsr(model, vad, para, threads, beam)` | `tinyasr_load_file`, `tinyasr_set_para_file`, `tinyasr_set_threads` | checks the file; one language per session |
| `model.langs` | `tinyasr_lang_count`, `tinyasr_lang` | codes the model file names |
| `model.transcribe[_words](pcm, lang, prompt)` | `tinyasr_file_new/push/finish/next/free`, `tinyasr_file_set_context` | full-context pass, best accuracy |
| `model.stream(lang, prompt, low_cpu)` | `tinyasr_session_new/free`, `tinyasr_session_push/finish`, `tinyasr_session_set_context` | live, greedy streaming + re-decodes |

`lib/libtinyasr.dylib` (macOS) / `lib/libtinyasr.so` (Linux) / `lib/tinyasr.dll` (Windows) is
built by `setup.sh` or `setup.py` from the pinned commit `c2e03f26` with
`cargo rustc --lib --release --features c-api --crate-type cdylib` (the crate has zero
dependencies, so the build needs no network beyond the git checkout). Cargo names a Windows cdylib
`tinyasr.dll`, without the `lib` prefix that Unix targets add. `TINYASR_LIB` overrides the library
path on every platform.

## Limits and gotchas

* **CPU only** — that is the point; no CUDA and no torch anywhere.
* **No confidence scores.** There is no `no_speech_prob` / `avg_logprob`; the VAD is the gate.
* **One language per call.** `ro` and `sq` share `ro-sq.tzf`; `en` lives in `en-ru-uk.tzf` (and in
  `en-es-it-pt`, `en-fa`, `en-km`). Load both models if you need both languages.
* **Accuracy is corpus-dependent.** Proper nouns and numbers are where it misses
  (`Addenbrooke` → `Edenbrook`, `100%`, `Sankt Petersburg` → `Sampentersburg`); `en_01` lost two
  words. Whisper large-v3-turbo is stronger on hard audio but 300× bigger, ~4× slower on CPU and
  needs a GPU to shine.
* **Library version check**: the wrapper refuses a `libtinyasr` whose C API version is not 10
  (`tinyasr_version()`); bump `VERSION` in `tinyasr.py` when you upgrade the commit in
  `setup.sh` / `setup.py`.
* **Streaming `open` words change as more audio arrives** — only `commit` words are final. The
  `partial` text of a chunk is a snapshot of the open sentence, not an append.

## Troubleshooting

| symptom | cause / fix |
|---|---|
| `OSError: ... libtinyasr` / `[WinError 126] ... tinyasr.dll` | run `./setup.sh` / `setup.bat` (or point `TINYASR_LIB` at an existing build) |
| `no model in ... has language 'ro'` | setup did not finish downloading the models; check `models/` |
| garbage / wrong-language text | audio is not 16 kHz mono (e.g. 8 kHz passed straight in): use `load_audio()` |
| `ValueError: model ro-sq does not have 'en'` | use `TinyAsr.for_lang("en")` / `--lang en` (loads `en-ru-uk.tzf`) |
| empty string | no speech found by the VAD — silence, or the wrong channel of a stereo file |
| `./setup.sh` fails at cargo / `cargo` not found / `link.exe` missing on Windows | install Rust (rustup.rs); edition-2024 needs rustc ≥ 1.85; on Windows add the Visual Studio Build Tools "Desktop development with C++" component |
| `setup.ps1 cannot be loaded because running scripts is disabled` | run `setup.bat` instead (it runs `setup.py` directly and bypasses the execution policy) |
| `'python' is not recognized` or `py` opens the Microsoft Store | install Python 3.10+ from python.org with "Add python.exe to PATH" ticked, then reopen the terminal |
| `soundfile` missing / mp3 rejected | `pip install soundfile`, or have `ffmpeg` on PATH (used as fallback) |

## Credits and licence

* tinyasr — © dkaraush, [Apache-2.0](https://github.com/dkaraush/tinyasr/blob/main/LICENSE);
  models trained on [YODAS v3](https://huggingface.co/datasets/espnet/yodas3) (ESPnet, CC BY 3.0);
  VAD by [Silero](https://github.com/snakers4/silero-vad) (MIT). HF mirror: `TelegramMessenger/TinyASR`.
* Benchmark samples are from Google [FLEURS](https://huggingface.co/datasets/google/fleurs)
  (`ro_ro`, `en_us` test splits, CC-BY 4.0).
