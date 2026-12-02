from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_list_tools():
    resp = client.get("/api/tools")
    assert resp.status_code == 200
    ids = {t["id"] for t in resp.json()["tools"]}
    assert {"compare-columns", "match-analytes"}.issubset(ids)


def test_compare_columns_multi_column_and_options():
    raw = "\n".join(
        [
            "Col A\tCol B\tCol C",
            "Glucosa\tglucosa\tGlucosa",
            "12,50\t12.5\t12,500",
            "Ácido úrico\tAcido urico\tÁcido Úrico",
            "Creatinina\tCreatinina\tUrea",
            "\t\t",
        ]
    )
    resp = client.post(
        "/api/tools/compare-columns/run",
        json={
            "raw_text": raw,
            "has_header": True,
            "ignore_case": True,
            "ignore_accents": True,
            "trim_spaces": True,
            "compare_as_numbers": True,
            "ignore_empty_cells": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["headers"] == ["Col A", "Col B", "Col C"]
    assert body["summary"] == {
        "total_rows": 5,
        "matched_rows": 3,
        "mismatched_rows": 1,
        "empty_rows": 1,
        "column_count": 3,
    }
    assert body["rows"][0]["status"] == "COINCIDE"
    assert body["rows"][1]["status"] == "COINCIDE"
    assert body["rows"][2]["status"] == "COINCIDE"
    assert body["rows"][3]["status"] == "DIFIERE"
    assert body["rows"][3]["differing_indices"] == [2]
    assert body["rows"][4]["status"] == "VACÍA"


def test_compare_columns_requires_at_least_two_columns():
    resp = client.post("/api/tools/compare-columns/run", json={"raw_text": "Una sola columna\nOtra fila"})
    assert resp.status_code == 400


def test_match_analytes_separate_mode():
    sources = "\n".join(
        [
            "Acido urico",
            "Colesterol HDL",
            "Vitamina B12",
            "Desconocido ZZZ999",
        ]
    )
    targets = "\n".join(
        [
            "Ácido úrico",
            "HDL-Colesterol",
            "Vit. B12",
            "Glucosa",
        ]
    )
    resp = client.post(
        "/api/tools/match-analytes/run",
        json={
            "input_mode": "separate",
            "source_text": sources,
            "target_text": targets,
            "threshold": 65,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    rows = body["rows"]
    assert rows[0]["matched_target"] == "Ácido úrico"
    assert rows[0]["status"] == "EXACTA"
    assert rows[1]["matched_target"] == "HDL-Colesterol"
    assert rows[1]["status"] in {"EXACTA", "APROXIMADA"}
    assert rows[2]["matched_target"] == "Vit. B12"
    assert rows[3]["matched_target"] == ""
    assert rows[3]["status"] == "SIN COINCIDENCIA"
    assert len(rows[3]["candidates"]) > 0


def test_match_analytes_combined_mode_and_unique_targets():
    combined = "\n".join(
        [
            "Origen\tReferencia",
            "Glucosa\tGlucosa",
            "Glucosa basal\tCreatinina",
        ]
    )
    resp = client.post(
        "/api/tools/match-analytes/run",
        json={
            "input_mode": "combined",
            "combined_text": combined,
            "has_header": True,
            "threshold": 60,
            "unique_targets": True,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["source_header"] == "Origen"
    assert body["target_header"] == "Referencia"
    assert body["rows"][0]["matched_target"] == "Glucosa"
    # Second row shouldn't reuse "Glucosa" when unique_targets=True
    assert body["rows"][1]["matched_target"] != "Glucosa"


def test_index_html_served():
    resp = client.get("/")
    assert resp.status_code == 200
    assert "fq-import-tools" in resp.text
