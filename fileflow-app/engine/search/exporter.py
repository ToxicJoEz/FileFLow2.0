from pathlib import Path
from typing import List, Tuple, Union
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

def export_results_to_excel(
    output_path: Union[str, Path],
    results: List[Tuple[Path, str, int, str]],  # Path object instead of str for filename
):
    """
    Export search results into a formatted Excel file.
    Args:
        output_path: path to save the Excel file
        results: list of (full_path, matched_text, page_or_row, matched_keyword)
    """

    wb = Workbook()
    ws = wb.active
    ws.title = "Search Results"

    # === Define Styles ===
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="0070C0")
    thin_border = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"), bottom=Side(style="thin")
    )

    # === Create Header Row ===
    headers = ["File Path", "Match Text", "Page/Row", "Keyword Found"]
    ws.append(headers)

    for col_num, col_name in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_num)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = thin_border

    # === Add Results ===
    for full_path, text, page_row, keyword in results:
        ws.append([str(full_path), text, page_row, keyword])

    # === Apply Formatting to All Cells ===
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=4):
        for cell in row:
            cell.border = thin_border
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    # === Auto-adjust column widths ===
    for col in ws.columns:
        max_length = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            if cell.value:
                try:
                    length = len(str(cell.value))
                    if length > max_length:
                        max_length = length
                except:
                    pass
        adjusted_width = (max_length + 2)
        ws.column_dimensions[col_letter].width = adjusted_width

    # === Save file ===
    wb.save(str(output_path))
