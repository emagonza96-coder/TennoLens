# RelicScanner (Beta)

> **Estado: Beta.** El proyecto es funcional de extremo a extremo, pero sigue en fase de pruebas y calibración (probado principalmente en Windows 11 a 1080p). Puede requerir ajustes en `config.json` según tu resolución, escala de pantalla o idioma.

Herramienta **100 % externa y pasiva** para consultar en tiempo real el valor en platino (`pl`) y ducados (`duc`) de recompensas de reliquias en Warframe para PC, sin tocar ni leer archivos internos, memoria ni procesos del juego.

## Principio de funcionamiento seguro

- **Solo observa píxeles en pantalla** mediante `mss`.
- **Atajos nativos** con `RegisterHotKey` en Windows (sin hooks globales ni inyección de teclas).
- **Consultas HTTP públicas** a `api.warframe.market`.
- **Overlay transparente no intrusivo** (`WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT`) que no roba el foco ni bloquea clics del juego.
- **No lee** `EE.log`, **no accede** a `Warframe.x64.exe` ni **intercepta** tráfico de red.

## Qué incluye esta Beta

- **Detección automática y captura manual (`F10`)**: vigila la franja inferior de recompensas (`4 Hz`, `players: "auto"` para `2p`–`4p` con respaldo `1p` en *Misión Completada*) y guarda hasta `max_captures` capturas recientes con rotación automática.
- **Buscador rápido flotante (`F9`)**: abre una barra de búsqueda sobre la pantalla (incluso sobre el juego en modo *Sin bordes*) con sugerencias en vivo mientras escribes, `Tab` para autocompletar, `↑`/`↓` para elegir, `Enter` para consultar y `Esc` para cerrar.
- **OCR adaptable y catálogo bilingüe (ES/EN)**: preprocesado multi-estrategia tolerante a distintos temas de interfaz, motor `winocr` con respaldo `rapidocr` y catálogo fusionado de `api.warframe.market/v2/items`.
- **Precios realistas y ducados**: prioriza promedios de ventas cerradas (`48h` / `7d`) frente a órdenes activas (`mín` en vivo), añade valor en ducados y respeta caché local + límite de peticiones.
- **Overlay integrado**: tarjetas alineadas bajo cada recompensa en escuadras (`2p`–`4p`) o panel compacto en esquina (`1p` y consultas manuales), destacando la mejor opción.
- **Consola interactiva (`relic>`)**:
  - `price <nombre>`: consulta precios en español o inglés y actualiza el overlay (solo disponible en terminal interactiva).
  - Autocompletado con `Tab`, historial con flechas `↑`/`↓` y sugerencias numeradas (`1`..`5`) tolerantes a abreviaturas o errores de escritura.
  - `scan`, `help` y `quit` / `exit`.

## Requisitos e instalación (Windows 10/11)

- Python **3.10+**
- Idiomas de OCR en Windows instalados según tu juego (recomendado Español y/o Inglés para `winocr`).

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

## Uso rápido

### Opción 1: Ejecutable (`RelicScanner.exe`)

Si compilaste el ejecutable, abre directamente `dist\RelicScanner\RelicScanner.exe` (asegúrate de conservar `config.json` en la misma carpeta) o ejecútalo desde terminal con cualquier parámetro CLI:

```powershell
.\dist\RelicScanner\RelicScanner.exe
```

Para recompilar el ejecutable portátil (`--onedir`) tras cambios:

```powershell
.\.venv\Scripts\pip install pyinstaller
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean RelicScanner.spec
Copy-Item config.json dist\RelicScanner\config.json -Force
```

### Opción 2: Desde Python (`.venv`)

Modo completo (detección automática + `F10` + overlay + consola interactiva):

```powershell
.\.venv\Scripts\python.exe -m relicscanner.main
```

Consulta puntual por consola sin iniciar captura ni overlay:

```powershell
.\.venv\Scripts\python.exe -m relicscanner.main --price "chasis lavos prime"
```

Otras opciones útiles:

- `--once`: captura y escanea una sola vez y termina.
- `--scan-image [ruta.png]`: escanea una captura guardada (por defecto `captures/latest.png`).
- `--players <auto|1|2|3|4>` y `--language <auto|es|en>`: sobrescribe detección de cartas o idioma.
- `--no-auto-detect`, `--no-overlay`, `--no-console`, `--no-prices`: desactiva módulos individuales.
- `--show-overlay`: muestra el overlay incluso en `--once`, `--scan-image` o `--price`.
- `--list-monitors` / `--refresh-catalog`: lista monitores o fuerza actualización de `cache/catalog.json`.

## Configuración (`config.json`)

| Clave | Valor por defecto | Descripción |
| --- | --- | --- |
| `hotkey` | `"F10"` | Atajo global para captura manual |
| `search_hotkey` | `"F9"` | Atajo global para abrir/cerrar el buscador flotante |
| `monitor` | `1` | Monitor objetivo (`1` = principal) |
| `players` | `"auto"` | Escuadra automática (`2`–`4`) o fija (`1`–`4`) |
| `language` | `"auto"` | Idioma de OCR y catálogo (`auto`, `es`, `en`) |
| `max_captures` | `20` | Límite de capturas PNG rotativas en `captures/` |
| `ocr_engine` | `"auto"` | Motor OCR (`auto`, `winocr`, `rapidocr`, `easyocr`) |
| `overlay` | `top-right`, `8`s | Esquina para vista compacta y duración |
| `auto_detect` | `enabled: true`, `4 Hz`, `15s` | Vigilancia automática y enfriamiento entre capturas |

## Estructura del proyecto

- `relicscanner/capture/`: captura de pantalla DPI-aware, rotación, detector automático y atajos.
- `relicscanner/layout/`: cálculo de ranuras `1p`–`4p`.
- `relicscanner/ocr/`: preprocesado multi-tema y motores OCR.
- `relicscanner/matching/`: catálogo bilingüe, normalización y sugerencias difusas/por prefijo.
- `relicscanner/market/`: cliente HTTP con rate limit, estadísticas 48h/7d, precios en vivo y ducados.
- `relicscanner/ui/`: overlay click-through y consola interactiva con autocompletado.
- `relicscanner/core/`: configuración, registro modular y pipelines.
- `tests/`: suite de pruebas unitarias e integración (`.\.venv\Scripts\python.exe -m pytest`).

## Pruebas

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
