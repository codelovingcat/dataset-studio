"""Excel exports use literal text cells, never formulas or numeric coercion."""
import io
import re

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter


MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def workbook(headers, records=(), *, title="Veri"):
    book = Workbook()
    sheet = book.active
    sheet.title = title
    sheet.freeze_panes = "A2"
    for row_index, values in enumerate((headers, *records), 1):
        for col_index, value in enumerate(values, 1):
            cell = sheet.cell(row_index, col_index)
            value = "" if value is None else str(value)
            if len(value) > 32767 or re.search(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", value):
                raise ValueError(f"Excel satır {row_index}, sütun {headers[col_index - 1]}: hücreye sığmayan veya geçersiz karakter içeriyor. Bu alanı düzeltin veya CSV/JSONL kullanın.")
            cell.value = value
            # openpyxl normally treats strings starting with '=' as formulas.
            # Force the actual XLSX type instead of altering source text.
            cell.data_type = "s"
            cell.number_format = "@"
            if row_index == 1:
                cell.font = Font(bold=True)
    sheet.auto_filter.ref = sheet.dimensions
    for i, name in enumerate(headers, 1):
        sheet.column_dimensions[get_column_letter(i)].width = 45 if name in (
            "question_text", "solution", "text", "prompt", "completion", "learning_outcome"
        ) else min(30, max(16, len(name) + 3))
    buffer = io.BytesIO()
    book.save(buffer)
    book.close()
    return buffer.getvalue()
