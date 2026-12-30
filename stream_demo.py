#!/usr/bin/env python3
"""Live (streaming) tinyasr from a WAV file, the way a microphone would drive it.

    python stream_demo.py samples/ro_02.wav --lang ro

The file is fed to a live session in 100 ms chunks. Between pushes the session re-decodes the
open sentence and reports `partial` words; finished words arrive as `commit`; at a pause the
end-of-turn head reports how sure it is that the speaker has finished (p > 0.5).

For a real microphone, replace the chunk loop with:

    import sounddevice as sd, queue, numpy as np
    q = queue.Queue()
    with sd.RawInputStream(samplerate=16000, channels=1, dtype="float32",
                           callback=lambda data, n, t, s: q.put(np.frombuffer(data, np.float32).copy())):
        with model.stream("ro") as s:
            while q.get() is not None:
                for event in s.push(q.get()): ...
"""

from __future__ import annotations

import argparse
import sys
import time

from tinyasr import TinyAsr, chunks, load_audio, utf8_stdio


def main() -> int:
    utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("audio", help="audio file to play into the session")
    ap.add_argument("--lang", "-l", default="ro")
    ap.add_argument("--model", "-m")
    ap.add_argument("--context", "-c", default="", help="words to prefer")
    ap.add_argument("--chunk-ms", type=int, default=100)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--realtime", action="store_true", help="sleep between chunks like a live call")
    args = ap.parse_args()

    model = TinyAsr(args.model, threads=args.threads) if args.model else TinyAsr.for_lang(args.lang, threads=args.threads)
    pcm, seconds = load_audio(args.audio)
    committed: list[str] = []
    t0 = time.perf_counter()
    print(f"== {args.audio}  ({seconds:.2f} s, {args.chunk_ms} ms chunks, model {model.model_path.stem})")

    with model.stream(args.lang, prompt=args.context) as session:
        last_open = None
        for chunk in chunks(pcm, args.chunk_ms):
            if args.realtime:
                time.sleep(args.chunk_ms / 1000)
            for event in session.push(chunk):
                at = time.perf_counter() - t0
                if event["type"] == "commit":
                    committed += [w["text"] for w in event["words"]]
                    print(f"[{at:5.2f}s] commit  {' '.join(w['text'] for w in event['words'])}")
                    last_open = None
                elif event["type"] == "eou":
                    print(f"[{at:5.2f}s] end-of-turn p={event['p']:.2f}")
                elif event["type"] == "partial":
                    open_text = " ".join(w["text"] for w in event.get("open", []))
                    tail = " ".join(w["text"] for w in event.get("tail", []))
                    shown = f"{open_text}{' … ' + tail if tail else ''}"
                    if shown and shown != last_open:              # one line per change
                        last_open = shown
                        print(f"[{at:5.2f}s] open    {shown}")
        for event in session.finish():
            if event["type"] in ("commit", "replace"):
                committed = [w["text"] for w in event["words"]]
                print(f"[{time.perf_counter() - t0:5.2f}s] {event['type']:<7} {' '.join(committed)}")
            elif event["type"] == "eou":
                print(f"[{time.perf_counter() - t0:5.2f}s] end-of-turn p={event['p']:.2f} (finish)")

    print()
    print("final:", " ".join(committed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
