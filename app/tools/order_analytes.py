from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.core.parsing import normalize_text, parse_excel_column, parse_excel_table
from app.core.registry import ToolMetadata, registry
from app.tools.match_analytes import _compute_similarity

router = APIRouter(prefix="/api/tools/order-analytes", tags=["order-analytes"])


class OrderAnalytesRequest(BaseModel):
    order_text: str = Field(default="", description="Columna con los analitos en el orden deseado.")
    data_text: str = Field(
        default="",
        description="Tabla pegada desde Excel (primera columna = analito a comparar, resto = valores).",
    )
    has_header: bool = False
    threshold: float = Field(default=85.0, ge=0.0, le=100.0)
    ignore_case: bool = True
    ignore_accents: bool = True
    ignore_punctuation: bool = True
    unique_targets: bool = True
    keep_missing_slots: bool = Field(
        default=True,
        description="Dejar una fila vacía en las posiciones del orden deseado que no existan en la tabla a ordenar.",
    )
    include_unmatched: bool = Field(
        default=True,
        description="Agregar al final las filas de la tabla que no coincidan con ningún analito del orden deseado.",
    )


class OrderedAnalyteRow(BaseModel):
    new_position: int
    original_position: int | None
    original_row_number: int | None
    cells: list[str]
    matched_order_item: str
    matched_order_position: int | None
    score: float
    moved: bool
    match_status: str  # "EXACTA" | "APROXIMADA" | "FALTANTE" | "SIN COINCIDENCIA" | "VACÍA"
    order_status: str  # "ORDENADA" | "SIN CAMBIO" | "FALTANTE" | "SIN COINCIDENCIA" | "VACÍA"


class OrderAnalytesSummary(BaseModel):
    total_order_items: int
    total_input_rows: int
    total_rows: int
    column_count: int
    matched_rows: int
    exact_matches: int
    fuzzy_matches: int
    moved_rows: int
    unchanged_rows: int
    missing_rows: int
    unmatched_rows: int
    empty_rows: int


class OrderAnalytesResponse(BaseModel):
    order_header: str
    headers: list[str]
    rows: list[OrderedAnalyteRow]
    summary: OrderAnalytesSummary


def order_analytes_data(req: OrderAnalytesRequest) -> OrderAnalytesResponse:
    order_header = "Orden deseado"
    raw_order = parse_excel_column(req.order_text)
    table = parse_excel_table(req.data_text)

    if req.has_header and raw_order:
        order_header = raw_order[0] or order_header
        raw_order = raw_order[1:]

    if not any(item != "" for item in raw_order):
        raise HTTPException(
            status_code=400,
            detail="Ingresá al menos un analito en la columna de orden deseado.",
        )

    if not table:
        raise HTTPException(
            status_code=400,
            detail="Pegá al menos una fila en la tabla de datos a ordenar.",
        )

    col_count = len(table[0])
    if req.has_header:
        headers = [h.strip() or f"Columna {idx + 1}" for idx, h in enumerate(table[0])]
        data_rows = table[1:]
        row_offset = 2
    else:
        headers = [f"Columna {idx + 1}" for idx in range(col_count)]
        data_rows = table
        row_offset = 1

    if not data_rows:
        raise HTTPException(
            status_code=400,
            detail="La tabla no tiene filas de datos para ordenar (solo se detectó el encabezado).",
        )

    if req.keep_missing_slots:
        # Preserve every row slot (1-to-1 with Column 1) so pasting back into Excel never shifts rows
        order_slots = list(raw_order)
    else:
        # Compact mode: deduplicate non-empty items preserving order
        seen_order: set[str] = set()
        order_slots = []
        for item in raw_order:
            if item != "" and item not in seen_order:
                seen_order.add(item)
                order_slots.append(item)

    norm_slots = [
        normalize_text(
            item,
            trim=True,
            ignore_case=req.ignore_case,
            ignore_accents=req.ignore_accents,
            collapse_spaces=True,
            ignore_punctuation=req.ignore_punctuation,
        )
        if item != ""
        else ""
        for item in order_slots
    ]

    norm_data_keys = [
        normalize_text(
            cells[0].strip() if cells else "",
            trim=True,
            ignore_case=req.ignore_case,
            ignore_accents=req.ignore_accents,
            collapse_spaces=True,
            ignore_punctuation=req.ignore_punctuation,
        )
        if (cells and cells[0].strip() != "")
        else ""
        for cells in data_rows
    ]

    empty_cells_template = [""] * col_count
    rows: list[OrderedAnalyteRow] = []
    exact_count = 0
    fuzzy_count = 0
    moved_count = 0
    unchanged_count = 0
    missing_count = 0
    unmatched_count = 0
    empty_count = 0

    # When keep_missing_slots=True, enforce 1-to-1 slot assignment so row count aligns with order_slots
    enforce_one_to_one = req.keep_missing_slots or req.unique_targets

    if enforce_one_to_one:
        candidate_pairs: list[tuple[float, int, int]] = []
        for data_idx, norm_key in enumerate(norm_data_keys):
            if norm_key == "":
                continue
            for slot_idx, norm_slot in enumerate(norm_slots):
                if norm_slot == "":
                    continue
                score = _compute_similarity(norm_key, norm_slot)
                if score >= req.threshold:
                    candidate_pairs.append((score, data_idx, slot_idx))

        # Highest similarity first; break ties by original data order then slot order
        candidate_pairs.sort(key=lambda pair: (-pair[0], pair[1], pair[2]))

        assigned_slot_to_data: dict[int, tuple[int, float]] = {}
        assigned_data_to_slot: dict[int, tuple[int, float]] = {}
        for score, data_idx, slot_idx in candidate_pairs:
            if data_idx in assigned_data_to_slot or slot_idx in assigned_slot_to_data:
                continue
            assigned_slot_to_data[slot_idx] = (data_idx, score)
            assigned_data_to_slot[data_idx] = (slot_idx, score)

        if req.keep_missing_slots:
            # Emit 1 row per slot in order_slots (exact 1-to-1 alignment with Column 1)
            for slot_idx, slot_text in enumerate(order_slots):
                new_pos = len(rows) + 1
                if slot_text == "":
                    empty_count += 1
                    rows.append(
                        OrderedAnalyteRow(
                            new_position=new_pos,
                            original_position=None,
                            original_row_number=None,
                            cells=list(empty_cells_template),
                            matched_order_item="",
                            matched_order_position=slot_idx + 1,
                            score=0.0,
                            moved=False,
                            match_status="VACÍA",
                            order_status="VACÍA",
                        )
                    )
                    continue

                match_info = assigned_slot_to_data.get(slot_idx)
                if match_info is None:
                    missing_count += 1
                    rows.append(
                        OrderedAnalyteRow(
                            new_position=new_pos,
                            original_position=None,
                            original_row_number=None,
                            cells=list(empty_cells_template),
                            matched_order_item=slot_text,
                            matched_order_position=slot_idx + 1,
                            score=0.0,
                            moved=False,
                            match_status="FALTANTE",
                            order_status="FALTANTE",
                        )
                    )
                else:
                    data_idx, score = match_info
                    orig_pos = data_idx + 1
                    orig_row_num = data_idx + row_offset
                    moved = new_pos != orig_pos
                    m_status = "EXACTA" if score >= 100.0 else "APROXIMADA"
                    if m_status == "EXACTA":
                        exact_count += 1
                    else:
                        fuzzy_count += 1
                    if moved:
                        moved_count += 1
                        o_status = "ORDENADA"
                    else:
                        unchanged_count += 1
                        o_status = "SIN CAMBIO"

                    rows.append(
                        OrderedAnalyteRow(
                            new_position=new_pos,
                            original_position=orig_pos,
                            original_row_number=orig_row_num,
                            cells=data_rows[data_idx],
                            matched_order_item=slot_text,
                            matched_order_position=slot_idx + 1,
                            score=score,
                            moved=moved,
                            match_status=m_status,
                            order_status=o_status,
                        )
                    )

            # Append any leftover rows from data_rows that had no matching slot
            if req.include_unmatched:
                for data_idx, cells in enumerate(data_rows):
                    if data_idx in assigned_data_to_slot:
                        continue
                    if all(c.strip() == "" for c in cells):
                        continue
                    new_pos = len(rows) + 1
                    orig_pos = data_idx + 1
                    orig_row_num = data_idx + row_offset
                    norm_key = norm_data_keys[data_idx]
                    best_score = 0.0
                    if norm_key != "":
                        best_score = max(
                            (_compute_similarity(norm_key, ns) for ns in norm_slots if ns != ""),
                            default=0.0,
                        )
                    unmatched_count += 1
                    rows.append(
                        OrderedAnalyteRow(
                            new_position=new_pos,
                            original_position=orig_pos,
                            original_row_number=orig_row_num,
                            cells=cells,
                            matched_order_item="",
                            matched_order_position=None,
                            score=best_score,
                            moved=new_pos != orig_pos,
                            match_status="SIN COINCIDENCIA",
                            order_status="SIN COINCIDENCIA",
                        )
                    )
        else:
            # Compact mode with unique_targets=True (no empty placeholder rows for missing slots)
            for slot_idx in sorted(assigned_slot_to_data.keys()):
                data_idx, score = assigned_slot_to_data[slot_idx]
                new_pos = len(rows) + 1
                orig_pos = data_idx + 1
                orig_row_num = data_idx + row_offset
                moved = new_pos != orig_pos
                m_status = "EXACTA" if score >= 100.0 else "APROXIMADA"
                if m_status == "EXACTA":
                    exact_count += 1
                else:
                    fuzzy_count += 1
                if moved:
                    moved_count += 1
                    o_status = "ORDENADA"
                else:
                    unchanged_count += 1
                    o_status = "SIN CAMBIO"
                rows.append(
                    OrderedAnalyteRow(
                        new_position=new_pos,
                        original_position=orig_pos,
                        original_row_number=orig_row_num,
                        cells=data_rows[data_idx],
                        matched_order_item=order_slots[slot_idx],
                        matched_order_position=slot_idx + 1,
                        score=score,
                        moved=moved,
                        match_status=m_status,
                        order_status=o_status,
                    )
                )

            missing_count = sum(
                1 for slot_idx, s in enumerate(order_slots) if s != "" and slot_idx not in assigned_slot_to_data
            )

            if req.include_unmatched:
                for data_idx, cells in enumerate(data_rows):
                    if data_idx in assigned_data_to_slot:
                        continue
                    new_pos = len(rows) + 1
                    orig_pos = data_idx + 1
                    orig_row_num = data_idx + row_offset
                    norm_key = norm_data_keys[data_idx]
                    if norm_key == "" and all(c.strip() == "" for c in cells):
                        empty_count += 1
                        rows.append(
                            OrderedAnalyteRow(
                                new_position=new_pos,
                                original_position=orig_pos,
                                original_row_number=orig_row_num,
                                cells=cells,
                                matched_order_item="",
                                matched_order_position=None,
                                score=0.0,
                                moved=new_pos != orig_pos,
                                match_status="VACÍA",
                                order_status="VACÍA",
                            )
                        )
                    else:
                        best_score = max(
                            (_compute_similarity(norm_key, ns) for ns in norm_slots if norm_key != "" and ns != ""),
                            default=0.0,
                        )
                        unmatched_count += 1
                        rows.append(
                            OrderedAnalyteRow(
                                new_position=new_pos,
                                original_position=orig_pos,
                                original_row_number=orig_row_num,
                                cells=cells,
                                matched_order_item="",
                                matched_order_position=None,
                                score=best_score,
                                moved=new_pos != orig_pos,
                                match_status="SIN COINCIDENCIA",
                                order_status="SIN COINCIDENCIA",
                            )
                        )
    else:
        # Compact mode with unique_targets=False (allows multiple data rows per order item)
        matched_slot_indices: set[int] = set()
        entries: list[tuple[int, int, int, int, list[str], str, int | None, float, str]] = []
        for data_idx, cells in enumerate(data_rows):
            orig_pos = data_idx + 1
            orig_row_num = data_idx + row_offset
            norm_key = norm_data_keys[data_idx]
            if norm_key == "":
                if all(c.strip() == "" for c in cells):
                    entries.append((2, 0, orig_pos, orig_row_num, cells, "", None, 0.0, "VACÍA"))
                else:
                    entries.append((1, 0, orig_pos, orig_row_num, cells, "", None, 0.0, "SIN COINCIDENCIA"))
                continue

            cands = [
                (slot_idx, order_slots[slot_idx], _compute_similarity(norm_key, ns))
                for slot_idx, ns in enumerate(norm_slots)
                if ns != ""
            ]
            cands.sort(key=lambda c: (-c[2], c[0]))
            if cands and cands[0][2] >= req.threshold:
                slot_idx, slot_text, score = cands[0]
                matched_slot_indices.add(slot_idx)
                m_status = "EXACTA" if score >= 100.0 else "APROXIMADA"
                entries.append((0, slot_idx, orig_pos, orig_row_num, cells, slot_text, slot_idx + 1, score, m_status))
            elif req.include_unmatched:
                best_score = cands[0][2] if cands else 0.0
                entries.append((1, 0, orig_pos, orig_row_num, cells, "", None, best_score, "SIN COINCIDENCIA"))

        entries.sort(key=lambda e: (e[0], e[1], e[2]))
        missing_count = sum(
            1 for slot_idx, s in enumerate(order_slots) if s != "" and slot_idx not in matched_slot_indices
        )

        for _, _, orig_pos, orig_row_num, cells, matched_item, matched_pos, score, m_status in entries:
            new_pos = len(rows) + 1
            moved = new_pos != orig_pos
            if m_status == "VACÍA":
                empty_count += 1
                o_status = "VACÍA"
            elif m_status == "SIN COINCIDENCIA":
                unmatched_count += 1
                o_status = "SIN COINCIDENCIA"
            else:
                if m_status == "EXACTA":
                    exact_count += 1
                else:
                    fuzzy_count += 1
                if moved:
                    moved_count += 1
                    o_status = "ORDENADA"
                else:
                    unchanged_count += 1
                    o_status = "SIN CAMBIO"
            rows.append(
                OrderedAnalyteRow(
                    new_position=new_pos,
                    original_position=orig_pos,
                    original_row_number=orig_row_num,
                    cells=cells,
                    matched_order_item=matched_item,
                    matched_order_position=matched_pos,
                    score=score,
                    moved=moved,
                    match_status=m_status,
                    order_status=o_status,
                )
            )

    return OrderAnalytesResponse(
        order_header=order_header,
        headers=headers,
        rows=rows,
        summary=OrderAnalytesSummary(
            total_order_items=sum(1 for item in order_slots if item != ""),
            total_input_rows=len(data_rows),
            total_rows=len(rows),
            column_count=col_count,
            matched_rows=exact_count + fuzzy_count,
            exact_matches=exact_count,
            fuzzy_matches=fuzzy_count,
            moved_rows=moved_count,
            unchanged_rows=unchanged_count,
            missing_rows=missing_count,
            unmatched_rows=unmatched_count,
            empty_rows=empty_count,
        ),
    )


@router.post("/run", response_model=OrderAnalytesResponse)
def run_order_analytes(req: OrderAnalytesRequest) -> OrderAnalytesResponse:
    return order_analytes_data(req)


registry.register(
    ToolMetadata(
        id="order-analytes",
        path="/ordenar-analitos",
        name="Ordenar Analitos",
        short_description="Ordena las filas de una tabla de Excel según el orden de una columna de analitos.",
        icon="sort",
        category="Laboratorio / Excel",
    ),
    router,
)
