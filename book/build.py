#!/usr/bin/env python3
"""Builds build/the-reluctant-dragon.epub, an EPUB 3 readaloud:

    story.txt    the words, a blank line between paragraphs, *slanted* words
                 between stars, lines of verse after a bar
    words.json   what the reader says and when (hear.py)
    levels.json  the loudness, to end each sentence in its pause (hear.py)
    recording    LibriVox's, made smaller with ffmpeg

    python3 book/build.py [--check]   # --check: only match and report

Standard library only, plus ffmpeg.
"""
import html
import json
import re
import subprocess
import sys
import zipfile
from difflib import SequenceMatcher

from recording import HERE, recording

OUT = HERE.parent / "build" / "the-reluctant-dragon.epub"
TITLE, AUTHOR, READER = "The Reluctant Dragon", "Kenneth Grahame", "Mark F. Smith"
MODIFIED = "2026-12-31T00:00:00Z"

# Where each part starts, by its first words. The book has no chapters; these
# are only for finding your way in the table of contents.
PARTS = [
    ("Long ago—might have been", "The Boy and the Dragon"),
    ("What the Boy had feared", "St. George Arrives"),
    ("“I’ve brought a friend to see you", "The Three of Them Talk"),
    ("Next morning the people began", "The Fight"),
    ("There were great doings", "The Banquet"),
]

# Four words that call people by an old slur, left out of the text and, between
# two pauses, out of the recording: seconds in the original file.
LEFT_OUT = (2730.48, 2732.45)

esc = lambda text: html.escape(text, quote=False)

# --- The words, cut into sentences -------------------------------------------

# A sentence ends at . ! ? and any closing quotes, before a space and a new
# start; never after St. or Mr., and not at "said" ("Hullo!" said the Boy).
END = re.compile(r"(?<!\bSt)(?<!\bMr)(?<!\bMrs)([.!?][”’*]*)\s+(?=[“‘*]*[A-Z’“])")


def sentences(paragraph: str) -> list[str]:
    if paragraph.startswith("|"):
        return [line.lstrip("| ") for line in paragraph.split("\n")]
    parts = END.sub(lambda m: m.group(1) + "\n", paragraph).split("\n")
    # A very short one is hard to hit and hard to see: keep it with the next.
    joined: list[str] = []
    for part in parts:
        if joined and len(joined[-1].split()) < 3:
            joined[-1] += " " + part
        else:
            joined.append(part)
    if len(joined) > 1 and len(joined[-1].split()) < 3:
        last = joined.pop()
        joined[-1] += " " + last
    return joined


def plain(word: str) -> str:
    return re.sub(r"[^a-z0-9]", "", word.lower())


def spoken(text: str) -> list[str]:
    text = re.sub(r"[*]", "", text).replace("St. ", "saint ")
    return [w for w in map(plain, re.split(r"[\s—–-]+", text)) if w]


story = (HERE / "story.txt").read_text().strip().split("\n\n")
parts: list[dict] = []
for paragraph in story:
    bare = paragraph.replace("*", "")
    if len(parts) < len(PARTS) and bare.startswith(PARTS[len(parts)][0]):
        parts.append({"title": PARTS[len(parts)][1], "paragraphs": [], "verse": set()})
    parts[-1]["paragraphs"].append(sentences(paragraph))
    if paragraph.startswith("|"):
        parts[-1]["verse"].add(len(parts[-1]["paragraphs"]) - 1)
assert len(parts) == len(PARTS), [part["title"] for part in parts]
flat = [s for part in parts for p in part["paragraphs"] for s in p]

# --- When each sentence is said ------------------------------------------------

heard = [w for w in json.loads((HERE / "words.json").read_text())
         if not LEFT_OUT[0] <= w[1] < LEFT_OUT[1]]
levels = json.loads((HERE / "levels.json").read_text())
STEP = 0.02
length = len(levels) * STEP

book_words = [(w, i) for i, s in enumerate(flat) for w in spoken(s)]
said = [(p, start, end) for word, start, end in heard for p in spoken(word)]
match = SequenceMatcher(None, [w for w, _ in book_words], [w for w, _, _ in said], autojunk=False)
times: list[tuple[float, float] | None] = [None] * len(book_words)
for a, b, size in match.get_matching_blocks():
    for k in range(size):
        times[a + k] = said[b + k][1:]
matched = sum(t is not None for t in times) / len(times)

# A word heard otherwise ("grey" for "gray") sits between its neighbours.
known = [i for i, t in enumerate(times) if t]
first_word, last_word = known[0], known[-1]
position = 0
for i in range(len(times)):
    if times[i]:
        continue
    before = max((k for k in (i - 1,) if k >= 0 and times[k]), default=None)
    after = next((k for k in range(i + 1, len(times)) if times[k]), None)
    start = times[before][1] if before is not None else times[first_word][0]
    stop = times[after][0] if after is not None else times[last_word][1]
    gap = (after or len(times)) - i
    step = max(0.0, stop - start) / (gap + 1)
    times[i] = (start, start + step)

spans: list[list[float]] = [[length, 0.0] for _ in flat]
for (_, index), (start, stop) in zip(book_words, times):
    spans[index][0] = min(spans[index][0], start)
    spans[index][1] = max(spans[index][1], stop)


def quietest(low: float, high: float) -> float:
    """The middle of the longest quiet stretch between two sentences."""
    a, b = int(max(0, low) / STEP), int(min(length, high) / STEP)
    if b - a < 3:
        return (low + high) / 2
    window = levels[a:b]
    limit = min(window) + 6
    best = run = 0
    middle = (a + b) / 2
    for k, level in enumerate(window + [999]):
        if level <= limit:
            run += 1
            continue
        if run > best:
            best, middle = run, a + k - run / 2
        run = 0
    return middle * STEP


cuts = [max(0.0, spans[0][0] - 0.4)]
for this, after in zip(spans, spans[1:]):
    cut = quietest(min(this[1], after[0]) - 0.3, max(this[1], after[0]) + 0.3)
    cuts.append(max(cut, cuts[-1] + 0.2))
cuts.append(min(length, spans[-1][1] + 0.6))

print(f"{len(book_words)} words, {matched:.1%} heard as written, {len(flat)} sentences, "
      f"story from {cuts[0]:.1f} to {cuts[-1]:.1f} of {length:.1f} s")
# A sentence read far faster or slower than the rest was probably misplaced.
rates = [(len(spoken(s)) / (b - a), i) for i, (s, a, b) in enumerate(zip(flat, cuts, cuts[1:]))]
odd = [(rate, i) for rate, i in rates if len(spoken(flat[i])) > 4 and not 1.4 < rate < 5]
for rate, i in odd:
    print(f"  odd: {rate:.1f} words a second at {cuts[i]:.1f}: {flat[i][:80]}")
misses = [(i, " ".join(w for w, _ in book_words[i : i + 6])) for i in range(len(times) - 6)
          if all(book_words[k][0] for k in range(i, i + 6))
          and all(k not in set(known) for k in range(i, i + 6))]
print("runs of six words not heard:", len(misses), [m[1] for m in misses[:10]])
assert matched > 0.9 and cuts == sorted(cuts), "the text and the reading don't match"
if "--check" in sys.argv:
    sys.exit()

# --- The book --------------------------------------------------------------------

# Only the story: not the recording's own opening and closing words, which are
# about the recording and are said in "About This Book" instead.
opens, closes = cuts[0], cuts[-1]


def at_new(seconds: float) -> float:
    """Where a moment of the original recording is in the book's."""
    gone = min(max(0.0, seconds - LEFT_OUT[0]), LEFT_OUT[1] - LEFT_OUT[0])
    return seconds - opens - gone


cuts = [at_new(cut) for cut in cuts]
audio = OUT.parent / "reading.m4a"
subprocess.run(
    ["ffmpeg", "-v", "error", "-y", "-i", str(recording()), "-filter_complex",
     f"[0:a]atrim={opens:.3f}:{LEFT_OUT[0]},asetpts=PTS-STARTPTS[a];"
     f"[0:a]atrim={LEFT_OUT[1]}:{closes:.3f},asetpts=PTS-STARTPTS[b];[a][b]concat=n=2:v=0:a=1[out]",
     "-map", "[out]", "-map_metadata", "-1", "-map_chapters", "-1", "-ac", "1", "-c:a", "aac", "-b:a", "48k",
     "-movflags", "+faststart", "-fflags", "+bitexact", "-flags:a", "+bitexact",
     "-metadata", f"title={TITLE}", "-metadata", f"artist={READER}", str(audio)], check=True)
made = float(subprocess.run(
    ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(audio)],
    check=True, capture_output=True, text=True).stdout)
print(f"reading: {made:.2f} s, timed to {cuts[-1]:.2f} s")
assert abs(made - cuts[-1]) < 0.3

CSS = """body { font-family: serif; line-height: 1.5; margin: 1em; }
h1 { font-size: 1.7em; line-height: 1.2; text-align: center; margin: 1.5em 0 0.3em; }
h2 { font-size: 1.25em; text-align: center; margin: 1.5em 0 1em; }
.by { text-align: center; font-style: italic; margin: 0 0 2em; }
p { margin: 0 0 0.8em; }
.verse { margin: 1em 0 1em 1.5em; }
.verse span { display: block; }
.small { font-size: 0.85em; }
.cover { margin: 0; text-align: center; }
.cover img { max-width: 100%; max-height: 95vh; }
.-epub-media-overlay-active { background-color: rgba(255, 213, 79, 0.45); }
"""


def page(title: str, body: str, kind: str = "bodymatter", ident: str = "page") -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="en-GB" xml:lang="en-GB">
<head><meta charset="utf-8"/><title>{esc(title)}</title><link rel="stylesheet" type="text/css" href="style.css"/></head>
<body epub:type="{kind}" id="{ident}">
{body}
</body>
</html>
"""


def words(text: str) -> str:
    return re.sub(r"\*([^*]+)\*", r"<em>\1</em>", esc(text))


def clock(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // 3600}:{whole % 3600 // 60:02d}:{seconds - whole // 60 * 60:06.3f}"


files: dict[str, bytes] = {}
items, spine, toc, durations = [], [], [], []
files["cover.xhtml"] = page(TITLE, f'<p class="cover"><img src="cover.jpg" alt="{TITLE}, by {AUTHOR}"/></p>', "cover").encode()
files["about.xhtml"] = page("How to Read This Book", (HERE / "about.html").read_text().strip(), "frontmatter").encode()
files["thanks.xhtml"] = page("About This Book", (HERE / "thanks.html").read_text().strip(), "backmatter").encode()

number = 0
for index, part in enumerate(parts, 1):
    name = f"part{index}"
    body, pars = [], []
    if index == 1:
        body.append(f'<h1>{TITLE}</h1>\n<p class="by">{AUTHOR}</p>')
    else:
        body.append(f"<h2>{esc(part['title'])}</h2>")
    begin = cuts[number]
    for at, paragraph in enumerate(part["paragraphs"]):
        spans_out = []
        for sentence in paragraph:
            spans_out.append(f'<span id="s{number + 1}">{words(sentence)}</span>')
            pars.append(f'<par id="p{number + 1}"><text src="{name}.xhtml#s{number + 1}"/>'
                        f'<audio src="reading.m4a" clipBegin="{cuts[number]:.3f}s" clipEnd="{cuts[number + 1]:.3f}s"/></par>')
            number += 1
        body.append(('<p class="verse">' if at in part["verse"] else "<p>") + " ".join(spans_out) + "</p>")
    files[f"{name}.xhtml"] = page(part["title"], "\n".join(body), ident=f"body{index}").encode()
    files[f"{name}.smil"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<smil xmlns="http://www.w3.org/ns/SMIL" '
        'xmlns:epub="http://www.idpf.org/2007/ops" version="3.0"><body>\n'
        f'<seq id="seq{index}" epub:textref="{name}.xhtml#body{index}">\n'
        + "\n".join(pars) + "\n</seq>\n</body></smil>\n").encode()
    durations.append(cuts[number] - begin)
    items.append(f'<item id="{name}" href="{name}.xhtml" media-type="application/xhtml+xml" media-overlay="{name}-audio"/>'
                 f'<item id="{name}-audio" href="{name}.smil" media-type="application/smil+xml"/>')
    toc.append(f'<li><a href="{name}.xhtml">{esc(part["title"])}</a></li>')
assert number == len(flat)

files["nav.xhtml"] = page("Contents", '<nav epub:type="toc" id="toc"><h2>Contents</h2><ol>\n'
    '<li><a href="about.xhtml">How to Read This Book</a></li>\n' + "\n".join(toc)
    + '\n<li><a href="thanks.xhtml">About This Book</a></li>\n</ol></nav>', "frontmatter").encode()
files["style.css"] = CSS.encode()
files["cover.jpg"] = (HERE / "cover.jpg").read_bytes()
files["reading.m4a"] = audio.read_bytes()
overlay_times = "\n".join(f'<meta property="media:duration" refines="#part{i}-audio">{clock(d)}</meta>' for i, d in enumerate(durations, 1))
description = ("A dragon who would rather write poems than fight, a boy who reads about dragons, and a knight who has "
               "come to slay one. Between them they think of something better. Read aloud by Mark F. Smith.")
files["content.opf"] = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" xml:lang="en-GB" prefix="media: http://www.idpf.org/epub/vocab/overlays/#">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="uid">urn:codex-reader-sample-books:the-reluctant-dragon</dc:identifier>
<dc:title>{TITLE}</dc:title>
<dc:creator id="author">{AUTHOR}</dc:creator>
<meta refines="#author" property="role" scheme="marc:relators">aut</meta>
<meta refines="#author" property="file-as">Grahame, Kenneth</meta>
<dc:contributor id="reader">{READER}</dc:contributor>
<meta refines="#reader" property="role" scheme="marc:relators">nrt</meta>
<dc:language>en-GB</dc:language>
<dc:date>1898</dc:date>
<dc:subject>Children’s stories</dc:subject>
<dc:subject>Dragons</dc:subject>
<dc:description>{description}</dc:description>
<dc:rights>Public domain. Text: Project Gutenberg. Recording: LibriVox.</dc:rights>
<meta property="dcterms:modified">{MODIFIED}</meta>
{overlay_times}
<meta property="media:duration">{clock(sum(durations))}</meta>
<meta property="media:narrator">{READER}</meta>
<meta property="media:active-class">-epub-media-overlay-active</meta>
<meta name="cover" content="cover-image"/>
</metadata>
<manifest>
<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
<item id="style" href="style.css" media-type="text/css"/>
<item id="cover-image" href="cover.jpg" media-type="image/jpeg" properties="cover-image"/>
<item id="reading" href="reading.m4a" media-type="audio/mp4"/>
<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>
<item id="about" href="about.xhtml" media-type="application/xhtml+xml"/>
{chr(10).join(items)}
<item id="thanks" href="thanks.xhtml" media-type="application/xhtml+xml"/>
</manifest>
<spine>
<itemref idref="cover"/>
<itemref idref="about"/>
{chr(10).join(f'<itemref idref="part{i}"/>' for i in range(1, len(parts) + 1))}
<itemref idref="thanks"/>
</spine>
</package>
""".encode()

OUT.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(OUT, "w") as book:
    book.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
    container = ('<?xml version="1.0" encoding="UTF-8"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                 '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>\n')
    for name, data in [("META-INF/container.xml", container.encode())] + [(f"OEBPS/{n}", d) for n, d in files.items()]:
        info = zipfile.ZipInfo(name, date_time=(2026, 12, 31, 0, 0, 0))
        info.compress_type = zipfile.ZIP_STORED if name.endswith((".m4a", ".jpg")) else zipfile.ZIP_DEFLATED
        book.writestr(info, data)
print(OUT.name, OUT.stat().st_size, "bytes")
