## TennoLens Beta v0.4.1

Herramienta **100 % externa y pasiva** para Warframe en PC (sin leer memoria, `EE.log` ni simular clics o teclas).

### Corrección crítica (Hotfix)
- **Overlay de reliquias (`F10` / detección automática 2–4 recompensas)**: corregido el fallo de maquetación en Tkinter por el cual el contenedor de tarjetas quedaba colapsado a 1 px de altura y solo se veía la cabecera y la barra de tiempo; ahora todas las tarjetas muestran su altura completa con badges, nombre, precio en platino, ducados y resumen `V:` / `C:`.

### Novedades de la serie v0.4.x
- **Rediseño visual completo (`F10` / Automático, `F9`, `F7`, `Panel`, `Builds` y `Configuración`)**:
  - **Overlay de reliquias (`F10` / modo automático 2–4 jugadores)**: nueva cabecera compacta con el mejor ítem en platino y contador regresivo, badges de decisión rápida (`★ MEJOR` platino, `◆ DUC` cuando otra pieza rinde más ducados, `~ DUDOSO`, `NO COMERC.`), mini resumen `V:` / `C:` de vendedores y compradores activos sin peticiones extra, y barra dorada de auto-ocultado.
  - **Libro de órdenes en `F9`, `Panel` y terminal `--cli`**: muestra el precio realista + ducados arriba y debajo dos filas con las ofertas ingame más recientes de **Vendedores** (`sell`) y **Compradores** (`buy`).
  - **HUD de Builds (`F7`) y pestaña `Builds`**: `F7` ahora funciona como *toggle* real (abre y escanea, o cierra si ya está abierto), añade botón `↻` para re-escanear y selector `ES`/`EN` unificado en cabecera tanto en lista Top como en detalle; la pestaña de escritorio incorpora barra horizontal de **Variantes** e interfaz con `SlimScrollbar` oscuro/dorado y desplazamiento con rueda.
  - **`Configuración` y `Panel` mejorados**: formulario desplazable con barra de guardado fija, casilla para buscar actualizaciones al iniciar, captura de atajos segura (cancela con `Esc` o al perder foco), navegación con `↑`/`↓` y clic simple en sugerencias, botón `↻ Buscar act.` en cabecera y avisos de actualización desde la bandeja del sistema.

### Instalación / Actualización
1. Descarga **`TennoLens-Setup-Beta.exe`** adjunto abajo (o pulsa **Actualizar** dentro de la app si ya tienes `v0.3.0-beta` instalada).
2. Ejecútalo y sigue el asistente (*Siguiente → Instalar*).
