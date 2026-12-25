# Guía de Blizzard Studio

1. [Continuar en otro equipo](#1-continuar-en-otro-equipo)
2. [Usar la aplicación](#2-usar-la-aplicación)
3. [Cómo está hecha](#3-cómo-está-hecha)
4. [Añadir una herramienta](#4-añadir-una-herramienta)
5. [Probar los cambios](#5-probar-los-cambios)
6. [Recompilar el motor](#6-recompilar-el-motor)
7. [Guardar y sincronizar el trabajo](#7-guardar-y-sincronizar-el-trabajo)
8. [Problemas frecuentes](#8-problemas-frecuentes)

## 1. Continuar en otro equipo

La cuenta de Claude y la de GitHub son independientes. Puede usar otra cuenta de Claude sin cambiar nada, pero el equipo necesita acceso a estos dos repositorios privados:

- `MrPepe3012/blizzard-studio`: esta aplicación.
- `MrPepe3012/audio-framework`: sus audios y mapas de muestra se usan en las pruebas, y su código, al recompilar el motor. Para usar Blizzard Studio no hace falta.

Lo más sencillo es iniciar sesión con la misma cuenta de GitHub. Si prefiere otra, invítela en cada repositorio, desde *Settings → Collaborators*.

### Paso 1. Instalar los programas

Ejecute cada orden en PowerShell:

```powershell
winget install -e --id Git.Git
```
```powershell
winget install -e --id GitHub.cli
```
```powershell
winget install -e --id Python.Python.3.12
```
```powershell
winget install -e --id Gyan.FFmpeg
```
```powershell
winget install -e --id yt-dlp.yt-dlp
```
```powershell
winget install -e --id OpenJS.NodeJS.LTS
```

Node solo se usa en las pruebas del editor. La ventana utiliza Microsoft Edge, incluido en Windows. Al terminar, **cierre PowerShell y ábralo de nuevo** para que reconozca los programas.

### Paso 2. Descargar los repositorios

Las dos carpetas deben quedar **una junto a la otra**, con estos nombres:

```text
IdeaProjects/
├── audio-framework/
└── blizzard-studio/
```

```powershell
gh auth login
```
```powershell
mkdir "$HOME\IdeaProjects" -Force; cd "$HOME\IdeaProjects"
```
```powershell
gh repo clone MrPepe3012/blizzard-studio
```
```powershell
gh repo clone MrPepe3012/audio-framework
```

### Paso 3. Comprobar que funciona

Haga doble clic en `BlizzardStudio.pyw`. Al pie de la barra lateral debe leerse «Todo listo»; si falta algún programa, ahí aparece cuál y cómo instalarlo.

### Paso 4. Abrirla con Claude

En la aplicación de escritorio de Claude, pestaña **Code**, inicie una sesión en la carpeta `blizzard-studio`. Claude leerá [CLAUDE.md](../CLAUDE.md), que contiene las decisiones, las reglas y el estado del proyecto. Para empezar puede escribirle:

> Lee CLAUDE.md y docs/GUIA.md, ejecuta las pruebas y dime en qué estado está Blizzard Studio. Después quiero añadir…

### Qué no viaja con el repositorio

| No se copia | Qué hacer |
|---|---|
| Las conversaciones y la memoria de Claude | Nada: lo esencial está en `CLAUDE.md` |
| Sus instrucciones personales, `%USERPROFILE%\.claude\CLAUDE.md` | Copie ese archivo a la misma ruta del otro equipo si quiere conservarlas |
| Sus resource packs y mods | Cópielos o descárguelos aparte |
| La lista de recientes, en `%LOCALAPPDATA%\Blizzard` | Se rellena sola al usar la aplicación |

## 2. Usar la aplicación

### Músicas

1. Pegue el enlace de YouTube y pulse **Cargar**.
2. Elija el **destino**: carpeta de resource pack, `.zip` o proyecto de mod.
3. Escriba el nombre del sonido y ajuste canales, carga y subtítulo.
4. Añádalo. Blizzard Studio guarda el `.ogg` y actualiza `sounds.json`.
5. Si va a usarlo con audio-framework, pulse **Crear su mapa de audio**.

Si dos sonidos comparten un mismo `.ogg`, borrar o reemplazar uno no afecta al otro.

### Mapas de audio

La lista muestra cada sonido del destino con el estado de su mapa:

| Estado | Significado |
|---|---|
| Sin mapa | Todavía no existe |
| Listo | Corresponde al audio actual |
| Desactualizado | El audio cambió después de crear el mapa |
| Con errores | El `.json` no es válido; se indica el motivo |

Para crear un mapa:

1. Pulse **Crear mapa**. Blizzard Studio analiza el audio y propone momentos destacados.
2. Escriba la **etiqueta** que quiera, por ejemplo `bell`, y acepte las sugerencias una a una o todas a la vez.
3. Añada, mueva o elimine eventos en la línea de tiempo o en la tabla.
4. Pulse **Guardar**. El archivo queda en `assets/<namespace>/audio_maps/<ruta>.json`.

Nada se escribe hasta que guarda. Si el audio cambió, **Reanalizar** actualiza la intensidad y conserva sus eventos.

También puede abrir un `.ogg`, `.wav` o `.json` suelto con los botones superiores o arrastrándolo a la ventana.

### Atajos

| Tecla o gesto | Acción |
|---|---|
| Rueda | Zoom |
| Mayús + rueda, o botón central | Desplazarse |
| Doble clic | Añadir un evento o aceptar una sugerencia |
| Arrastrar un evento | Moverlo |
| Espacio / Inicio | Reproducir o pausar / volver al principio |
| E / A / Supr | Añadir evento / aceptar sugerencia / eliminar evento |
| ← → | Mover el evento 1 ms, o 10 ms con Mayús |
| Ctrl + Z / Ctrl + Y | Deshacer / rehacer |
| Ctrl + S / Ctrl + Mayús + S | Guardar / guardar una copia |

## 3. Cómo está hecha

Un servidor en Python, accesible solo desde su equipo, muestra cada herramienta en una ventana de Edge. No hay dependencias de Python que instalar ni paso de compilación para la interfaz: basta con editar un archivo y reiniciar Blizzard Studio.

| Ruta | Contenido |
|---|---|
| `BlizzardStudio.pyw` | Punto de entrada |
| `blizzard/app.py` | Arranque, ventana y cierre |
| `blizzard/server.py` | Servidor, rutas comunes y carga de herramientas |
| `blizzard/targets.py` | Lectura y escritura de packs, `.zip` y mods |
| `blizzard/core.py` | Configuración, errores y escritura segura |
| `web/` | Marco: inicio, barra lateral, tema (`theme.css`) y piezas comunes (`ui.css`, `common.js`) |
| `tools/musicas/`, `tools/mapas/` | Las herramientas |
| `engine/`, `bin/` | Motor de análisis en Rust y su ejecutable |
| `tests/` | Pruebas |

En el editor de mapas, `model.js` contiene la edición, `view.js` el zoom, `timeline.js` el dibujo y `app.js` une todo.

## 4. Añadir una herramienta

Cree una carpeta en `tools/`, con un nombre en minúsculas. Ejemplo mínimo, `tools/notas/`:

**`tool.json`**

```json
{
  "name": "Notas",
  "description": "Apuntes de cada proyecto.",
  "icon": "<path d='M5 4h14v16H5zM8 9h8M8 13h8'/>",
  "order": 30
}
```

**`backend.py`** (solo si necesita leer o escribir en el equipo)

```python
from blizzard.core import UserError


def saludo(req):
    nombre = req.query.get("nombre")
    if not nombre:
        raise UserError("Escriba un nombre.")  # se muestra tal cual en la página
    return {"texto": f"Hola, {nombre}"}


ROUTES = {("GET", "saludo"): saludo}
```

**`web/index.html`**

```html
<!doctype html>
<html lang="es">
<meta charset="utf-8">
<title>Notas</title>
<link rel="stylesheet" href="/theme.css">
<link rel="stylesheet" href="/ui.css">
<body>
<p id="texto"></p>
<script type="module">
  import { $, api } from "/common.js";
  $("texto").textContent = (await api("api/saludo?nombre=Blizzard")).texto;
  parent.postMessage({ type: "ready" }, location.origin);
</script>
</body>
</html>
```

Reinicie Blizzard Studio y aparecerá en Inicio. Si falla al cargar, se señala su error y las demás siguen funcionando. En las rutas `POST`, los datos recibidos están en `req.data`.

### Mensajes entre la herramienta y el marco

Se envían con `parent.postMessage(mensaje, location.origin)`:

| Mensaje | Efecto |
|---|---|
| `{type: "ready"}` | **Obligatorio** al terminar de cargar; hasta entonces no recibe nada |
| `{type: "dirty", value}` | Indica cambios sin guardar y avisa antes de cerrar |
| `{type: "target", path}` | Comparte el pack elegido con las demás |
| `{type: "changed"}` | Avisa de que los archivos del pack han cambiado |
| `{type: "open", tool, payload}` | Abre otra herramienta y le entrega `payload` |

La herramienta recibe `target`, `changed`, `open` y `deactivate` (al dejar de estar a la vista).

## 5. Probar los cambios

Desde la carpeta `blizzard-studio`, con `audio-framework` al lado:

```powershell
python -W ignore -m unittest discover -s tests
```
```powershell
node --test tests/model.test.mjs
```

Para abrir la aplicación sin tocar su configuración real:

```powershell
$env:BLIZZARD_DATA = "$env:TEMP\blizzard-pruebas"; python BlizzardStudio.pyw
```

| Variable | Uso |
|---|---|
| `BLIZZARD_DATA` | Carpeta de configuración alternativa |
| `BLIZZARD_PORT` | Puerto fijo; por defecto, el primero libre entre 8790 y 8799 |
| `BLIZZARD_NO_WINDOW=1` | Arranca sin ventana, para abrirla en un navegador |

Pruebe siempre con packs de muestra, nunca con proyectos reales.

## 6. Recompilar el motor

Solo es necesario si cambia `engine/` o el formato de los mapas en `audio-framework`. Requiere Rust y las herramientas de C++ de Microsoft:

```powershell
winget install -e --id Rustlang.Rustup
```
```powershell
winget install -e --id Microsoft.VisualStudio.2022.BuildTools --override "--passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
```

Con Blizzard Studio cerrada:

```powershell
powershell -ExecutionPolicy Bypass -File engine\build.ps1
```

Repita después las pruebas e incluya el nuevo `bin/blizzard-engine.exe` al guardar los cambios.

## 7. Guardar y sincronizar el trabajo

Al empezar, traiga lo último:

```powershell
git pull
```

Al terminar, guarde y suba:

```powershell
git add -A; git commit -m "Describa el cambio"; git push
```

También puede pedírselo a Claude. Si alterna entre dos equipos, suba siempre los cambios antes de pasar al otro. Cuando tome una decisión importante, pida que la anote en `CLAUDE.md`: así la conocerá cualquier cuenta que continúe el proyecto.

### Si clonó el proyecto cuando se llamaba `blizzard`

Desde esa carpeta, actualice la dirección del repositorio y descargue los cambios:

```powershell
git remote set-url origin https://github.com/MrPepe3012/blizzard-studio.git
```

```powershell
git pull
```

Después, con la aplicación y Claude cerrados, puede cambiar el nombre de la carpeta a `blizzard-studio`.

## 8. Problemas frecuentes

| Síntoma | Solución |
|---|---|
| Falta ffmpeg o yt-dlp después de instalarlos | Cierre Blizzard Studio y vuelva a abrirla. Si continúa, reinicie sesión en Windows |
| YouTube deja de descargar | Actualice yt-dlp con `winget upgrade yt-dlp.yt-dlp`; YouTube cambia a menudo |
| «Falta blizzard-engine» | Recupere el ejecutable con `git checkout -- bin` o recompílelo (sección 6) |
| No se puede guardar en un `.zip` | Está en uso: desactívelo en Minecraft o cierre el programa que lo tenga abierto |
| Las pruebas no encuentran `audio-framework` | Debe estar junto a `blizzard-studio`, no dentro |
| `gh repo clone` responde que no existe | La cuenta de GitHub no tiene acceso; compruébelo con `gh auth status` |
| Doble clic no abre la ventana | Ejecute `python BlizzardStudio.pyw` en PowerShell para ver el error |
