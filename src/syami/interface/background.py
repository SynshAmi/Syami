"""Finishing the indexing after Syami was closed: one hidden process, started only by the user's yes, which ends by
itself.

It is not a service. Nothing starts it at sign-in and nothing keeps it running: it is the same session as a window
(`SessionCoordinator`), without the window. It becomes the index's one owner through `index.lock` as soon as the
closing window lets go, so two processes never index at once. A window opened meanwhile searches as usual and shows the
progress, as beside any other Syami window.

The computer may sleep: the process stops and goes on with it. If the computer is shut down or the process is ended,
the next start of Syami recovers what was interrupted, as after any other end (application/recovery.py).
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
import subprocess
import sys
import threading

logger = logging.getLogger(__name__)

MODULE = "syami.interface.background"
WAIT_FOR_WINDOW = 90.0  # seconds for the closing window to stop at a safe point and free the index
_READY = b"ready"
_DETACHED_PROCESS, _BELOW_NORMAL, _NEW_GROUP = 0x00000008, 0x00004000, 0x00000200


def continue_in_background(timeout: float = 30.0) -> bool:
    """Start the process that finishes the indexing, for this data folder. True once it runs and waits for the index:
    only then may the window close."""
    from syami.infrastructure.runtime.paths import resolve_home

    hidden = Path(sys.executable).with_name("pythonw.exe")  # no console window, now or later
    try:
        # -P and the data folder: the folder Syami was started in is neither searched for code nor kept in use
        process = subprocess.Popen([str(hidden if hidden.is_file() else sys.executable), "-P", "-m", MODULE],
                                   cwd=resolve_home(), env=os.environ | {"SYAMI_HOME": str(resolve_home())},
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   creationflags=_DETACHED_PROCESS | _BELOW_NORMAL | _NEW_GROUP)
    except OSError as error:
        logger.warning("Background indexing could not start (%s).", type(error).__name__)
        return False
    answer: list[bytes] = []
    assert process.stdout is not None
    reader = threading.Thread(target=lambda: answer.append(process.stdout.read(len(_READY))), daemon=True)  # type: ignore[union-attr]
    reader.start()
    reader.join(timeout)
    if answer == [_READY]:
        return True
    logger.warning("Background indexing did not start.")
    process.kill()
    return False


def main() -> int:
    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.interface.cli import _quiet_libraries

    _quiet_libraries()
    configure_logging()
    session = SessionCoordinator()
    os.write(1, _READY)
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)  # the window that waited for this may be gone from now on
    try:
        done = session.finish_indexing(WAIT_FOR_WINDOW)
    except Exception as error:  # nobody is there to see it; the next start continues
        logger.error("Background indexing failed (%s).", type(error).__name__)
        return 1
    logger.info("Background indexing ended." if done else "Another Syami process indexes; nothing to do here.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
