"""Downloading a pinned file (D-129): resumable, retried, verified before it counts.

- **HTTPS only** (plain HTTP is accepted for localhost, which the tests use), with certificates checked against the
  `certifi` bundle, never Python's default Windows trust (D-076): that one lacks roots Windows hasn't fetched yet.
- **Resume:** bytes already received stay in `<file>.part`; the next attempt (a retry, or the next run after an
  interruption) asks the server for the rest with a Range request, and starts over cleanly if the server ignores it.
- **Retries:** a dropped connection or a timeout is tried again with a growing pause, and the progress line says so;
  the last failure names the server that failed (the redirect target, e.g. a CDN, when there was one) and says that
  running the install again continues where it stopped. What went wrong is said in words and logged with its technical
  name (`failure_reason`): "URLError" alone says nothing. Neither holds a local path.
- **Kept:** a finished, verified download whose import was stopped is used by the next run.
- **Verified:** the file is renamed into place only when its size (when known) and SHA-256 match the pinned values;
  a mismatch deletes the partial file, so a bad download is never kept or resumed.
- **Cancelled:** `cancel` stops at the next chunk and keeps the partial file for a later resume.

Nothing here decides what to download: the catalog pins every file (`application/models/catalog.json`).
"""
from __future__ import annotations

from collections.abc import Callable
import errno
from functools import lru_cache
import hashlib
import http.client
import logging
from pathlib import Path
import socket
import ssl
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

logger = logging.getLogger(__name__)

Progress = Callable[[int, int, str], None]  # bytes done, bytes total (0: unknown), file name
CHUNK = 1 << 20
USER_AGENT = "Syami-model-installer"


class DownloadError(Exception):
    """A download that did not finish or did not verify; the message is shown to the user."""


class DownloadCancelled(DownloadError):
    pass


def allowed_url(url: str) -> bool:
    parts = urlparse(url)
    return parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1"))


class _Redirects(HTTPRedirectHandler):
    """Remembers where the server sent us, so a failure names the host that actually failed (D-134)."""
    host: str | None = None

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.host = urlparse(newurl).hostname
        return super().redirect_request(req, fp, code, msg, headers, newurl)  # keeps the Range header


@lru_cache(maxsize=1)
def _trust() -> ssl.SSLContext:
    import certifi

    return ssl.create_default_context(cafile=certifi.where())


def failure_reason(error: BaseException) -> str:
    """Why a request failed, in words, then its technical name. Never a local path."""
    if isinstance(error, HTTPError):
        return f"the server answered {error.code}"
    cause = error.reason if isinstance(error, URLError) else error
    if not isinstance(cause, BaseException):
        return f"{cause} [{type(error).__name__}]"
    number = getattr(cause, "winerror", None) or getattr(cause, "errno", None)
    technical = f"[{type(cause).__name__}{f' {number}' if number else ''}]"
    if isinstance(cause, ssl.SSLCertVerificationError):
        why = (f"the server's security certificate couldn't be verified: {getattr(cause, 'verify_message', '') or 'no reason given'}. A wrong date on this "
               "computer, or security software or a network that inspects secure connections, can cause this")
    elif isinstance(cause, ssl.SSLError):
        why = f"a secure connection couldn't be made: {getattr(cause, 'reason', '') or 'no reason given'}"
    elif isinstance(cause, socket.gaierror):
        why = "the server's name couldn't be looked up (no internet connection, or a DNS problem)"
    elif isinstance(cause, TimeoutError) or number in (errno.ETIMEDOUT, 10060):
        why = "the server didn't answer in time"
    elif isinstance(cause, ConnectionRefusedError):
        why = "the connection was refused"
    elif isinstance(cause, PermissionError):
        why = "this computer blocked the connection (a firewall or security software)"
    elif isinstance(cause, (ConnectionError, http.client.HTTPException)):
        why = "the connection was cut off"
    elif number in (errno.ENETUNREACH, errno.EHOSTUNREACH, 10051, 10065):
        why = "the network couldn't be reached"
    else:
        why = "the connection failed"
    return f"{why} {technical}"


def fetch_small(url: str, limit: int = 65_536, timeout: float = 5.0) -> bytes:
    """A small published file, in one attempt. It sends nothing but the request itself."""
    if not allowed_url(url):
        raise DownloadError("Syami downloads only over HTTPS.")
    try:
        with build_opener(HTTPSHandler(context=_trust())).open(Request(url, headers={"User-Agent": "Syami"}),
                                                               timeout=timeout) as response:
            if not allowed_url(response.geturl()):
                raise DownloadError("the answer did not come over HTTPS")
            data = response.read(limit + 1)
    except (OSError, http.client.HTTPException) as error:
        raise DownloadError(failure_reason(error)) from error
    if len(data) > limit:
        raise DownloadError("the answer is too large")
    return data


def _saved(action: Callable, name: str):
    """A local write. A full disk or a locked file is not a network problem: said as it is, and not retried."""
    try:
        return action()
    except OSError as error:
        full = error.errno == errno.ENOSPC or getattr(error, "winerror", None) in (39, 112)
        raise DownloadError(f"{name} couldn't be saved: " + ("the disk is full." if full else
                            f"Windows refused the write [{type(error).__name__} {error.errno}].")
                            + " Run the install again to continue.") from error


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
    if not allowed_url(url):
        raise DownloadError("Syami downloads only over HTTPS.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file():  # finished by an earlier run whose import was stopped
        if (size is None or destination.stat().st_size == size) and sha256_of(destination) == sha256.lower():
            return destination
        destination.unlink()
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
            with build_opener(redirects, HTTPSHandler(context=_trust())).open(Request(url, headers=headers), timeout=timeout) as response:
                if have and response.status != 206:  # the server ignored the range: start over
                    have = 0
                length = response.headers.get("Content-Length")
                total = size or ((have + int(length)) if length and length.isdigit() else 0)
                with _saved(lambda: open(part, "ab" if have else "wb"), destination.name) as handle:
                    while True:
                        if cancel is not None and cancel.is_set():
                            raise DownloadCancelled(f"Stopped. Running the install again continues the download of "
                                                    f"{destination.name}.")
                        block = response.read(CHUNK)
                        if not block:
                            break
                        _saved(lambda: handle.write(block), destination.name)
                        have += len(block)
                        if progress is not None:
                            progress(have, total, destination.name)
            if size is None or have >= size:
                break
            raise ConnectionError("the connection closed early")
        except DownloadError:  # stopped, or this computer couldn't save it
            raise
        except HTTPError as error:
            if error.code == 416 and have:  # nothing after what we have: complete, or not a piece of this file
                if size is None:
                    break  # the checksum below decides
                part.unlink()
            if error.code in (401, 403, 404, 410):
                raise DownloadError(f"The download source answered {error.code} for {destination.name}; it may have "
                                    "moved. Nothing was installed.") from error
            failure: Exception = error
        except (URLError, OSError, http.client.HTTPException, TimeoutError, ConnectionError) as error:
            failure = error
        else:
            continue
        host = redirects.host or urlparse(url).hostname
        why = failure_reason(failure)
        logger.warning("Download of %s from %s failed (%d of %d): %s", destination.name, host, attempt + 1, attempts, why)
        if attempt == attempts - 1:
            raise DownloadError(f"The download of {destination.name} from {host} failed {attempts} times: "
                                f"{why}. Check the network and run the install again: it "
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
