# RelicScanner (Beta)

> **Estado: Beta.** El proyecto es funcional de extremo a extremo, aunque sigue en calibración continua (probado principalmente en Windows 11 a 1080p). Puedes ajustar idioma, monitor, tema visual y encuadre desde la pestaña **Configuración** o editando `config.json`.

Herramienta **100 % externa y pasiva** para Warframe en PC que ofrece tres ayudas en tiempo real sin tocar archivos internos, memoria ni procesos del juego:

1. **Precios de reliquias (`F10` / automático)**: lee tus recompensas (solo drops reales de reliquias: partes/planos Prime y drops Réquiem) al terminar una fisura y muestra su valor en platino (`pl`) y ducados (`duc`).
2. **Buscador rápido de mercado (`F9`)**: barra flotante sobre el juego para consultar cualquier ítem prime, mod o set en segundos.
3. **Overlay pasivo de Builds en el Arsenal (`F7`)**: detecta tu Warframe o arma en la pantalla de **Mejoras**, consulta builds recomendadas en Arsenyx, muestra variantes similares de arma y las proyecta alineadas según las polaridades de tus ranuras vacías.

---

## Principio de funcionamiento seguro

- **Solo observa píxeles en pantalla** mediante `mss`.
- **Atajos nativos de Windows** con `RegisterHotKey` (sin hooks globales ni inyección de teclas o clics).
- **Consultas HTTP públicas únicamente** a `api.warframe.market`, `api.arsenyx.com` y `browse.wf/warframe-public-export-plus`.
- **Overlays pasivos no intrusivos** (`WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT`): no roban el foco ni bloquean los clics dentro de Warframe.
- **Cero intrusión**: no lee `EE.log`, no accede a `Warframe.x64.exe`, no intercepta tráfico ni automatiza acciones del juego.

---

## Guía rápida de instalación (paso a paso)

### Antes de empezar (requisitos importantes)

1. **Sistema operativo**: Windows 10 o Windows 11.
2. **Modo de pantalla en Warframe**: ve a **Opciones → Pantalla / Video** y selecciona **Ventana sin bordes** (*Borderless Fullscreen*). En *Pantalla completa* exclusiva Windows no permite mostrar overlays encima del juego.
3. **Idioma de OCR (recomendado)**: si juegas en Español, asegúrate de tener instalado el paquete de idioma **Español** (y/o **Inglés**) en *Configuración de Windows → Hora e idioma → Idioma y región* para aprovechar `winocr` nativo. *(Si falta, RelicScanner incluye respaldo offline con `rapidocr`.)*

---

### Opción 1: Instalador de Windows (`RelicScanner-Setup-Beta.exe`)

Si descargas el instalador desde **Releases**:

1. Ejecuta `RelicScanner-Setup-Beta.exe`.
2. Sigue el asistente (**Siguiente → Instalar**).
3. Abre **RelicScanner** desde el Menú Inicio o el Escritorio.

En el primer arranque se crea `config.json` automáticamente y se abre la aplicación sin consola negra.

---

### Opción 2: Instalación desde el código fuente (paso a paso)

Ideal si quieres la versión más reciente del repositorio o ejecutarlo directo con Python.

#### 1. Instala Python 3.10 o superior

1. Descarga Python desde [python.org](https://www.python.org/downloads/).
2. Al abrir el instalador, **marca la casilla `Add python.exe to PATH`** en la parte inferior antes de pulsar **Install Now**.

#### 2. Descarga el proyecto

- **Con Git**:
  ```powershell
  git clone https://github.com/emagonza96-coder/RelicScanner.git
  cd RelicScanner
  ```
- **Sin Git**: en GitHub pulsa **Code → Download ZIP**, descomprime la carpeta donde prefieras (por ejemplo `Documents\RelicScanner`), ábrela, haz clic derecho en un espacio vacío y elige **Abrir en Terminal** (PowerShell).

#### 3. Crea el entorno e instala dependencias (solo la primera vez)

Copia y pega estas tres líneas en PowerShell dentro de la carpeta `RelicScanner`:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
.\.venv\Scripts\pip install -e .
```

#### 4. Abre RelicScanner cada vez que vayas a jugar

```powershell
# Ventana gráfica sin consola negra (recomendado):
.\.venv\Scripts\relicscanner-gui.exe
```

> **Consejo:** puedes crear un acceso directo en el Escritorio apuntando a `.\.venv\Scripts\relicscanner-gui.exe` dentro de tu carpeta `RelicScanner` para abrirlo con doble clic sin usar la terminal.

Si prefieres ejecutarlo desde consola (para ver logs o usar banderas CLI):

```powershell
.\.venv\Scripts\relicscanner.exe
```

---

## Cómo usarlo dentro de Warframe

### Atajos globales

| Atajo por defecto | Función | Cuándo usarlo |
| --- | --- | --- |
| **`F10`** | Captura y escaneo manual de reliquias | En la pantalla de recompensas de fisura (además, la detección automática vigila la pantalla a `4 Hz`). |
| **`F9`** | Buscador rápido flotante de precios | En cualquier momento para consultar platino y ducados de un ítem sin salir del juego (`Tab` autocompleta, `↑`/`↓` elige, `Enter` busca, `Esc` cierra). |
| **`F7`** | Overlay pasivo de Builds del Arsenal | En tu Arsenal, dentro de la pantalla **Mejoras** de un Warframe o arma. |

> **Pausa automática inteligente:** mientras el overlay de Builds (`F7`) o el buscador rápido (`F9`) estén abiertos, el escáner automático de reliquias se pausa temporalmente para ahorrar recursos y evitar falsas lecturas, y se reanuda al cerrarlos.

### Qué hace el Overlay de Builds (`F7`)

1. Abre la pantalla **Mejoras** de tu Warframe o arma en Warframe y pulsa **`F7`** (o **`Esc`** para cerrar/abrir según estado).
2. RelicScanner lee el título del ítem y su capacidad (`X/Y`), consulta builds en `api.arsenyx.com/builds` (mostrando el autor `por <autor>`) y abre un HUD compacto a la izquierda:
   - Incluye una **barra de búsqueda editable** con autocompletado dentro del mismo overlay (`Tab` / `Enter`) por si quieres corregir el nombre o buscar otro equipo al instante.
   - Si el equipo tiene **variantes similares** (ej. `Cedo` / `Cedo Prime`, `Plasmor Arca` / `Plasmor Arca Tenet`), muestra un mini scroll horizontal para cambiar entre ellas conservando tus polaridades.
   - Navega hasta **24 builds** con las teclas **`1`–`5`**, la rueda del ratón o la barra de desplazamiento.
   - Si la build tiene **variantes**, muévete entre ellas con los botones **`‹` / `›`** o haciendo scroll horizontal.
   - Cambia entre nombres de mods en **Español / Inglés** directamente desde el botón `Mods: ES/EN`.
   - Haz clic sobre cualquier mod del HUD para **copiar su nombre al portapapeles** y pegarlo en el buscador de mods de Warframe.
3. **Alineación por polaridad en tiempo real**:
   - Detecta automáticamente las polaridades de tus ranuras vacías (`Madurai`, `Vazarin`, `Naramon`, `Zenurik`, `Unairu`, `Penjaga`, `Umbra`).
   - Reacomoda los mods de la build para aprovechar tus polaridades positivas (`✓ Madurai · 7`) y muestra el **nombre de la polaridad** en cada ranura.
   - Si alguna ranura tuya tiene polaridad opuesta a la que necesita la build, muestra una alerta (`⚠`) indicando exactamente en qué ranuras hay polaridad negativa y el drenaje estimado.
   - Proyecta etiquetas transparentes (`click-through`) directamente sobre cada ranura de Warframe para guiarte visualmente sin estorbar.

### Ventana principal y bandeja del sistema

- **`Panel`**: estado en vivo del escáner, buscador integrado e historial reciente de consultas y recompensas.
- **`Builds`**: explorador completo de builds dentro de la aplicación (con créditos, notas y filtros) sin necesidad de estar en partida.
- **`Configuración`**: elige el monitor objetivo, prueba el encuadre visual (**Probar encuadre**), cambia los atajos, selecciona el idioma (`auto`, `es`, `en`) o ajusta el **Tema UI de Warframe** (`auto` o paleta manual) para optimizar la lectura OCR.
- **Cerrar (`X`)**: minimiza la aplicación a la **bandeja del sistema** (junto al reloj de Windows) para que siga funcionando en segundo plano; haz clic derecho en el icono para restaurar o salir por completo.
- **Actualizador integrado**: comprueba nuevas versiones en GitHub Releases al iniciar (o con el botón **Buscar actualización**), permite ver las notas de la versión y descarga/instala el nuevo instalador automáticamente si ejecutas la versión empaquetada (`.exe`).

---

## Solución rápida de problemas

- **No veo el overlay sobre Warframe**: confirma en el juego que usas **Ventana sin bordes** (*Borderless Fullscreen*) y verifica en **Configuración** que elegiste el monitor correcto.
- **No lee bien los nombres o dice que no detecta nada**:
  - Prueba en **Configuración** → **Probar encuadre** para comprobar las zonas capturadas.
  - Si juegas en Español y falta el OCR de Windows, instala el paquete de idioma Español en Windows o cambia `ocr_engine` a `"rapidocr"` en `config.json`.
  - Si usas un tema oscuro/claro muy contrastado en la interfaz del juego, prueba ajustar `ui_theme` en **Configuración**.
- **Un atajo (`F7`, `F9` o `F10`) choca con otro programa (Discord, NVIDIA, OBS)**: cámbialo por otra tecla (por ejemplo `F8`, `F11`) en **Configuración** o en `config.json`.

---

## Uso por línea de comandos (CLI)

Consulta puntual por consola sin abrir la interfaz gráfica:

```powershell
.\.venv\Scripts\relicscanner.exe --price "chasis lavos prime"
```

Opciones disponibles:

- `--config <ruta>`: usa un archivo de configuración distinto a `config.json`.
- `--full`: fuerza escaneo de captura completa según configuración.
- `--hotkey <tecla>`, `--search-hotkey <tecla>`, `--builds-hotkey <tecla>`: sobrescribe atajos de reliquias, buscador y builds.
- `--monitor <n>`: selecciona el índice de monitor (`1` = principal).
- `--players <auto|1|2|3|4>`: sobrescribe detección automática de cartas.
- `--language <auto|es|en>`: fuerza idioma de OCR y catálogo.
- `--ui-theme <auto|...>`: sobrescribe el tema visual de interfaz para calibración OCR.
- `--ocr <auto|winocr|rapidocr>`: elige el motor OCR.
- `--once`: captura y escanea una sola vez y termina.
- `--capture-only`: solo guarda la captura sin ejecutar OCR ni consulta de precios.
- `--scan-image [ruta.png]`: escanea una captura guardada (por defecto `captures/latest.png`).
- `--price <nombre>`: consulta un ítem puntual en consola.
- `--cli`: abre la consola clásica en terminal (`price`, `scan`, `help`, `quit`) en lugar de la ventana gráfica.
- `--no-auto-detect`, `--no-overlay`, `--no-console`, `--no-prices`: desactiva módulos individuales.
- `--show-overlay`: muestra el overlay incluso en `--once`, `--scan-image` o `--price`.
- `--list-monitors` / `--refresh-catalog`: lista monitores detectados o fuerza actualización de `cache/catalog.json`.

---

## Configuración (`config.json`)

| Clave | Valor por defecto | Descripción |
| --- | --- | --- |
| `hotkey` | `"F10"` | Atajo global para captura manual de reliquias |
| `search_hotkey` | `"F9"` | Atajo global para abrir/cerrar el buscador rápido |
| `builds_hotkey` | `"F7"` | Atajo global para el overlay pasivo de builds en Mejoras |
| `monitor` | `1` | Monitor objetivo (`1` = principal) |
| `players` | `"auto"` | Escuadra automática (`2`–`4`) o fija (`1`–`4`) |
| `language` | `"auto"` | Idioma de OCR y catálogo (`auto`, `es`, `en`) |
| `builds_language` | `"es"` | Idioma mostrado para mods y arcanos en builds (`es`, `en`) |
| `ui_theme` | `"auto"` | Tema de interfaz de Warframe para optimizar OCR (`auto` o tema específico) |
| `builds_cache_ttl_s` | `1800` | Tiempo de caché local en segundos para consultas de builds |
| `auto_check_updates` | `true` | Comprueba nuevas versiones en GitHub Releases al iniciar |
| `max_captures` | `20` | Límite de capturas PNG rotativas en `captures/` |
| `ocr_engine` | `"auto"` | Motor OCR (`auto`, `winocr`, `rapidocr`) |
| `overlay` | `top-right`, `8`s | Esquina para vista compacta y duración |
| `auto_detect` | `enabled: true`, `4 Hz`, `15s` | Vigilancia automática de reliquias y enfriamiento entre capturas |

---

## Compilar el `.exe` y el instalador (`Setup.exe`)

Si deseas generar tu propio ejecutable portátil o instalador (requiere Inno Setup `iscc` para el `.exe` de instalación):

```powershell
.\.venv\Scripts\pip install -e .[build]
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean packaging\RelicScanner.spec
iscc packaging\RelicScanner.iss
```

---

## Estructura del proyecto

- `relicscanner/builds/`: cliente de Arsenyx, catálogo ES/EN (PublicExport), detector/alineador de polaridades y OCR de pantalla de Mejoras.
- `relicscanner/capture/`: captura de pantalla DPI-aware, rotación de capturas, detector automático y atajos globales.
- `relicscanner/core/`: configuración, registro modular, actualizador (`updater.py`), pipeline de escaneo y sesión (`runtime.py`).
- `relicscanner/layout/`: cálculo de ranuras `1p`–`4p` y métricas compartidas de cartas.
- `relicscanner/ocr/`: preprocesado multi-tema y motores OCR (`winocr`, `rapidocr`).
- `relicscanner/matching/`: catálogo bilingüe, normalización y sugerencias difusas/por prefijo.
- `relicscanner/market/`: cliente HTTP con rate limit, estadísticas 48h/7d, precios en vivo y ducados.
- `relicscanner/ui/`: ventana principal (`Panel`, `Builds`, `Configuración`), HUD y overlay de builds, overlay de reliquias, buscador flotante, bandeja del sistema (`win_tray.py`) y consola.
- `packaging/`: configuración de empaquetado (`RelicScanner.spec` y `RelicScanner.iss`).
- `assets/`: icono de la aplicación (`relicscanner.ico`).
- `tests/`: suite de pruebas unitarias e integración.

---

## Pruebas

```powershell
.\.venv\Scripts\pip install -e .[dev]
.\.venv\Scripts\pytest.exe -v
```
