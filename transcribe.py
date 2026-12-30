#!/usr/bin/env python3
"""Transcribe audio files with tinyasr (Romanian / English / whatever the model has).

    python transcribe.py samples/ro_01.wav --lang ro
    python transcribe.py samples/en_01.wav --lang en --words
    python transcribe.py call.wav --lang ro --context "gave.ro, Brichetă Zippo, Antonia"
    python transcribe.py *.wav --json

Audio can be any format soundfile or ffmpeg reads (wav, mp3, m4a, ogg, flac); it is resampled to
16 kHz mono with a band-limited filter. 16 kHz mono WAV is the fastest path.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from tinyasr import TinyAsr, load_audio, utf8_stdio


def main() -> int:
    utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("audio", nargs="+", help="audio file(s): wav / mp3 / m4a / ogg / flac")
    ap.add_argument("--lang", "-l", default="ro", help="language code to recognise in (default: ro)")
    ap.add_argument("--model", "-m", help="path to a .tzf model (default: the one that has --lang)")
    ap.add_argument("--context", "-c", default="", help="words to prefer (names, shop name, product words)")
    ap.add_argument("--threads", type=int, default=4, help="CPU threads (default 4)")
    ap.add_argument("--beam", type=int, default=4, help="beam width of the full-context pass (default 4)")
    ap.add_argument("--words", action="store_true", help="also print word timings")
    ap.add_argument("--json", action="store_true", help="print one JSON object per file")
    ap.add_argument("--runs", type=int, default=1, help="decode N times and report the best time")
    args = ap.parse_args()

    model = TinyAsr(args.model, threads=args.threads, beam=args.beam) if args.model else TinyAsr.for_lang(args.lang, threads=args.threads, beam=args.beam)
    if args.lang not in model.langs:
        print(f"model {model.model_path.name} has no language {args.lang!r}: it has {', '.join(model.langs)}", file=sys.stderr)
        return 2

    for path in args.audio:
        pcm, seconds = load_audio(path)
        best = float("inf")
        words: list[dict] = []
        for _ in range(max(1, args.runs)):
            t0 = time.perf_counter()
            words = model.transcribe_words(pcm, args.lang, prompt=args.context)
            best = min(best, time.perf_counter() - t0)
        text = "".join(("" if w.get("join") else " ") + w["text"] for w in words).strip()
        if args.json:
            print(json.dumps({"file": str(path), "lang": args.lang, "seconds": round(seconds, 2),
                              "text": text, "ms": round(best * 1000, 1), "words": words}, ensure_ascii=False))
            continue
        print(f"== {path}  ({seconds:.2f} s, model {model.model_path.stem}, lang {args.lang})")
        print(f"   {text or '(no speech)'}")
        if args.words:
            for w in words:
                print(f"     {w['start']:6.2f} – {w['end']:6.2f}  {w['text']}")
        print(f"   decoded in {best * 1000:.0f} ms  ({seconds / best:.1f}x realtime, {args.threads} threads)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
