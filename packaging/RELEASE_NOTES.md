## TennoLens Beta v0.4.2

Herramienta **100 % externa y pasiva** para Warframe en PC (sin leer memoria, `EE.log` ni simular clics o teclas).

### Novedades y correcciones
- **Actualizador sin bloqueos**:
  - TennoLens ahora cierra por completo la ventana, bandeja e hilos antes de lanzar el instalador, y el paquete usa `CloseApplications=force` + `/FORCECLOSEAPPLICATIONS` para evitar el error *"no pudo cerrar de forma automática todas las aplicaciones"*.
- **Interfaz oscura unificada**:
  - Barra de título nativa oscura (`#171F2E`) acorde a la app en Windows 10/11, barra de acciones superior integrada y desplegables (`Tema UI` / `Configuración`) oscuros sin bordes blancos.
  - Botón **Buscar act.** limpio sin símbolo `↻`.
- **Correcciones de interacción (auditoría completa)**:
  - Ocultado el botón redundante **Minimizar** cuando la bandeja del sistema está activa.
  - Al cambiar de pestaña fuera de `Configuración` se cancela automáticamente cualquier captura de tecla (`Tecla...`) pendiente.
  - Manejo seguro de errores de red en la búsqueda manual de `Panel`, navegación con teclado/clic simple en `Builds`, validación de `Cap:`, scroll idempotente sin aceleración acumulada y descarte de resultados tardíos tras cerrar el HUD `F7`.

### Instalación / Actualización
1. Descarga **`TennoLens-Setup-Beta.exe`** adjunto abajo (o pulsa **Actualizar** dentro de la app si ya tienes una versión previa instalada).
2. Ejecútalo y sigue el asistente (*Siguiente → Instalar*).
