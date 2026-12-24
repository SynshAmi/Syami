"""Syami Desktop: a window over the same session the command line drives (docs/DESKTOP_PLAN.md).

- `service.py`: tabs, attachments and previews over one `SessionCoordinator`; plain data in and out, no window.
- `present.py`: the coordinator's typed outcomes as plain data for the page.
- `bridge.py`: messages between the page and the service, and their threads.
- `window.py`: the window itself.
- `web/`: the page (HTML, CSS, JavaScript; nothing is loaded from the network).
"""
