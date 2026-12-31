"""The recording: LibriVox, read by Mark F. Smith, 2006, public domain."""
import hashlib
import urllib.request
from pathlib import Path

URL = "https://archive.org/download/reluctant_dragon_librivox/the_reluctant_dragon_grahame.mp3"
MD5 = "b420c9203b6d25c69ac7bfe30eada13e"
HERE = Path(__file__).resolve().parent


def recording() -> Path:
    """The file, downloaded once and checked."""
    path = HERE.parent / "build" / "recording.mp3"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        request = urllib.request.Request(URL, headers={"User-Agent": "sample-books-fetch/1"})
        with urllib.request.urlopen(request, timeout=300) as response:
            path.write_bytes(response.read())
    if hashlib.md5(path.read_bytes()).hexdigest() != MD5:
        path.unlink()
        raise SystemExit("the recording is not the one the words were timed from")
    return path
