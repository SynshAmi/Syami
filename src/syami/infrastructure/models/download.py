"""Downloading a pinned file (D-129): resumable, retried, verified before it counts.

- **HTTPS only** (plain HTTP is accepted for localhost, which the tests use).
- **Resume:** bytes already received stay in `<file>.part`; the next attempt (a retry, or the next run after an
  interruption) asks the server for the rest with a Range request, and starts over cleanly if the server ignores it.
- **Retries:** a dropped connection or a timeout is tried again with a growing pause, and the progress line says so;
  the last failure names the server that failed (the redirect target, e.g. a CDN, when there was one) and says that
  running the install again continues where it stopped.
- **Verified:** the file is renamed into place only when its size (when known) and SHA-256 match the pinned values;
  a mismatch deletes the partial file, so a bad download is never kept or resumed.
- **Cancelled:** `cancel` stops at the next chunk and keeps the partial file for a later resume.

Nothing here decides what to download: the catalog pins every file (`application/models/catalog.json`).
"""
from __future__ import annotations

from collections.abc import Callable
import hashlib
import http.client
from pathlib import Path
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

Progress = Callable[[int, int, str], None]  # bytes done, bytes total (0: unknown), file name
CHUNK = 1 << 20
USER_AGENT = "Syami-model-installer"


class DownloadError(Exception):
    """A download that did not finish or did not verify; the message is shown to the user."""


class DownloadCancelled(DownloadError):
    pass


def _allowed(url: str) -> bool:
    parts = urlparse(url)
    return parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1"))


class _Redirects(HTTPRedirectHandler):
    """Remembers where the server sent us, so a failure names the host that actually failed (D-134)."""
    host: str | None = None

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.host = urlparse(newurl).hostname
        return super().redirect_request(req, fp, code, msg, headers, newurl)  # keeps the Range header


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(CHUNK):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, destination: Path, *, sha256: str, size: int | None = None, progress: Progress | None = None,
             cancel: threading.Event | None = None, attempts: int = 4, timeout: float = 30.0,
             sleep: Callable[[float], None] = time.sleep) -> Path:
    """`url` into `destination`, verified against `sha256` (and `size` when known). Returns `destination`."""
    if not _allowed(url):
        raise DownloadError("Syami downloads only over HTTPS.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    part = destination.with_name(destination.name + ".part")
    for attempt in range(attempts):
        have = part.stat().st_size if part.exists() else 0
        if size is not None and have > size:
            part.unlink()
            have = 0
        if size is not None and have == size:
            break  # complete from an earlier run: verify below
        headers = {"User-Agent": USER_AGENT}
        if have:
            headers["Range"] = f"bytes={have}-"
        redirects = _Redirects()
        try:
            with build_opener(redirects).open(Request(url, headers=headers), timeout=timeout) as response:
                if have and response.status != 206:  # the server ignored the range: start over
                    have = 0
                length = response.headers.get("Content-Length")
                total = size or ((have + int(length)) if length and length.isdigit() else 0)
                with open(part, "ab" if have else "wb") as handle:
                    while True:
                        if cancel is not None and cancel.is_set():
                            raise DownloadCancelled(f"Stopped. Running the install again continues the download of "
                                                    f"{destination.name}.")
                        block = response.read(CHUNK)
                        if not block:
                            break
                        handle.write(block)
                        have += len(block)
                        if progress is not None:
                            progress(have, total, destination.name)
            if size is None or have >= size:
                break
            raise ConnectionError("the connection closed early")
        except DownloadCancelled:
            raise
        except HTTPError as error:
            if error.code == 416 and size is not None and have >= size:
                break  # nothing more to send: already complete
            if error.code in (401, 403, 404, 410):
                raise DownloadError(f"The download source answered {error.code} for {destination.name}; it may have "
                                    "moved. Nothing was installed.") from error
            failure: Exception = error
        except (URLError, OSError, http.client.HTTPException, TimeoutError, ConnectionError) as error:
            failure = error
        else:
            continue
        host = redirects.host or urlparse(url).hostname
        if attempt == attempts - 1:
            raise DownloadError(f"The download of {destination.name} from {host} failed {attempts} times "
                                f"({type(failure).__name__}). Check the network and run the install again: it "
                                "continues where it stopped.") from failure
        if progress is not None:
            progress(have, size or 0, f"{destination.name}: trouble reaching {host}, trying again "
                                      f"({attempt + 2} of {attempts})")
        sleep(min(30.0, 2.0 ** attempt))
    if not part.exists():
        raise DownloadError(f"Nothing was received for {destination.name}.")
    if size is not None and part.stat().st_size != size:
        raise DownloadError(f"{destination.name} is incomplete; run the install again to continue.")
    if sha256_of(part) != sha256.lower():
        part.unlink()
        raise DownloadError(f"{destination.name} did not match its published checksum, so it was deleted. Run the "
                            "install again; if it happens again, the source may have changed.")
    part.replace(destination)
    return destination
