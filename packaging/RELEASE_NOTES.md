## RelicScanner Beta v0.3.0

Herramienta **100 % externa y pasiva** para Warframe en PC (sin leer memoria, `EE.log` ni simular clics o teclas).

### Novedades
- **Actualizador integrado desde la app (`v0.3.0-beta`)**:
  - Comprobación automática en segundo plano contra **GitHub Releases** y botón **Buscar actualización** en el pie de ventana.
  - Visor de notas de la versión y descarga + instalación automática silenciosa para usuarios del instalador `.exe` (conservando configuración y cerrando/relanzando la app limpiamente).
- **Búsqueda editable y variantes de arma dentro del overlay (`F7`)**:
  - Mantiene el escaneo automático al abrir `F7`, e incluye una barra de búsqueda editable con sugerencias en vivo (`Tab` / `Enter` / clic) para corregir o buscar cualquier equipo sin salir del overlay.
  - Detecta automáticamente **variantes de la misma familia** (ej. `Cedo` / `Cedo Prime`, `Plasmor Arca` / `Plasmor Arca Tenet`, `Hek` / `Kuva` / `Vaykor`) con **mini scroll horizontal de botones**, manteniendo tus polaridades y capacidad detectadas al cambiar entre variantes.

### Correcciones de bugs (Fixes)
- **Reconocimiento en pantalla de Mejoras (`F7`)**:
  - Corregido el bug donde lecturas parciales (`"PRIME"`, `"TENET"`) se aceptaban por error como `Acceltra Prime` o `Tenet Agendus`; ahora se exige un token base real, se limpian badges/sufijos de adversario (`TENET/KUVA/CODA DE ...`) y se priorizan recortes a escala `2x`.
  - Corregido un bloqueo mutuo (*deadlock*) en `WindowsOcrEngine` cuando `ocr_engine` estaba fijado en `"winocr"` al consultar idiomas desde el hilo de trabajo.
- **Filtro estricto de drops de reliquias en el escáner automático**:
  - El escáner de recompensas (`auto` y `F10`) ahora solo reconoce **partes/planos Prime** y **drops de reliquias Réquiem** (`Fass`, `Jahu`, `Khra`, `Lohk`, `Netra`, `Ris`, `Vome`, `Xata`, `Oull`, `Estrella Ayatan Ámbar`, `Plano de Forma`, `Plano de Adaptador Exilus de Arma` y `Fragmento de Agrietado`).
  - Evita falsas activaciones y popups de precios sobre mods (`Flujo Prime`, `Destrozar Prime`, etc.) en la pantalla de mods/Mejoras, manteniendo el catálogo completo disponible en el buscador rápido (`F9`).

### Instalación / Actualización
1. Descarga **`RelicScanner-Setup-Beta.exe`** adjunto abajo (o pulsa **Actualizar** dentro de la app si ya tienes `v0.2.0-beta` o superior).
2. Ejecútalo y sigue el asistente (*Siguiente → Instalar*).
