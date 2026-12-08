"""Writes the synthetic sample invoices (samples/invoices/*.pdf) with the standard library only.

Run from backend/:  .venv/Scripts/python -m scripts.make_sample_pdfs

Each file is a one-page PDF with plain, readable text, marked SYNTHETIC on its face, with a
fictional supplier. The line `SCENARIO: ...` is what the FAKE extractor looks for (a real
extractor reads the page like a person would). Nothing here is a real invoice, name or price.
"""

from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "samples" / "invoices"

CLEAN = [
    "SYNTHETIC SAMPLE - not a real invoice",
    "Fiktiva Drycker AB   Faktura SYN-1001   2026-06-10",
    "SCENARIO: clean",
    "Lask Cola 24x33cl BRK    4 x 264,00    1056,00",
    "Pant 24x33cl BRK                          96,00",
    "Vodka Fiktiv 40% 6 x 70 cl    2 x 1200,00    2400,00",
    "Mjolk 1,5% 12x1L    3 x 156,00    468,00",
    "Agg FP 12    5 x 38,00    190,00",
    "Fraktavgift                               150,00",
    "Summa ex moms 4360,00   Moms 980,46   Att betala 5340,46",
]
CREDIT = [
    "SYNTHETIC SAMPLE - not a real invoice",
    "Fiktiva Drycker AB   Kreditnota SYN-1002   2026-06-12",
    "SCENARIO: credit note",
    "Kreditering trasig flaska                -100,00",
]
BLANKS = [
    "SYNTHETIC SAMPLE - not a real invoice",
    "Fiktiva Drycker AB",
    "SCENARIO: blanks",
    "Tonic 20 x 20 cl",
    "Sirap Jordgubb    2 x 90,00    180,00",
    "Kaffe bryggt 4 x 1 st    2 x 200,00    400,00",
]


def pdf(lines: list[str]) -> bytes:
    """A minimal valid PDF: one page, Helvetica, one line of text per row."""
    rows = "\n".join(
        f"BT /F1 11 Tf 50 {780 - 18 * i} Td ({line.replace('(', '[').replace(')', ']')}) Tj ET"
        for i, line in enumerate(lines)
    )
    stream = rows.encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, lines in (
        ("clean.pdf", CLEAN),
        ("credit-note.pdf", CREDIT),
        ("blanks.pdf", BLANKS),
    ):
        (OUT / name).write_bytes(pdf(lines))
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
