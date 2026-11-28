# RelicScanner (Beta)

> **Estado: Beta.** El proyecto es funcional de extremo a extremo, pero sigue en fase de pruebas y calibración (probado principalmente en Windows 11 a 1080p). Puede requerir ajustes en `config.json` o desde el panel visual de **Configuración** según tu resolución, escala de pantalla o idioma.

Herramienta **100 % externa y pasiva** para consultar en tiempo real el valor en platino (`pl`) y ducados (`duc`) de recompensas de reliquias en Warframe para PC, sin tocar ni leer archivos internos, memoria ni procesos del juego.

## Principio de funcionamiento seguro

- **Solo observa píxeles en pantalla** mediante `mss`.
- **Atajos nativos** con `RegisterHotKey` en Windows (sin hooks globales ni inyección de teclas).
- **Consultas HTTP públicas** a `api.warframe.market`.
- **Overlay transparente no intrusivo** (`WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT`) que no roba el foco ni bloquea clics del juego.
- **No lee** `EE.log`, **no accede** a `Warframe.x64.exe` ni **intercepta** tráfico de red.

## Qué incluye esta Beta

- **Aplicación de escritorio sin consola negra**: ventana principal oscura con estado en vivo, buscador integrado, historial de sesión, asistente visual de **Configuración / Encuadre** y minimizado normal a la barra de tareas.
- **Detección automática y captura manual (`F10`)**: vigila la franja inferior de recompensas (`4 Hz`, `players: "auto"` para `2p`–`4p` con respaldo `1p` en *Misión Completada*) y guarda hasta `max_captures` capturas recientes con rotación automática.
- **Buscador rápido flotante (`F9`)**: abre una barra de búsqueda sobre la pantalla (incluso sobre el juego en modo *Sin bordes*) con sugerencias en vivo mientras escribes, `Tab` para autocompletar, `↑`/`↓` para elegir, `Enter` para consultar y `Esc` para cerrar.
- **OCR adaptable y catálogo bilingüe (ES/EN)**: preprocesado multi-estrategia tolerante a distintos temas de interfaz, motor `winocr` con respaldo `rapidocr` y catálogo fusionado de `api.warframe.market/v2/items`.
- **Precios realistas y ducados**: prioriza promedios de ventas cerradas (`48h` / `7d`) frente a órdenes activas (`mín` en vivo), añade valor en ducados y respeta caché local + límite de peticiones.
- **Overlay integrado**: tarjetas alineadas bajo cada recompensa en escuadras (`2p`–`4p`) o panel compacto en esquina (`1p` y consultas manuales), destacando la mejor opción.
- **Modo consola opcional (`--cli`)**: ejecuta en terminal clásica con comandos `price <nombre>` (`Tab` autocompleta y sugerencias `1`..`5`), `scan`, `help` y `quit`.

## Requisitos (Windows 10/11)

- Idiomas de OCR en Windows instalados según tu juego (recomendado Español y/o Inglés para `winocr`; incluye respaldo `rapidocr` offline).
- **Python 3.10+** únicamente si instalas desde el código fuente.

## Instalación y uso

### Opción 1: Instalador Windows (`RelicScanner-Setup-Beta.exe`)

Ejecuta `RelicScanner-Setup-Beta.exe` para instalar la aplicación con accesos directos en el Menú Inicio y Escritorio. Al iniciar por primera vez crea `config.json` automáticamente y abre la ventana gráfica sin consola negra.

### Opción 2: Descargando o clonando el repositorio

```powershell
git clone https://github.com/emagonza96-coder/RelicScanner.git
cd RelicScanner
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
.\.venv\Scripts\pip install -e .
```

Después puedes abrirlo directamente:

```powershell
# Ventana gráfica sin consola negra:
.\.venv\Scripts\relicscanner-gui.exe

# O desde terminal (también acepta --cli, --price, --once, --scan-image):
.\.venv\Scripts\relicscanner.exe
```

Consulta puntual por consola sin abrir la app:

```powershell
.\.venv\Scripts\relicscanner.exe --price "chasis lavos prime"
```

Opciones útiles de CLI:

- `--once`: captura y escanea una sola vez y termina.
- `--scan-image [ruta.png]`: escanea una captura guardada (por defecto `captures/latest.png`).
- `--players <auto|1|2|3|4>` y `--language <auto|es|en>`: sobrescribe detección de cartas o idioma.
- `--cli`: abre la consola clásica en terminal en lugar de la ventana gráfica principal.
- `--no-auto-detect`, `--no-overlay`, `--no-console`, `--no-prices`: desactiva módulos individuales.
- `--show-overlay`: muestra el overlay incluso en `--once`, `--scan-image` o `--price`.
- `--list-monitors` / `--refresh-catalog`: lista monitores o fuerza actualización de `cache/catalog.json`.

### Compilar el `.exe` y el instalador (`Setup.exe`)

```powershell
.\.venv\Scripts\pip install -e .[build]
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean packaging\RelicScanner.spec
iscc packaging\RelicScanner.iss
```

## Configuración (`config.json`)

| Clave | Valor por defecto | Descripción |
| --- | --- | --- |
| `hotkey` | `"F10"` | Atajo global para captura manual |
| `search_hotkey` | `"F9"` | Atajo global para abrir/cerrar el buscador flotante |
| `monitor` | `1` | Monitor objetivo (`1` = principal) |
| `players` | `"auto"` | Escuadra automática (`2`–`4`) o fija (`1`–`4`) |
| `language` | `"auto"` | Idioma de OCR y catálogo (`auto`, `es`, `en`) |
| `max_captures` | `20` | Límite de capturas PNG rotativas en `captures/` |
| `ocr_engine` | `"auto"` | Motor OCR (`auto`, `winocr`, `rapidocr`) |
| `overlay` | `top-right`, `8`s | Esquina para vista compacta y duración |
| `auto_detect` | `enabled: true`, `4 Hz`, `15s` | Vigilancia automática y enfriamiento entre capturas |

## Estructura del proyecto

- `relicscanner/capture/`: captura de pantalla DPI-aware, rotación, detector automático y atajos.
- `relicscanner/core/`: configuración, registro modular, pipeline de escaneo y sesión (`runtime.py`).
- `relicscanner/layout/`: cálculo de ranuras `1p`–`4p` y métricas compartidas de cartas.
- `relicscanner/ocr/`: preprocesado multi-tema y motores OCR (`winocr`, `rapidocr`).
- `relicscanner/matching/`: catálogo bilingüe, normalización y sugerencias difusas/por prefijo.
- `relicscanner/market/`: cliente HTTP con rate limit, estadísticas 48h/7d, precios en vivo y ducados.
- `relicscanner/ui/`: ventana principal, panel visual de ajustes, buscador flotante, overlay y consola.
- `packaging/`: configuración de empaquetado (`RelicScanner.spec` y `RelicScanner.iss`).
- `assets/`: icono de la aplicación (`relicscanner.ico`).
- `tests/`: suite de pruebas unitarias e integración (`.\.venv\Scripts\pip install -e .[dev]` + `pytest`).

## Pruebas

```powershell
.\.venv\Scripts\pip install -e .[dev]
.\.venv\Scripts\pytest.exe -v
```
