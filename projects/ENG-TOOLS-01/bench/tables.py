"""Compare default ruled-table extraction on controlled case sheets.

Create PDFs in memory, optionally write the synthetic reference pages for
inspection. Do not ingest third-party documents or infer missing ratings.
"""

import io
import json
import sys
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import pdfplumber
from reportlab.pdfgen.canvas import Canvas

VALUES = ["Key", "Condition", "Min", "Typ", "Max", "Unit"]
TABLES = {
    "P1": [
        VALUES,
        ["Vin", "regulated", "9", "12", "15", "V"],
        ["L", "effective", "8", "10", "12", "uH"],
        ["ESR", "effective", "8", "10", "15", "mOhm"],
        ["Ripple", "peak-to-peak", "", "", "30", "mV"],
    ],
    "M1": [
        VALUES,
        ["Rds", "Vgs=10 V, hot", "6", "8", "12", "mOhm"],
        ["tr", "24 V bus", "32", "40", "48", "ns"],
        ["tf", "24 V bus", "48", "60", "72", "ns"],
        ["Tj", "design ceiling", "", "", "110", "degC"],
    ],
    "B1": [
        ["Pad", "Package", "Pin", "AF1", "AF4", "AF7"],
        ["PA9", "UFQFPN48", "30", "TIM1_CH2", "", "USART1_TX"],
        ["PA10", "UFQFPN48", "31", "TIM1_CH3", "", "USART1_RX"],
        ["PB6", "UFQFPN48", "42", "", "I2C1_SCL", "USART1_TX"],
        ["PB7", "UFQFPN48", "43", "", "I2C1_SDA", "USART1_RX"],
        ["PB8", "UFQFPN48", "45", "", "I2C1_SCL", ""],
        ["PB9", "UFQFPN48", "46", "", "I2C1_SDA", ""],
    ],
    "B2": [
        ["Net", "Part", "Pin", "Header", "Pull-up", "Pad"],
        ["UART_TX", "U1", "42", "J1.1", "", "PB6"],
        ["UART_RX", "U1", "43", "J1.2", "", "PB7"],
        ["I2C_SCL", "U1", "45", "J1.3", "R1.2", "PB8"],
        ["I2C_SDA", "U1", "46", "J1.4", "R2.2", "PB9"],
    ],
}


def render():
    stream = io.BytesIO()
    c = Canvas(stream, invariant=1, pagesize=(612, 360))
    x = [35, 118, 248, 298, 388, 478, 577]
    for ruled in (True, False):
        for i, (title, table) in enumerate(TABLES.items(), 1):
            c.setFont("Helvetica-Bold", 15)
            c.drawString(35, 310, f"{title}   /   Synthetic comparison")
            c.setFont("Helvetica", 10)
            c.drawRightString(577, 310, "Grid" if ruled else "No grid")
            for j, row in enumerate(table):
                y = 278 - j * 26
                c.setFont("Helvetica" if j else "Helvetica-Bold", 10)
                for k, cell in enumerate(row):
                    if ruled:
                        c.rect(x[k], y - 26, x[k + 1] - x[k], 26)
                    c.drawString(x[k] + 6, y - 17, cell)
            c.drawCentredString(306, 25, str(i if ruled else i + 4))
            c.showPage()
    c.save()
    return stream.getvalue()


def compare(data):
    records = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page, (title, expected) in zip(
            pdf.pages, list(TABLES.items()) * 2, strict=True
        ):
            got = page.extract_table()
            records.append(
                {
                    "page": page.page_number,
                    "case": title,
                    "table_found": got is not None,
                    "all_cells_including_blanks_match": got == expected,
                }
            )
    return records


if __name__ == "__main__":
    data = render()
    if len(sys.argv) == 2:
        Path(sys.argv[1]).write_bytes(data)
    times = []
    for _ in range(6):
        start = perf_counter_ns()
        records = compare(data)
        times.append(round((perf_counter_ns() - start) / 1e6, 6))
    print(
        json.dumps(
            {
                "pages": records,
                "first_ms": times[0],
                "repeat_ms": times[1:],
                "median_ms": median(times[1:]),
            },
            indent=2,
        )
    )
