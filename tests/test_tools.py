from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_list_tools():
    resp = client.get("/api/tools")
    assert resp.status_code == 200
    tools = resp.json()["tools"]
    by_id = {t["id"]: t for t in tools}
    assert {"compare-columns", "match-analytes", "order-analytes"}.issubset(by_id.keys())
    assert by_id["compare-columns"]["path"] == "/comparar-columnas"
    assert by_id["match-analytes"]["path"] == "/vincular-analitos"
    assert by_id["order-analytes"]["path"] == "/ordenar-analitos"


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


def test_order_analytes_reorders_rows_and_preserves_values():
    order_text = "\n".join(
        [
            "Analito",
            "Glucosa",
            "Ácido úrico",
            "Vitamina B12",
            "Creatinina",
        ]
    )
    data_text = "\n".join(
        [
            "Analito\tValor\tUnidad",
            "Glucosa\t92\tmg/dL",
            "Creatinina\t0,95\tmg/dL",
            "Analito Extra\t12\tU/L",
            "Acido urico\t5,4\tmg/dL",
            "Vit. B12\t410\tpg/mL",
        ]
    )
    resp = client.post(
        "/api/tools/order-analytes/run",
        json={
            "order_text": order_text,
            "data_text": data_text,
            "has_header": True,
            "threshold": 65,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["headers"] == ["Analito", "Valor", "Unidad"]

    rows = body["rows"]
    # Expected final order: Glucosa, Acido urico, Vit. B12, Creatinina, Analito Extra
    assert [r["cells"] for r in rows] == [
        ["Glucosa", "92", "mg/dL"],
        ["Acido urico", "5,4", "mg/dL"],
        ["Vit. B12", "410", "pg/mL"],
        ["Creatinina", "0,95", "mg/dL"],
        ["Analito Extra", "12", "U/L"],
    ]
    assert rows[0]["order_status"] == "SIN CAMBIO"
    assert rows[0]["moved"] is False
    assert rows[1]["order_status"] == "ORDENADA"
    assert rows[1]["moved"] is True
    assert rows[1]["original_position"] == 4
    assert rows[1]["new_position"] == 2
    assert rows[2]["order_status"] == "ORDENADA"
    assert rows[3]["order_status"] == "ORDENADA"
    assert rows[4]["order_status"] == "SIN COINCIDENCIA"
    assert body["summary"]["moved_rows"] == 3
    assert body["summary"]["unchanged_rows"] == 1
    assert body["summary"]["unmatched_rows"] == 1


def test_order_analytes_validation_and_unique_targets():
    resp_empty_order = client.post(
        "/api/tools/order-analytes/run",
        json={"order_text": "", "data_text": "Glucosa\t90"},
    )
    assert resp_empty_order.status_code == 400

    resp_empty_data = client.post(
        "/api/tools/order-analytes/run",
        json={"order_text": "Glucosa", "data_text": ""},
    )
    assert resp_empty_data.status_code == 400

    resp_unique = client.post(
        "/api/tools/order-analytes/run",
        json={
            "order_text": "Glucosa\nCreatinina",
            "data_text": "Glucosa basal\t100\nGlucosa\t90",
            "threshold": 60,
            "unique_targets": True,
        },
    )
    assert resp_unique.status_code == 200
    rows = resp_unique.json()["rows"]
    # Exact match "Glucosa" takes row 1, missing "Creatinina" leaves row 2 empty, "Glucosa basal" goes to row 3
    assert rows[0]["cells"] == ["Glucosa", "90"]
    assert rows[0]["matched_order_item"] == "Glucosa"
    assert rows[1]["cells"] == ["", ""]
    assert rows[1]["order_status"] == "FALTANTE"
    assert rows[1]["matched_order_item"] == "Creatinina"
    assert rows[2]["cells"] == ["Glucosa basal", "100"]
    assert rows[2]["order_status"] == "SIN COINCIDENCIA"

    resp_compact = client.post(
        "/api/tools/order-analytes/run",
        json={
            "order_text": "Glucosa\nCreatinina",
            "data_text": "Glucosa basal\t100\nGlucosa\t90",
            "threshold": 60,
            "unique_targets": True,
            "keep_missing_slots": False,
        },
    )
    assert resp_compact.status_code == 200
    compact_rows = resp_compact.json()["rows"]
    assert compact_rows[0]["cells"] == ["Glucosa", "90"]
    assert compact_rows[1]["cells"] == ["Glucosa basal", "100"]


def test_order_analytes_missing_slots_preserve_excel_row_alignment():
    order_items = [
        "Alcalinidad",
        "Amonio",
        "Conductividad a 25°C",
        "pH a 25°C",
        "Solidos Totales Disueltos",
        "Cloruros",
        "Nitritos",
        "Nitratos",
        "Oxígeno Disuelto ",
        "Sulfatos",
        "Fluoruros",
        "Temperatura",
    ]
    # Second table is shorter (missing "Cloruros") and scrambled, with a value column
    data_items = [item for item in order_items if item != "Cloruros"][::-1]
    data_text = "\n".join(f"{name}\t{idx + 1}" for idx, name in enumerate(data_items))

    resp = client.post(
        "/api/tools/order-analytes/run",
        json={
            "order_text": "\n".join(order_items),
            "data_text": data_text,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    rows = body["rows"]

    # Output must have exact same length as order_items (12 rows) with an empty row at Cloruros (index 5)
    assert len(rows) == len(order_items)
    assert body["summary"]["missing_rows"] == 1

    for idx, expected_name in enumerate(order_items):
        if expected_name == "Cloruros":
            assert rows[idx]["order_status"] == "FALTANTE"
            assert rows[idx]["matched_order_item"] == "Cloruros"
            assert rows[idx]["cells"] == ["", ""]
        else:
            assert rows[idx]["cells"][0] == expected_name
            assert rows[idx]["cells"][1] != ""


def test_index_html_served():
    for path in ("/", "/comparar-columnas", "/vincular-analitos", "/ordenar-analitos"):
        resp = client.get(path)
        assert resp.status_code == 200
        assert resp.headers.get("cache-control") == "no-cache"
        assert "tca-import-tools" in resp.text
        assert "tool-order-analytes" in resp.text
        assert "help-collapsible" in resp.text
        for input_id in ("cc-input", "ma-source", "ma-target", "ma-combined", "oa-order", "oa-data"):
            assert f'data-clear-target="{input_id}"' in resp.text
        assert 'data-set-theme="light"' in resp.text
        assert 'data-set-theme="dark"' in resp.text

    css_resp = client.get("/static/styles.css")
    assert css_resp.status_code == 200
    assert '[data-theme="dark"]' in css_resp.text

    js_resp = client.get("/static/app.js")
    assert js_resp.status_code == 200
    assert js_resp.headers.get("cache-control") == "no-cache"
