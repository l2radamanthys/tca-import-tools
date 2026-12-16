# tca-import-tools

Suite web local en Python (FastAPI) para agilizar tareas repetitivas con datos pegados desde Excel.

## Herramientas incluidas

1. **Comparar Columnas** (`/comparar-columnas`): Pegá 2 o más columnas desde Excel y verificá fila por fila si todas las celdas coinciden, con opciones para ignorar mayúsculas, acentos, espacios, formatos numéricos (`1,5` = `1.50`) y celdas vacías.
2. **Vincular Analitos** (`/vincular-analitos`): Empareja una lista de nombres de analitos contra un listado de referencia usando similitud aproximada (`rapidfuzz`), umbral ajustable, prevención opcional de duplicados (1 a 1) y corrección manual por fila.
3. **Ordenar Analitos** (`/ordenar-analitos`): Reordena las filas de una tabla pegada desde Excel usando el orden de una columna de analitos de referencia, mostrando de forma informativa qué filas se movieron (sin incluir ese dato al copiar el resultado ordenado a Excel).

Todas las herramientas incluyen un botón **Copiar resultados al portapapeles** en formato tabular (TSV) listo para pegar directo en Excel con `Ctrl+V`.

## Requisitos

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- `make` (opcional, para los atajos del `Makefile`)

## Uso rápido

```bash
# Instalar dependencias
make install

# Iniciar el servidor local
make run
```

En Windows (sin `make`):

```bat
:: Instalar dependencias
uv sync

:: Iniciar el servidor local
run.bat
```

En PowerShell, ejecutalo como `.\run.bat`. Luego abrí `http://127.0.0.1:5001` en tu navegador. Podés cambiar el puerto con:

```bash
make run PORT=8080
```

O en Windows:

```bat
run.bat 8080
:: o
run.bat PORT=8080
```

## Pruebas

```bash
make test
```

## Estructura del proyecto

```text
.
├── Makefile
├── run.bat                      # Comando para iniciar el servidor local en Windows
├── pyproject.toml
├── app/
│   ├── main.py                  # Entrada FastAPI y registro de herramientas
│   ├── core/
│   │   ├── parsing.py           # Parseo TSV de Excel y normalización de texto/números
│   │   └── registry.py          # Registro modular de herramientas
│   ├── tools/
│   │   ├── compare_columns.py   # Herramienta 1: Comparar columnas fila por fila
│   │   ├── match_analytes.py    # Herramienta 2: Vincular analitos (fuzzy + manual)
│   │   └── order_analytes.py    # Herramienta 3: Ordenar filas según columna de analitos
│   └── static/
│       ├── index.html
│       ├── styles.css
│       └── app.js               # Interfaz web y copia TSV al portapapeles
└── tests/
    └── test_tools.py
```

## Cómo agregar nuevas herramientas a futuro

1. Creá un nuevo archivo en `app/tools/mi_herramienta.py` con un `APIRouter` y registralo usando `registry.register(ToolMetadata(..., path="/mi-herramienta"), router)`.
2. Importá el módulo en `app/main.py` para que se registre automáticamente su API y su ruta web `/mi-herramienta`.
3. Agregá el enlace `<a class="nav-item" href="/mi-herramienta" data-tool="mi-herramienta">` en la barra lateral y el panel en `app/static/index.html`, y su lógica en `app/static/app.js` reutilizando `copyTableToExcel`.
