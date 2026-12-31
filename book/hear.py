"""Writes words.json: [word, start, end] for everything the reader says, and
levels.json: the loudness every 20 ms, to find the pauses between sentences."""
import json
import math

import numpy
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio

from recording import HERE, recording

audio = decode_audio(str(recording()), sampling_rate=16000)
model = WhisperModel("small.en", device="cpu", compute_type="int8")
segments, info = model.transcribe(
    audio, language="en", word_timestamps=True, beam_size=5,
    condition_on_previous_text=False,
    initial_prompt="The Reluctant Dragon, by Kenneth Grahame. Charlotte, the circus-man, the Boy, St. George.")
words = []
for segment in segments:
    words += [[w.word.strip(), round(w.start, 2), round(w.end, 2)] for w in segment.words]
    if len(words) % 500 < 12:
        print(f"{segment.end:.0f} s, {len(words)} words", flush=True)
(HERE / "words.json").write_text(json.dumps(words, ensure_ascii=False, separators=(",", ":")) + "\n")
print(info.duration, "s", len(words), "words", words[:40], words[-60:])

levels = []
for at in range(0, len(audio) - 320, 320):
    loud = float(numpy.mean((audio[at : at + 320] * 32768.0) ** 2))
    levels.append(round(10 * math.log10(loud + 1)))
(HERE / "levels.json").write_text(json.dumps(levels, separators=(",", ":")) + "\n")
