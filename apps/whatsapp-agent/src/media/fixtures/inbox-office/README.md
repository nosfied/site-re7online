# Synthetic Inbox office fixtures

Generated with headless LibreOffice from authored test-only HTML letters/tables
and a minimal Flat ODF presentation with a text frame. The fixtures have no
external references, private data or macros. The test expands `brief.ppt.gz`
before constructing the actual multipart attachment.

| Fixture | LibreOffice export filter |
| --- | --- |
| letter.doc | MS Word 97 |
| letter.docx | Office Open XML Text |
| letter.pdf | PDF export |
| sheet.xls | MS Excel 97 |
| sheet.xlsx | Calc MS Excel 2007 XML |
| brief.ppt | MS PowerPoint 97 |
| brief.pptx | Impress MS PowerPoint 2007 XML |

These files exercise application-level admission and preparation, with simulated
providers. TXT and CSV byte sequences are declared in the test to make their
UTF-16 and Windows-1252 encoding evidence inspectable.
