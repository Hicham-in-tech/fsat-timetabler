"""Excel rendering with openpyxl: styles, merged cells, landscape one-page print setup."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.cell import Cell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.domain.time_grid import DAY_TO_ABBR, overlaps
from app.exporters.document import Context, Page

FILLS = {"CM": "D9F2D9", "TD": "E7E7E7", "TP": "F5E6C8", "EXT": "BFBFBF"}
THIN = Side(style="thin", color="808080")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
INVALID_SHEET_CHARS = str.maketrans({c: "-" for c in "[]:*?/\\"})


def _cell(ws: Worksheet, row: int, column: int, value: str, *, bold: bool = False,
          fill: str | None = None, color: str = "000000", size: int = 10) -> Cell:
    cell = ws.cell(row, column, value)
    cell.font = Font(name="Calibri", bold=bold, color=color, size=size)
    cell.alignment = CENTER
    cell.border = BORDER
    if fill:
        cell.fill = PatternFill("solid", fgColor=fill)
    return cell


def _page_setup(ws: Worksheet, draft: bool) -> None:
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = 0.3
    if draft:
        ws.oddHeader.center.text = "BROUILLON"
        ws.oddHeader.center.size = 28
        ws.oddHeader.center.color = "BFBFBF"


def _render(ws: Worksheet, page: Page, ctx: Context) -> None:
    width = max(len(page.columns) + 1, len(page.headers), 4)
    _cell(ws, 1, 1, page.corner, bold=True, size=16)
    ws.merge_cells(start_row=1, start_column=1, end_row=2, end_column=1)
    _cell(ws, 1, 2, "\n".join(ctx.header_lines), bold=True)
    ws.merge_cells(start_row=1, start_column=2, end_row=2, end_column=width - 1)
    _cell(ws, 1, width, "\n".join(page.right), bold=True)
    ws.merge_cells(start_row=1, start_column=width, end_row=2, end_column=width)
    ws.row_dimensions[1].height = ws.row_dimensions[2].height = 28
    title = page.title + (" — BROUILLON" if ctx.draft else "")
    _cell(ws, 3, 1, title, bold=True, size=14, color="B91C1C" if ctx.draft else "000000")
    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=width)

    row = 4
    if page.columns:
        _cell(ws, row, 1, "Jour", bold=True, fill="D9D9D9")
        for j, (label, midday) in enumerate(page.columns, 2):
            _cell(ws, row, j, label, bold=True, fill="DC2626" if midday else "D9D9D9",
                  color="FFFFFF" if midday else "000000")
        ws.column_dimensions["A"].width = 14
        for j in range(2, len(page.columns) + 2):
            ws.column_dimensions[get_column_letter(j)].width = 28
        for day, blocks in page.rows:
            row += 1
            _cell(ws, row, 1, day, bold=True, fill="F2F2F2")
            for j in range(2, len(page.columns) + 2):
                _cell(ws, row, j, "")
            lines = 3
            for block in blocks:
                text = "\n—\n".join("\n".join([e.title, *e.lines]) for e in block.entries)
                lines = max(lines, sum(1 + len(e.lines) for e in block.entries) + len(block.entries) - 1)
                _cell(ws, row, block.column + 2, text, fill=FILLS.get(block.entries[0].kind, "FFFFFF"), size=9)
                for extra in range(1, block.span):
                    _cell(ws, row, block.column + 2 + extra, "")
                if block.span > 1:
                    ws.merge_cells(start_row=row, start_column=block.column + 2,
                                   end_row=row, end_column=block.column + 1 + block.span)
            ws.row_dimensions[row].height = min(409, 14 * lines + 6)
    else:
        for j, label in enumerate(page.headers, 1):
            _cell(ws, row, j, label, bold=True, fill="D9D9D9")
        for values in page.table:
            row += 1
            for j, value in enumerate(values, 1):
                _cell(ws, row, j, value).alignment = Alignment(vertical="top", wrap_text=True)
        for j, w in enumerate([12, 30, 14, 90][: max(len(page.headers), 1)], 1):
            ws.column_dimensions[get_column_letter(j)].width = w
    if page.footer:
        ws.cell(row + 2, 1, page.footer).font = Font(italic=True, size=9)
    _page_setup(ws, ctx.draft)


def workbook_bytes(pages: list[Page], ctx: Context) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for page in pages:
        _render(wb.create_sheet(page.name.translate(INVALID_SHEET_CHARS)[:31]), page, ctx)
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# --------------------------------------------------------------------------- pole table
def pole_table_bytes(ctx: Context) -> bytes:
    """Same structure as the pole dashboard: morning/afternoon blocks of rooms x 2-hour sub-slots."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Global"
    rooms = sorted((r for r in ctx.problem.rooms.values() if r.active and r.bookable),
                   key=lambda r: (r.type_code != "AMPHI", r.code))
    row = 1
    for half, slots in (("Matin", [(480, 600), (600, 720), (720, 840)]), ("Après-midi", [(840, 960), (960, 1080)])):
        _cell(ws, row, 1, half, bold=True, fill="D9D9D9")
        _cell(ws, row + 1, 1, "Jour", bold=True, fill="D9D9D9")
        for i, room in enumerate(rooms):
            first = 2 + i * len(slots)
            _cell(ws, row, first, room.name + ("+DS" if room.is_exam_room else ""), bold=True, fill="D9D9D9")
            ws.merge_cells(start_row=row, start_column=first, end_row=row, end_column=first + len(slots) - 1)
            for j, (start, end) in enumerate(slots):
                _cell(ws, row + 1, first + j, f"{start // 60}H-{end // 60}H", bold=True, fill="EDEDED", size=8)
        for offset, day in enumerate(ctx.problem.days, 2):
            _cell(ws, row + offset, 1, DAY_TO_ABBR[day], bold=True)
            for i, room in enumerate(rooms):
                for j, (start, end) in enumerate(slots):
                    owners = [w.label for w in room.external if w.hits(day, start, end)]
                    mine = sorted({
                        ctx.problem.promotions[p].code
                        for sid, pl in ctx.placements.items() if pl.room_id == room.id and pl.day == day
                        and overlaps(start, end, *ctx.problem.interval(sid, pl))
                        for p in ctx.problem.sessions[sid].promotion_ids})
                    value = "/".join([*owners, *mine])
                    _cell(ws, row + offset, 2 + i * len(slots) + j, value,
                          fill="BFBFBF" if owners else "D9F2D9" if mine else None, size=8)
        row += len(ctx.problem.days) + 3
    ws.column_dimensions["A"].width = 12
    for j in range(2, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(j)].width = 9
    ws.freeze_panes = "B1"
    _page_setup(ws, ctx.draft)
    ws.page_setup.fitToHeight = 0
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
