from __future__ import annotations

import math
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.core.parsing import normalize_text, parse_excel_table, try_parse_number
from app.core.registry import ToolMetadata, registry

router = APIRouter(prefix="/api/tools/compare-columns", tags=["compare-columns"])


class CompareColumnsRequest(BaseModel):
    raw_text: str = Field(..., description="Datos pegados desde Excel (2 o más columnas).")
    has_header: bool = False
    ignore_case: bool = True
    ignore_accents: bool = True
    trim_spaces: bool = True
    compare_as_numbers: bool = True
    ignore_empty_cells: bool = False


class CompareRowResult(BaseModel):
    row_number: int
    cells: list[str]
    matches: bool
    status: str  # "COINCIDE" | "DIFIERE" | "VACÍA"
    differing_indices: list[int]
    detail: str


class CompareColumnsSummary(BaseModel):
    total_rows: int
    matched_rows: int
    mismatched_rows: int
    empty_rows: int
    column_count: int


class CompareColumnsResponse(BaseModel):
    headers: list[str]
    rows: list[CompareRowResult]
    summary: CompareColumnsSummary


def compare_columns_data(req: CompareColumnsRequest) -> CompareColumnsResponse:
    table = parse_excel_table(req.raw_text)
    if not table:
        raise HTTPException(status_code=400, detail="No se detectaron datos. Pegá al menos una fila desde Excel.")

    col_count = len(table[0])
    if col_count < 2:
        raise HTTPException(
            status_code=400,
            detail="Se necesitan al menos 2 columnas separadas por tabulación (copiadas desde Excel).",
        )

    if req.has_header:
        headers = [h.strip() or f"Columna {idx + 1}" for idx, h in enumerate(table[0])]
        data_rows = table[1:]
        row_offset = 2
    else:
        headers = [f"Columna {idx + 1}" for idx in range(col_count)]
        data_rows = table
        row_offset = 1

    results: list[CompareRowResult] = []
    matched_count = 0
    mismatched_count = 0
    empty_count = 0

    for idx, cells in enumerate(data_rows):
        row_num = idx + row_offset

        norm_cells = [
            normalize_text(
                c,
                trim=req.trim_spaces,
                ignore_case=req.ignore_case,
                ignore_accents=req.ignore_accents,
                collapse_spaces=req.trim_spaces,
            )
            for c in cells
        ]

        non_empty_indices = [i for i, val in enumerate(norm_cells) if val != ""]

        if not non_empty_indices:
            empty_count += 1
            results.append(
                CompareRowResult(
                    row_number=row_num,
                    cells=cells,
                    matches=True,
                    status="VACÍA",
                    differing_indices=[],
                    detail="Todas las celdas están vacías",
                )
            )
            continue

        indices_to_compare = non_empty_indices if req.ignore_empty_cells else list(range(col_count))

        if len(indices_to_compare) <= 1:
            matched_count += 1
            results.append(
                CompareRowResult(
                    row_number=row_num,
                    cells=cells,
                    matches=True,
                    status="COINCIDE",
                    differing_indices=[],
                    detail="Solo una celda con contenido",
                )
            )
            continue

        # Attempt numeric comparison if enabled and all comparable cells are valid numbers
        parsed_nums: list[float | None] = (
            [try_parse_number(cells[i]) for i in indices_to_compare] if req.compare_as_numbers else []
        )
        use_numeric = req.compare_as_numbers and all(n is not None for n in parsed_nums)

        differing: list[int] = []
        if use_numeric:
            ref_num = parsed_nums[0]
            assert ref_num is not None
            for pos, col_i in enumerate(indices_to_compare[1:], start=1):
                cur_num = parsed_nums[pos]
                assert cur_num is not None
                if not math.isclose(ref_num, cur_num, rel_tol=1e-9, abs_tol=1e-9):
                    differing.append(col_i)
        else:
            ref_val = norm_cells[indices_to_compare[0]]
            for col_i in indices_to_compare[1:]:
                if norm_cells[col_i] != ref_val:
                    differing.append(col_i)

        if not differing:
            matched_count += 1
            results.append(
                CompareRowResult(
                    row_number=row_num,
                    cells=cells,
                    matches=True,
                    status="COINCIDE",
                    differing_indices=[],
                    detail="Todas las celdas coinciden",
                )
            )
        else:
            mismatched_count += 1
            diff_names = ", ".join(headers[i] for i in differing)
            results.append(
                CompareRowResult(
                    row_number=row_num,
                    cells=cells,
                    matches=False,
                    status="DIFIERE",
                    differing_indices=differing,
                    detail=f"Difiere en: {diff_names}",
                )
            )

    return CompareColumnsResponse(
        headers=headers,
        rows=results,
        summary=CompareColumnsSummary(
            total_rows=len(results),
            matched_rows=matched_count,
            mismatched_rows=mismatched_count,
            empty_rows=empty_count,
            column_count=col_count,
        ),
    )


@router.post("/run", response_model=CompareColumnsResponse)
def run_compare_columns(req: CompareColumnsRequest) -> CompareColumnsResponse:
    return compare_columns_data(req)


registry.register(
    ToolMetadata(
        id="compare-columns",
        path="/comparar-columnas",
        name="Comparar Columnas",
        short_description="Compara fila por fila 2 o más columnas pegadas desde Excel.",
        icon="columns",
        category="Excel",
    ),
    router,
)
