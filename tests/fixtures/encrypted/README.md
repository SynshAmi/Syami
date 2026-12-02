# Password-protected Office fixtures

Generated for this repository on 2026-12-02 (S7b, D-058): a one-line document, presentation and
workbook made with python-docx, python-pptx and XlsxWriter, then encrypted with msoffcrypto-tool
6.1.0 (MIT) using the password `syami-test`. The same encryption (ECMA-376 agile encryption, an
OLE2 file holding an `EncryptedPackage` stream) is what Office writes for "Encrypt with Password".

msoffcrypto-tool is not a project dependency: it pulls in `cryptography`, which pypdf would then
use to open AES-encrypted PDFs, changing behaviour decided in D-051. The files are committed instead.
No third-party content is included.
