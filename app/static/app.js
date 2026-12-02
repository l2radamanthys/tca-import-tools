(() => {
  "use strict";

  // ==================== SHARED UTILITIES ====================

  let toastTimer = null;
  function showToast(message) {
    const toast = document.getElementById("toast");
    toast.textContent = message;
    toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove("show"), 2800);
  }

  function escapeTsvCell(value) {
    const str = String(value ?? "");
    if (/[\t\r\n"]/.test(str)) {
      return `"${str.replace(/"/g, '""')}"`;
    }
    return str;
  }

  function toExcelTsv(rows) {
    return rows.map((row) => row.map(escapeTsvCell).join("\t")).join("\r\n");
  }

  async function copyTableToExcel(rows, description = "Resultados") {
    const tsv = toExcelTsv(rows);
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(tsv);
      } else {
        const helper = document.createElement("textarea");
        helper.value = tsv;
        helper.style.position = "fixed";
        helper.style.left = "-9999px";
        document.body.appendChild(helper);
        helper.select();
        document.execCommand("copy");
        document.body.removeChild(helper);
      }
      showToast(`${description} copiados al portapapeles (${rows.length} filas). Listo para pegar en Excel.`);
    } catch (err) {
      console.error("Clipboard error:", err);
      showToast("No se pudo copiar automáticamente. Verificá los permisos del navegador.");
    }
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // ==================== NAVIGATION ====================

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.tool;
      document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".tool-panel").forEach((panel) => {
        panel.classList.toggle("active", panel.id === `tool-${targetId}`);
      });
    });
  });

  // ==================== TOOL 1: COMPARE COLUMNS ====================

  const ccState = {
    data: null,
    filter: "all",
  };

  const ccInput = document.getElementById("cc-input");
  const ccError = document.getElementById("cc-error");
  const ccResults = document.getElementById("cc-results");

  document.getElementById("cc-sample-btn").addEventListener("click", () => {
    ccInput.value = [
      "Sistema A\tSistema B\tSistema C",
      "Glucosa\tglucosa\tGlucosa",
      "12,50\t12.5\t12,500",
      "Ácido úrico\tAcido urico\tÁcido Úrico",
      "Creatinina\tCreatinina\tUrea",
      "Colesterol HDL\tHDL Colesterol\tColesterol HDL",
      "105\t105\t105",
      "\t\t",
    ].join("\n");
    document.getElementById("cc-has-header").checked = true;
    ccError.hidden = true;
  });

  document.getElementById("cc-clear-btn").addEventListener("click", () => {
    ccInput.value = "";
    ccResults.hidden = true;
    ccError.hidden = true;
    ccState.data = null;
  });

  document.getElementById("cc-run-btn").addEventListener("click", async () => {
    ccError.hidden = true;
    const payload = {
      raw_text: ccInput.value,
      has_header: document.getElementById("cc-has-header").checked,
      ignore_case: document.getElementById("cc-ignore-case").checked,
      ignore_accents: document.getElementById("cc-ignore-accents").checked,
      trim_spaces: document.getElementById("cc-trim-spaces").checked,
      compare_as_numbers: document.getElementById("cc-compare-numbers").checked,
      ignore_empty_cells: document.getElementById("cc-ignore-empty").checked,
    };

    try {
      const resp = await fetch("/api/tools/compare-columns/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const body = await resp.json();
      if (!resp.ok) {
        ccError.textContent = body.detail || "Error al comparar columnas.";
        ccError.hidden = false;
        return;
      }
      ccState.data = body;
      ccState.filter = "all";
      document.querySelectorAll("#cc-filters .pill").forEach((p) => {
        p.classList.toggle("active", p.dataset.filter === "all");
      });
      renderCompareResults();
    } catch (err) {
      ccError.textContent = "Error de conexión con el servidor local.";
      ccError.hidden = false;
    }
  });

  document.querySelectorAll("#cc-filters .pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      ccState.filter = pill.dataset.filter;
      document.querySelectorAll("#cc-filters .pill").forEach((p) => p.classList.toggle("active", p === pill));
      renderCompareTable();
    });
  });

  function getFilteredCompareRows() {
    if (!ccState.data) return [];
    return ccState.data.rows.filter((row) => {
      if (ccState.filter === "mismatch") return row.status === "DIFIERE";
      if (ccState.filter === "match") return row.status === "COINCIDE";
      return true;
    });
  }

  function renderCompareResults() {
    const { summary } = ccState.data;
    document.getElementById("cc-stats").innerHTML = `
      <div class="stat-card"><div class="stat-label">Total filas</div><div class="stat-value">${summary.total_rows}</div></div>
      <div class="stat-card"><div class="stat-label">Columnas</div><div class="stat-value">${summary.column_count}</div></div>
      <div class="stat-card"><div class="stat-label">Coinciden</div><div class="stat-value ok">${summary.matched_rows}</div></div>
      <div class="stat-card"><div class="stat-label">Difieren</div><div class="stat-value err">${summary.mismatched_rows}</div></div>
      <div class="stat-card"><div class="stat-label">Vacías</div><div class="stat-value">${summary.empty_rows}</div></div>
    `;
    renderCompareTable();
    ccResults.hidden = false;
  }

  function renderCompareTable() {
    const { headers } = ccState.data;
    const rows = getFilteredCompareRows();
    const thead = document.querySelector("#cc-table thead");
    const tbody = document.querySelector("#cc-table tbody");

    thead.innerHTML = `
      <tr>
        <th>Fila</th>
        ${headers.map((h) => `<th>${escapeHtml(h)}</th>`).join("")}
        <th>Estado</th>
        <th>Detalle</th>
      </tr>
    `;

    if (rows.length === 0) {
      tbody.innerHTML = `<tr><td colspan="${headers.length + 3}" class="cell-empty">No hay filas para este filtro.</td></tr>`;
      return;
    }

    tbody.innerHTML = rows
      .map((row) => {
        const diffSet = new Set(row.differing_indices);
        const badgeClass =
          row.status === "COINCIDE" ? "badge-ok" : row.status === "DIFIERE" ? "badge-err" : "badge-muted";
        const cellsHtml = row.cells
          .map((cell, idx) => {
            const isDiff = diffSet.has(idx);
            const isEmpty = cell.trim() === "";
            const cls = [isDiff ? "cell-diff" : "", isEmpty ? "cell-empty" : ""].filter(Boolean).join(" ");
            return `<td class="${cls}">${isEmpty ? "(vacía)" : escapeHtml(cell)}</td>`;
          })
          .join("");

        return `
          <tr>
            <td class="row-num">${row.row_number}</td>
            ${cellsHtml}
            <td><span class="badge ${badgeClass}">${escapeHtml(row.status)}</span></td>
            <td>${escapeHtml(row.detail)}</td>
          </tr>
        `;
      })
      .join("");
  }

  document.getElementById("cc-copy-btn").addEventListener("click", () => {
    if (!ccState.data) return;
    const includeHeaders = document.getElementById("cc-copy-headers").checked;
    const rows = getFilteredCompareRows();
    const tsvRows = [];
    if (includeHeaders) {
      tsvRows.push([...ccState.data.headers, "Estado", "Detalle"]);
    }
    rows.forEach((row) => {
      tsvRows.push([...row.cells, row.status, row.detail]);
    });
    copyTableToExcel(tsvRows, "Comparación de columnas");
  });

  // ==================== TOOL 2: MATCH ANALYTES ====================

  const maState = {
    inputMode: "separate",
    data: null,
    filter: "all",
    // Map row_number -> { target, isManual, score }
    edits: new Map(),
  };

  const maSource = document.getElementById("ma-source");
  const maTarget = document.getElementById("ma-target");
  const maCombined = document.getElementById("ma-combined");
  const maThreshold = document.getElementById("ma-threshold");
  const maThresholdValue = document.getElementById("ma-threshold-value");
  const maError = document.getElementById("ma-error");
  const maResults = document.getElementById("ma-results");

  maThreshold.addEventListener("input", () => {
    maThresholdValue.textContent = `${maThreshold.value}%`;
  });

  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      maState.inputMode = btn.dataset.mode;
      document.querySelectorAll(".mode-btn").forEach((b) => b.classList.toggle("active", b === btn));
      document.getElementById("ma-separate-inputs").hidden = maState.inputMode !== "separate";
      document.getElementById("ma-combined-inputs").hidden = maState.inputMode !== "combined";
    });
  });

  document.getElementById("ma-sample-btn").addEventListener("click", () => {
    const sampleSources = [
      "Glucosa basal",
      "Acido urico",
      "Colesterol HDL",
      "Vitamina B12",
      "TSH ultrasensible",
      "Hemoglobina glicosilada HbA1c",
      "Creatinina serica",
      "Ferritina",
      "Analito desconocido XYZ",
    ];
    const sampleTargets = [
      "Ácido úrico",
      "Glucosa",
      "HDL-Colesterol",
      "Vit. B12",
      "Tirotrofina (TSH)",
      "HbA1c",
      "Creatinina",
      "Ferritina sérica",
      "Triglicéridos",
      "Bilirrubina total",
    ];

    if (maState.inputMode === "separate") {
      maSource.value = sampleSources.join("\n");
      maTarget.value = sampleTargets.join("\n");
    } else {
      const maxLen = Math.max(sampleSources.length, sampleTargets.length);
      const lines = [];
      for (let i = 0; i < maxLen; i++) {
        lines.push(`${sampleSources[i] || ""}\t${sampleTargets[i] || ""}`);
      }
      maCombined.value = lines.join("\n");
    }
    document.getElementById("ma-has-header").checked = false;
    maError.hidden = true;
  });

  document.getElementById("ma-clear-btn").addEventListener("click", () => {
    maSource.value = "";
    maTarget.value = "";
    maCombined.value = "";
    maResults.hidden = true;
    maError.hidden = true;
    maState.data = null;
    maState.edits.clear();
  });

  document.getElementById("ma-run-btn").addEventListener("click", async () => {
    maError.hidden = true;
    const payload = {
      input_mode: maState.inputMode,
      source_text: maSource.value,
      target_text: maTarget.value,
      combined_text: maCombined.value,
      has_header: document.getElementById("ma-has-header").checked,
      threshold: Number(maThreshold.value),
      top_k: 5,
      ignore_case: document.getElementById("ma-ignore-case").checked,
      ignore_accents: document.getElementById("ma-ignore-accents").checked,
      ignore_punctuation: document.getElementById("ma-ignore-punct").checked,
      unique_targets: document.getElementById("ma-unique-targets").checked,
    };

    try {
      const resp = await fetch("/api/tools/match-analytes/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const body = await resp.json();
      if (!resp.ok) {
        maError.textContent = body.detail || "Error al vincular analitos.";
        maError.hidden = false;
        return;
      }
      maState.data = body;
      maState.edits.clear();
      maState.filter = "all";
      document.querySelectorAll("#ma-filters .pill").forEach((p) => {
        p.classList.toggle("active", p.dataset.filter === "all");
      });
      renderMatchResults();
    } catch (err) {
      maError.textContent = "Error de conexión con el servidor local.";
      maError.hidden = false;
    }
  });

  document.querySelectorAll("#ma-filters .pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      maState.filter = pill.dataset.filter;
      document.querySelectorAll("#ma-filters .pill").forEach((p) => p.classList.toggle("active", p === pill));
      renderMatchTable();
    });
  });

  function getEffectiveMatchRow(row) {
    const edit = maState.edits.get(row.row_number);
    if (!edit) {
      return {
        ...row,
        effectiveTarget: row.matched_target,
        effectiveStatus: row.status,
        effectiveScore: row.score,
        isManual: false,
      };
    }
    const status = edit.target === "" ? "SIN COINCIDENCIA" : "MANUAL";
    return {
      ...row,
      effectiveTarget: edit.target,
      effectiveStatus: status,
      effectiveScore: edit.score,
      isManual: true,
    };
  }

  function getFilteredMatchRows() {
    if (!maState.data) return [];
    return maState.data.rows.map(getEffectiveMatchRow).filter((row) => {
      if (maState.filter === "exact") return row.effectiveStatus === "EXACTA";
      if (maState.filter === "fuzzy") return row.effectiveStatus === "APROXIMADA" || row.effectiveStatus === "MANUAL";
      if (maState.filter === "unmatched") return row.effectiveStatus === "SIN COINCIDENCIA";
      return true;
    });
  }

  function renderMatchStats() {
    const rows = maState.data.rows.map(getEffectiveMatchRow);
    const exact = rows.filter((r) => r.effectiveStatus === "EXACTA").length;
    const fuzzy = rows.filter((r) => r.effectiveStatus === "APROXIMADA").length;
    const manual = rows.filter((r) => r.effectiveStatus === "MANUAL").length;
    const unmatched = rows.filter((r) => r.effectiveStatus === "SIN COINCIDENCIA").length;

    document.getElementById("ma-stats").innerHTML = `
      <div class="stat-card"><div class="stat-label">Analitos origen</div><div class="stat-value">${maState.data.summary.total_sources}</div></div>
      <div class="stat-card"><div class="stat-label">Exactas</div><div class="stat-value ok">${exact}</div></div>
      <div class="stat-card"><div class="stat-label">Aproximadas</div><div class="stat-value warn">${fuzzy}</div></div>
      <div class="stat-card"><div class="stat-label">Ajustadas manual</div><div class="stat-value info">${manual}</div></div>
      <div class="stat-card"><div class="stat-label">Sin coincidencia</div><div class="stat-value err">${unmatched}</div></div>
    `;
  }

  function renderMatchResults() {
    renderMatchStats();
    renderMatchTable();
    maResults.hidden = false;
  }

  function buildTargetOptions(row, allTargets) {
    const candidateMap = new Map(row.candidates.map((c) => [c.target, c.score]));
    const selected = row.effectiveTarget;

    let html = `<option value="" ${selected === "" ? "selected" : ""}>— Sin vincular —</option>`;

    if (row.candidates.length > 0) {
      html += `<optgroup label="Mejores sugerencias">`;
      row.candidates.forEach((c) => {
        const isSel = selected === c.target ? "selected" : "";
        html += `<option value="${escapeHtml(c.target)}" data-score="${c.score}" ${isSel}>${escapeHtml(c.target)} (${c.score}%)</option>`;
      });
      html += `</optgroup>`;
    }

    const others = allTargets.filter((t) => !candidateMap.has(t));
    if (others.length > 0) {
      html += `<optgroup label="Otros en referencia">`;
      others.forEach((t) => {
        const isSel = selected === t ? "selected" : "";
        html += `<option value="${escapeHtml(t)}" data-score="" ${isSel}>${escapeHtml(t)}</option>`;
      });
      html += `</optgroup>`;
    }

    return html;
  }

  function renderMatchTable() {
    const { source_header, target_header, all_targets } = maState.data;
    const rows = getFilteredMatchRows();
    const thead = document.querySelector("#ma-table thead");
    const tbody = document.querySelector("#ma-table tbody");

    thead.innerHTML = `
      <tr>
        <th>Fila</th>
        <th>${escapeHtml(source_header)}</th>
        <th>${escapeHtml(target_header)} (editable)</th>
        <th>Similitud</th>
        <th>Estado</th>
      </tr>
    `;

    if (rows.length === 0) {
      tbody.innerHTML = `<tr><td colspan="5" class="cell-empty">No hay filas para este filtro.</td></tr>`;
      return;
    }

    tbody.innerHTML = rows
      .map((row) => {
        const badgeClass =
          row.effectiveStatus === "EXACTA"
            ? "badge-ok"
            : row.effectiveStatus === "APROXIMADA"
            ? "badge-warn"
            : row.effectiveStatus === "MANUAL"
            ? "badge-info"
            : row.effectiveStatus === "SIN COINCIDENCIA"
            ? "badge-err"
            : "badge-muted";

        const scoreLabel =
          row.effectiveStatus === "VACÍA"
            ? "—"
            : row.effectiveScore !== null && row.effectiveScore !== undefined
            ? `${row.effectiveScore}%`
            : "Manual";

        const selectHtml =
          row.effectiveStatus === "VACÍA"
            ? `<span class="cell-empty">(vacía)</span>`
            : `<select class="match-select ${row.isManual ? "manual-edited" : ""}" data-row="${row.row_number}">
                ${buildTargetOptions(row, all_targets)}
               </select>`;

        return `
          <tr>
            <td class="row-num">${row.row_number}</td>
            <td>${row.source === "" ? '<span class="cell-empty">(vacía)</span>' : escapeHtml(row.source)}</td>
            <td>${selectHtml}</td>
            <td class="score-cell">${escapeHtml(scoreLabel)}</td>
            <td><span class="badge ${badgeClass}">${escapeHtml(row.effectiveStatus)}</span></td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll(".match-select").forEach((sel) => {
      sel.addEventListener("change", (e) => {
        const rowNum = Number(e.target.dataset.row);
        const newTarget = e.target.value;
        const opt = e.target.selectedOptions[0];
        const rawScore = opt ? opt.dataset.score : "";
        const scoreVal = rawScore !== "" && rawScore !== undefined ? Number(rawScore) : null;

        maState.edits.set(rowNum, {
          target: newTarget,
          score: newTarget === "" ? 0 : scoreVal,
        });
        renderMatchStats();
        renderMatchTable();
      });
    });
  }

  document.getElementById("ma-copy-btn").addEventListener("click", () => {
    if (!maState.data) return;
    const includeHeaders = document.getElementById("ma-copy-headers").checked;
    const rows = getFilteredMatchRows();
    const tsvRows = [];
    if (includeHeaders) {
      tsvRows.push([maState.data.source_header, maState.data.target_header, "Similitud (%)", "Estado"]);
    }
    rows.forEach((row) => {
      const scoreText =
        row.effectiveStatus === "VACÍA"
          ? ""
          : row.effectiveScore !== null && row.effectiveScore !== undefined
          ? String(row.effectiveScore)
          : "Manual";
      tsvRows.push([row.source, row.effectiveTarget, scoreText, row.effectiveStatus]);
    });
    copyTableToExcel(tsvRows, "Vinculación de analitos");
  });

  document.getElementById("ma-copy-only-target-btn").addEventListener("click", () => {
    if (!maState.data) return;
    const includeHeaders = document.getElementById("ma-copy-headers").checked;
    const rows = getFilteredMatchRows();
    const tsvRows = [];
    if (includeHeaders) {
      tsvRows.push([maState.data.target_header]);
    }
    rows.forEach((row) => {
      tsvRows.push([row.effectiveTarget]);
    });
    copyTableToExcel(tsvRows, "Columna de equivalentes");
  });
})();
