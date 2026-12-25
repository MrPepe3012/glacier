# Blizzard Studio

Hub de herramientas de escritorio para Minecraft (Windows). Servidor Python 3.12 de biblioteca estándar en 127.0.0.1, ventana de Edge `--app`, HTML/CSS/JS sin framework ni compilación y motor de análisis en Rust.

Responda siempre en español profesional y elocuente. La interfaz y los comentarios también están en español.

## Lectura

- `docs/GUIA.md`: instalación, uso, arquitectura, cómo añadir herramientas y protocolo de mensajes.
- `docs/superpowers/specs/2026-12-24-blizzard-design.md`: diseño aprobado y criterios de aceptación.

## Reglas acordadas

- Los proyectos de origen, Sound Studio (`mc-sound-studio-main`) y `audio-framework`, solo se leen. No se modifican desde aquí.
- Las pruebas usan packs temporales y `BLIZZARD_DATA`, nunca proyectos ni configuración reales.
- Nada se escribe en un pack hasta que se pulsa Guardar o Añadir. Un mapa existente no se sobrescribe sin confirmación si cambió en el disco.
- El `.json` debe ser idéntico byte a byte al del editor original. Por eso lo genera el motor de Rust: no lo serialice en Python ni en JavaScript.
- Abrir y guardar un mapa sin tocarlo no puede alterarlo. Solo Reanalizar cambia su intensidad.
- Un `.ogg` que comparte otro sonido no se borra.
- El repositorio y su carpeta se llaman `blizzard-studio`, en minúsculas; «Blizzard Studio» es el nombre visible. Hasta el 25 de diciembre de 2026 se llamó «Blizzard». No lo confunda con BlizzardMod, el mod de Minecraft, que es otro proyecto.
- Los nombres internos conservan `blizzard` a propósito: el paquete de Python, `BLIZZARD_*`, `X-Blizzard`, `blizzard-engine` y `%LOCALAPPDATA%\Blizzard`. No los renombre.
- No añada dependencias sin aprobación.

## Trabajo habitual

- Pruebas: `python -W ignore -m unittest discover -s tests` y `node --test tests/model.test.mjs`. Necesitan `../audio-framework`.
- Motor: `engine/build.ps1`; `bin/blizzard-engine.exe` se versiona para que no haga falta Rust.
- Los cambios de interfaz se comprueban en un navegador real, en temas claro y oscuro: `BLIZZARD_NO_WINDOW=1` y `BLIZZARD_PORT`.
- Todo `POST` exige la cabecera `X-Blizzard: 1`; `api()` de `web/common.js` la añade.
- Una herramienta sin `web/index.html` se marca con error y sus rutas responden 404.
- Los selectores de archivos son ventanas nativas de Windows: no los active desde pruebas automáticas.

## Estado (24 de diciembre de 2026)

Terminadas Músicas y Mapas de audio, con los criterios de aceptación comprobados. Arrastrar un evento entre 5 000 visibles cuesta unos 12 ms por fotograma; mantenga el dibujo agrupado de `timeline.js`.

Sin comprobar: una descarga real de YouTube desde Blizzard Studio. La lógica procede de Sound Studio; se probó el resto del flujo con audios locales.
