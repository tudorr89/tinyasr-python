#!/usr/bin/env python3
"""Word error rate and speed of tinyasr on the bundled samples (FLEURS, real human speech).

    python benchmark.py            # Romanian + English
    python benchmark.py --lang ro  # one language
    python benchmark.py --runs 3

WER is word-level Levenshtein distance after lower-casing and dropping punctuation, divided by
the number of reference words. Six sentences is a smoke test, not a benchmark: for real numbers
see the per-language FLEURS / Common Voice table in the tinyasr README.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

from tinyasr import HERE, TinyAsr, load_audio, utf8_stdio


def norm(text: str) -> str:
    text = text.lower()
    for ch in "„”\"«»?!.,;:()[]{}":
        text = text.replace(ch, " ")
    return re.sub(r"\s+", " ", text).strip()


def word_errors(ref: str, hyp: str) -> tuple[int, int]:
    r, h = norm(ref).split(), norm(hyp).split()
    d = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        prev, d[0] = d[0], i
        for j, hw in enumerate(h, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (rw != hw))
    return d[len(h)], len(r)


def main() -> int:
    utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lang", "-l", help="only this language")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--runs", type=int, default=2, help="decode each sample N times, keep the best")
    args = ap.parse_args()

    samples = json.loads((HERE / "samples" / "transcripts.json").read_text(encoding="utf-8"))
    models: dict[str, TinyAsr] = {}
    totals: dict[str, list[int]] = {}
    times: dict[str, list[float]] = {}

    for s in samples:
        if args.lang and s["lang"] != args.lang:
            continue
        model = models.setdefault(s["lang"], TinyAsr.for_lang(s["lang"], threads=args.threads))
        pcm, seconds = load_audio(HERE / "samples" / s["file"])
        text, best = "", float("inf")
        for _ in range(max(1, args.runs)):
            t0 = time.perf_counter()
            text = model.transcribe(pcm, s["lang"])
            best = min(best, time.perf_counter() - t0)
        errs, n = word_errors(s["text"], text)
        totals.setdefault(s["lang"], [0, 0])
        totals[s["lang"]][0] += errs
        totals[s["lang"]][1] += n
        times.setdefault(s["lang"], []).append(best)
        print(f"{s['file']}  {seconds:5.2f}s  WER {100 * errs / n:5.1f}%  {best * 1000:5.0f} ms  "
              f"({seconds / best:4.1f}x rt)")
        print(f"     ref : {s['text']}")
        print(f"     tiny: {text}")

    print()
    for lang, (errs, n) in totals.items():
        best_ms = 1000 * statistics.median(times[lang])
        print(f"{lang}: WER {100 * errs / n:.1f}% ({errs}/{n} words), median {best_ms:.0f} ms, "
              f"model {models[lang].model_path.name}, threads {args.threads}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
