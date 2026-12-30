"""Fetches Stockfish, the free chess engine, from its official page the first time you play chess."""
import hashlib
import io
import json
import os
import platform
import sys
import tarfile
import urllib.request
import zipfile

from . import config

LATEST = "https://api.github.com/repos/official-stockfish/Stockfish/releases/latest"
FROM = "https://github.com/official-stockfish/Stockfish/releases/download/"


def _choose(names):
    """The file for this computer: today's name first, then the names older releases used."""
    arm = platform.machine().lower() in ("arm64", "aarch64")
    if sys.platform == "win32":
        wanted = (["windows-arm64-universal"] if arm else []) + [
            "windows-x86-64-universal", "windows-x86-64-sse41-popcnt", "windows-x86-64"]
    elif sys.platform == "darwin":
        wanted = ["macos-universal", "macos-m1-apple-silicon" if arm else "macos-x86-64-sse41-popcnt"]
    else:
        wanted = ["linux-arm64-universal"] if arm else [
            "linux-x86-64-universal", "ubuntu-x86-64-sse41-popcnt", "ubuntu-x86-64"]
    for want in wanted:
        for name in names:
            if name.startswith("stockfish-" + want + ".") and name.endswith((".zip", ".tar", ".tar.gz")):
                return name
    return None


def _open(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Glide"}), timeout=30)


def fetch(stopped=lambda: False, tell=print):
    """Download, check and unpack. True when Stockfish is ready to use."""
    with _open(LATEST) as reply:
        files = {f["name"]: f for f in json.load(reply)["assets"]}
    name = _choose(files)
    if not name or not files[name]["browser_download_url"].startswith(FROM):
        raise RuntimeError("There is no Stockfish download for this computer.")
    data, size = bytearray(), files[name]["size"]
    with _open(files[name]["browser_download_url"]) as reply:
        while True:
            piece = reply.read(1 << 20)
            if not piece:
                break
            if stopped():
                return False
            data += piece
            tell(100 * len(data) // max(size, 1))
    proof = files[name].get("digest") or ""
    if len(data) != size or (proof.startswith("sha256:") and hashlib.sha256(data).hexdigest() != proof[7:]):
        raise RuntimeError("The Stockfish download was damaged. Try again.")
    is_engine = lambda n: os.path.basename(n).startswith("stockfish") and (
        n.endswith(".exe") if sys.platform == "win32" else "." not in os.path.basename(n))
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as box:
            inside = max((i for i in box.infolist() if is_engine(i.filename)), key=lambda i: i.file_size)
            engine = box.read(inside)
    else:
        with tarfile.open(fileobj=io.BytesIO(data)) as box:
            inside = max((i for i in box.getmembers() if i.isfile() and is_engine(i.name)), key=lambda i: i.size)
            engine = box.extractfile(inside).read()
    path = config.STOCKFISH_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "wb") as out:
        out.write(engine)
    os.chmod(path + ".new", 0o755)
    os.replace(path + ".new", path)
    return True
