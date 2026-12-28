"""Extraction functions run inside the isolated extraction process by tests (isolation.py)."""
import os
import time

from syami.domain.document import ContentUnit, NoIndexableText, ProcessedDocument


def behave(document_id: int, source_path: str) -> ProcessedDocument:
    """Behaviour chosen by the file name: hang, crash, missing, encrypted, or read the text."""
    name = os.path.basename(source_path)
    if name.startswith("hang"):
        time.sleep(600)
    if name.startswith("held"):  # read once the test says so
        while not os.path.exists(source_path + ".go"):
            time.sleep(0.02)
    if name.startswith("crash"):
        os._exit(3)  # the interpreter dies, as a crashing native parser would
    if name.startswith("missing"):
        raise FileNotFoundError(2, "No such file", source_path)
    if name.startswith("locked"):
        raise NoIndexableText("encrypted")
    if name.startswith("unpicklable"):
        raise _Unpicklable(lambda: None)
    if name.startswith("slow"):  # a slow extraction (e.g. OCR), long enough for two to overlap
        time.sleep(0.6)
        return ProcessedDocument(document_id=document_id, source_path=source_path, document_type="text",
                                 title=str(os.getpid()), units=[ContentUnit(text=name, unit_type="line", unit_index=1)])
    with open(source_path, encoding="utf-8") as file:
        text = file.read()
    return ProcessedDocument(document_id=document_id, source_path=source_path, document_type="text",
                             title=name, units=[ContentUnit(text=text, unit_type="line", unit_index=1)])


def pid(document_id: int, source_path: str) -> ProcessedDocument:
    return ProcessedDocument(document_id=document_id, source_path=source_path, document_type="text",
                             title=str(os.getpid()), units=[])


class _Unpicklable(RuntimeError):
    def __init__(self, callback):
        super().__init__("cannot cross a process boundary")
        self.callback = callback
