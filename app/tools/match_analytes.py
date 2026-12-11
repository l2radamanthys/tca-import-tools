from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from app.core.parsing import normalize_text, parse_excel_column, parse_excel_table
from app.core.registry import ToolMetadata, registry

router = APIRouter(prefix="/api/tools/match-analytes", tags=["match-analytes"])


class MatchAnalytesRequest(BaseModel):
    input_mode: str = Field(
        default="separate",
        description="'separate' (dos cajas separadas) o 'combined' (dos columnas pegadas juntas desde Excel).",
    )
    source_text: str = ""
    target_text: str = ""
    combined_text: str = ""
    has_header: bool = False
    threshold: float = Field(default=70.0, ge=0.0, le=100.0)
    top_k: int = Field(default=5, ge=1, le=20)
    ignore_case: bool = True
    ignore_accents: bool = True
    ignore_punctuation: bool = True
    unique_targets: bool = False


class MatchCandidate(BaseModel):
    target: str
    score: float


class AnalyteMatchRow(BaseModel):
    row_number: int
    source: str
    matched_target: str
    score: float
    status: str  # "EXACTA" | "APROXIMADA" | "SIN COINCIDENCIA" | "VACÍA"
    candidates: list[MatchCandidate]


class MatchAnalytesSummary(BaseModel):
    total_sources: int
    total_targets: int
    exact_matches: int
    fuzzy_matches: int
    unmatched: int
    empty_sources: int


class MatchAnalytesResponse(BaseModel):
    source_header: str
    target_header: str
    all_targets: list[str]
    rows: list[AnalyteMatchRow]
    summary: MatchAnalytesSummary


def _compute_similarity(norm_source: str, norm_target: str) -> float:
    if norm_source == norm_target:
        return 100.0
    w_ratio = fuzz.WRatio(norm_source, norm_target)
    token_sort = fuzz.token_sort_ratio(norm_source, norm_target)
    token_set = fuzz.token_set_ratio(norm_source, norm_target)
    # Blend: WRatio handles abbreviations/substrings well; token_sort handles word order.
    # Avoid letting pure token_set over-score tiny shared words by weighting it conservatively.
    score = max(w_ratio, token_sort, 0.85 * token_set + 0.15 * token_sort)
    return round(min(score, 99.9), 1)


def match_analytes_data(req: MatchAnalytesRequest) -> MatchAnalytesResponse:
    source_header = "Analito (Origen)"
    target_header = "Equivalente (Referencia)"

    if req.input_mode == "combined":
        table = parse_excel_table(req.combined_text)
        if not table or len(table[0]) < 2:
            raise HTTPException(
                status_code=400,
                detail="Pegá al menos 2 columnas desde Excel (Columna 1: analitos origen, Columna 2: listado de referencia).",
            )
        if req.has_header:
            source_header = table[0][0].strip() or source_header
            target_header = table[0][1].strip() or target_header
            table = table[1:]
        sources = [row[0].strip() for row in table]
        targets_raw = [row[1].strip() for row in table if row[1].strip() != ""]
    else:
        sources = parse_excel_column(req.source_text)
        targets_raw = [t for t in parse_excel_column(req.target_text) if t != ""]
        if req.has_header:
            if sources:
                source_header = sources[0] or source_header
                sources = sources[1:]
            if targets_raw:
                target_header = targets_raw[0] or target_header
                targets_raw = targets_raw[1:]

    if not sources:
        raise HTTPException(status_code=400, detail="Ingresá al menos un analito en la columna de origen.")
    if not targets_raw:
        raise HTTPException(status_code=400, detail="Ingresá al menos un elemento en la columna de referencia.")

    # Deduplicate targets preserving order
    seen_targets: set[str] = set()
    targets: list[str] = []
    for t in targets_raw:
        if t not in seen_targets:
            seen_targets.add(t)
            targets.append(t)

    norm_targets = [
        normalize_text(
            t,
            trim=True,
            ignore_case=req.ignore_case,
            ignore_accents=req.ignore_accents,
            collapse_spaces=True,
            ignore_punctuation=req.ignore_punctuation,
        )
        for t in targets
    ]

    # Precompute candidate lists for every source row
    row_offset = 2 if req.has_header else 1
    scored_per_row: list[tuple[int, str, list[MatchCandidate]]] = []

    for idx, src in enumerate(sources):
        row_num = idx + row_offset
        if src == "":
            scored_per_row.append((row_num, src, []))
            continue

        norm_src = normalize_text(
            src,
            trim=True,
            ignore_case=req.ignore_case,
            ignore_accents=req.ignore_accents,
            collapse_spaces=True,
            ignore_punctuation=req.ignore_punctuation,
        )

        candidates = [
            MatchCandidate(target=t, score=_compute_similarity(norm_src, nt))
            for t, nt in zip(targets, norm_targets)
        ]
        candidates.sort(key=lambda c: c.score, reverse=True)
        scored_per_row.append((row_num, src, candidates))

    # Optional 1-to-1 greedy assignment prioritizing highest-scoring pairs
    assigned_target_by_row: dict[int, MatchCandidate | None] = {}
    if req.unique_targets:
        used_targets: set[str] = set()
        # Sort non-empty rows by their best score descending
        order = sorted(
            range(len(scored_per_row)),
            key=lambda i: scored_per_row[i][2][0].score if scored_per_row[i][2] else -1.0,
            reverse=True,
        )
        for i in order:
            _, src, cands = scored_per_row[i]
            if not src or not cands:
                assigned_target_by_row[i] = None
                continue
            chosen = next(
                (c for c in cands if c.target not in used_targets and c.score >= req.threshold),
                None,
            )
            if chosen is not None:
                used_targets.add(chosen.target)
            assigned_target_by_row[i] = chosen
    else:
        for i, (_, src, cands) in enumerate(scored_per_row):
            if not src or not cands:
                assigned_target_by_row[i] = None
            elif cands[0].score >= req.threshold:
                assigned_target_by_row[i] = cands[0]
            else:
                assigned_target_by_row[i] = None

    rows: list[AnalyteMatchRow] = []
    exact_count = 0
    fuzzy_count = 0
    unmatched_count = 0
    empty_count = 0

    for i, (row_num, src, cands) in enumerate(scored_per_row):
        if src == "":
            empty_count += 1
            rows.append(
                AnalyteMatchRow(
                    row_number=row_num,
                    source="",
                    matched_target="",
                    score=0.0,
                    status="VACÍA",
                    candidates=[],
                )
            )
            continue

        chosen = assigned_target_by_row[i]
        top_candidates = cands[: req.top_k]

        if chosen is None:
            unmatched_count += 1
            best_score = cands[0].score if cands else 0.0
            rows.append(
                AnalyteMatchRow(
                    row_number=row_num,
                    source=src,
                    matched_target="",
                    score=best_score,
                    status="SIN COINCIDENCIA",
                    candidates=top_candidates,
                )
            )
        elif chosen.score >= 100.0:
            exact_count += 1
            rows.append(
                AnalyteMatchRow(
                    row_number=row_num,
                    source=src,
                    matched_target=chosen.target,
                    score=100.0,
                    status="EXACTA",
                    candidates=top_candidates,
                )
            )
        else:
            fuzzy_count += 1
            rows.append(
                AnalyteMatchRow(
                    row_number=row_num,
                    source=src,
                    matched_target=chosen.target,
                    score=chosen.score,
                    status="APROXIMADA",
                    candidates=top_candidates,
                )
            )

    return MatchAnalytesResponse(
        source_header=source_header,
        target_header=target_header,
        all_targets=targets,
        rows=rows,
        summary=MatchAnalytesSummary(
            total_sources=len(sources),
            total_targets=len(targets),
            exact_matches=exact_count,
            fuzzy_matches=fuzzy_count,
            unmatched=unmatched_count,
            empty_sources=empty_count,
        ),
    )


@router.post("/run", response_model=MatchAnalytesResponse)
def run_match_analytes(req: MatchAnalytesRequest) -> MatchAnalytesResponse:
    return match_analytes_data(req)


registry.register(
    ToolMetadata(
        id="match-analytes",
        path="/vincular-analitos",
        name="Vincular Analitos",
        short_description="Vincula nombres de analitos con su equivalente mediante búsqueda aproximada y ajuste manual.",
        icon="link",
        category="Laboratorio / Excel",
    ),
    router,
)
