"""Writes words.json: [word, start, end] for everything the reader says, and
levels.json: the loudness every 20 ms, to find the pauses between sentences."""
import json
import math
import struct
import subprocess

from faster_whisper import WhisperModel

from recording import HERE, recording

audio = recording()
model = WhisperModel("small.en", device="cpu", compute_type="int8")
segments, info = model.transcribe(
    str(audio), language="en", word_timestamps=True, beam_size=5,
    condition_on_previous_text=False,
    initial_prompt="The Reluctant Dragon, by Kenneth Grahame. Charlotte, the circus-man, the Boy, St. George.")
words = []
for segment in segments:
    words += [[w.word.strip(), round(w.start, 2), round(w.end, 2)] for w in segment.words]
    if len(words) % 500 < 12:
        print(f"{segment.end:.0f} s, {len(words)} words", flush=True)
(HERE / "words.json").write_text(json.dumps(words, ensure_ascii=False, separators=(",", ":")) + "\n")
print(info.duration, "s", len(words), "words", words[:40], words[-60:])

pcm = subprocess.run(
    ["ffmpeg", "-v", "error", "-i", str(audio), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
    check=True, capture_output=True).stdout
levels = []
for at in range(0, len(pcm) - 320, 320):
    chunk = struct.unpack("<160h", pcm[at : at + 320])
    levels.append(round(10 * math.log10(sum(s * s for s in chunk) / 160 + 1)))
(HERE / "levels.json").write_text(json.dumps(levels, separators=(",", ":")) + "\n")
