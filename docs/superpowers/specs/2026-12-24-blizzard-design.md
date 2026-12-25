# Blizzard: diseño

Fecha: 24 de diciembre de 2026. Estado: pendiente de aprobación.

Leyenda: **[Usted]** es una decisión suya; **[Propuesta]** es criterio mío y puede corregirse.

## 1. Intención

Blizzard es una aplicación de escritorio para Windows que reúne varias herramientas en una sola ventana **[Usted]**. Nace con dos:

1. **Músicas**: el actual Sound Studio (`Desktop\mc-sound-studio-main`). Convierte un enlace de YouTube en un sonido dentro de un resource pack o mod.
2. **Mapas de audio**: el editor de los `.json` de `audio-framework`, **rehecho dentro de Blizzard** **[Usted]**.

Motivo supuesto, pendiente de su corrección: llevar una canción hasta el mod, con su mapa de audio, sin saltar entre programas ni copiar rutas a mano.

## 2. Objetivos y límites

**Objetivos**

- Una sola ventana, un solo acceso directo y una identidad visual común.
- Ninguna función actual de las dos herramientas se pierde, salvo lo indicado en «Fuera de alcance».
- De una canción recién añadida a su mapa abierto, con un clic.
- Añadir una herramienta futura no obliga a tocar las existentes.

**Fuera de alcance**

- Modificar los dos proyectos originales. Blizzard los lee o los copia; nunca escribe en ellos.
- Instalador, actualizaciones automáticas, macOS y Linux.
- Reconocer instrumentos o etiquetar golpes automáticamente.
- Nuevas funciones de edición que el editor actual no tenga.

**Qué sería un fracaso aunque funcionase**

- Que un mapa guardado con Blizzard difiera del que produciría el editor original con los mismos datos.
- Que se pierdan ediciones al cambiar de herramienta o cerrar la ventana sin aviso.
- Que un mapa existente se sobrescriba sin que usted lo haya pedido.

## 3. Alternativas consideradas

**Cómo incorporar el editor**

| Opción | Ventaja | Coste |
|---|---|---|
| A. Abrir su ventana actual desde Blizzard | Reutiliza todo | Dos ventanas, dos estéticas |
| **B. Rehacerlo dentro de Blizzard — elegida [Usted]** | Una ventana, un estilo, puente directo | Hay que reescribir la interfaz |

**Cómo construir la opción B**

| Opción | Ventaja | Coste |
|---|---|---|
| **1. Interfaz web, servidor Python y el motor Rust original — [Propuesta]** | Análisis y validación idénticos; Músicas se conserva casi intacta | Un pequeño ejecutable adicional |
| 2. Reescribir también el análisis en Python o JavaScript | Sin Rust | Duplica algoritmos ya probados y puede dar mapas distintos |
| 3. Hacer todo Blizzard en Rust | Un único ejecutable | Obliga a reescribir Músicas entera |

La opción 1 reduce el coste de B: se rehace la **interfaz**, no el motor. Los algoritmos de análisis, las reglas del formato y la escritura del `.json` siguen siendo los de `audio-framework`.

## 4. La aplicación

```text
┌────────────┬──────────────────────────────────────────────────┐
│  BLIZZARD  │  Herramientas                                    │
│            │  ┌───────────────────┐  ┌───────────────────┐    │
│  Inicio    │  │ Músicas           │  │ Mapas de audio    │    │
│  Músicas   │  │ De YouTube a su   │  │ Intensidad y      │    │
│  Mapas  •  │  │ pack o mod        │  │ eventos en .json  │    │
│            │  └───────────────────┘  └───────────────────┘    │
│            │  Recientes                                       │
│            │  Epiphany   mod    Añadir música · Ver mapas     │
│            │  MiPack     .zip   Añadir música · Ver mapas     │
│  Estado    │                                                  │
└────────────┴──────────────────────────────────────────────────┘
```

- **Barra lateral** permanente. Un punto junto a una herramienta indica cambios sin guardar.
- **Cambiar de herramienta no pierde nada**: cada una permanece abierta en segundo plano. La que se abandona pausa su audio.
- **Destino compartido**: el pack o mod elegido en una herramienta es el que propone la otra. Si hay un mapa con cambios sin guardar, Mapas no cambia de destino por su cuenta.
- **Estado**, al pie: indica si faltan `yt-dlp` o `ffmpeg` y qué función queda afectada.
- **Aspecto [Propuesta]**: azul noche muy oscuro, superficies frías y un único acento azul hielo. Tema claro u oscuro según Windows, como hoy. Sin nieve ni efectos decorativos. Icono propio.
- **Idioma**: español en toda la interfaz, incluidos los avisos del editor, hoy en inglés.

## 5. Músicas

Conserva el flujo completo: cargar enlace, recortar, elegir destino, nombrar, canales, *stream*, subtítulo, fundidos, volumen, variantes, sustitución, borrado, creación de packs y compatibilidad con *datagen*.

Cambios:

- Adopta los colores de Blizzard.
- Tras añadir un sonido aparece **«Crear su mapa de audio»**. Con una variante, se refiere al `.ogg` recién creado.
- **Sustituir** un sonido que tiene mapa lo deja desactualizado. El resultado lo advierte y ofrece abrirlo.
- **Borrar** un sonido borra también su mapa, y la confirmación lo dice expresamente. No se borra si otro sonido sigue usando ese `.ogg`. **[Propuesta]**

## 6. Mapas de audio

### 6.1 Lista

Elegido un pack o mod y su *namespace*, muestra **un elemento por archivo `.ogg`** en `assets/<ns>/sounds/`. Se listan archivos y no eventos porque el formato exige un mapa por `.ogg`; así aparecen también las variantes y los sonidos declarados mediante *datagen*.

| Estado | Significado | Acción |
|---|---|---|
| Sin mapa | No existe el `.json` | Crear mapa |
| Listo | Válido y correspondiente a ese audio | Editar |
| Desactualizado | Se hizo para otra versión del audio | Revisar |
| Con errores | El `.json` no cumple el formato | Ver el motivo |

La ruta es siempre `assets/<ns>/audio_maps/<ruta>.json` y el identificador `<ns>:<ruta>`. Blizzard los rellena solo.

También pueden abrirse un `.ogg`, un `.wav` o un `.json` sueltos, mediante diálogo o arrastrándolos. En ese caso, al guardar se pregunta dónde.

### 6.2 Editor

```text
┌──────────────────────────────────────────────────────────────┐
│ ‹ Sonidos   epiphany:music/bells   •         Deshacer Guardar│
│ ▶ 0:12.480 / 2:31.000   Evento [bell ▾] fuerza 0.90  + Añadir│
├───────────────────────────────────────────┬──────────────────┤
│ 0:10       0:12  |      0:14              │ Eventos (12)     │
│  ▮bell      ◇    |  ▮impact    ◇          │ 10 020 bell 0.92 │
│ ▁▃▇▅▂▁▂▅▇▆▃▂▁▁▂▃▅|▇▅▃▂▁▁▂▃▅▇▆▃▁           │ 13 460 impact 0.7│
│ ╱╲___╱‾╲____╱╲___|╱‾‾╲____╱╲____          │ Sugerencias (31) │
│    onda + curva de intensidad             │ Análisis         │
│                                           │ Origen           │
└───────────────────────────────────────────┴──────────────────┘
```

Conserva del editor actual:

- **Línea de tiempo**: regla, carril de eventos cuya altura refleja la fuerza, onda, curva de intensidad y sugerencias como rombos huecos. Zoom desde la pista completa hasta el milisegundo.
- **Eventos**: añadir con doble clic o `E`, arrastrar, ajustar con las flechas, editar tiempo, etiqueta y fuerza, y borrar.
- **Sugerencias**: aceptar una (`A` o doble clic) o todas por encima de una fuerza. No se duplican las que ya tengan un evento con la misma etiqueta a 5 ms o menos. Nunca se guardan sin aceptarse.
- **Deshacer y rehacer**: 200 pasos; un arrastre o una aceptación en bloque cuentan como uno.
- **Análisis**: ventana de 10 a 25 ms, sensibilidad, separación, fuerza mínima y banda de frecuencia. Reanalizar conserva los eventos. Muestra progreso y puede cancelarse.
- **Reproducción**: reproducir, pausar, desplazarse, volumen y seguimiento del cursor.
- **Atajos y gestos**: los mismos que en el editor actual.

### 6.3 Reglas de guardado

- Crear un mapa abre el editor, pero **nada se escribe hasta pulsar Guardar** (`Ctrl+S`).
- Los problemas aparecen explicados en español, con un botón que lleva al evento. Un mapa no válido no se guarda.
- Si el audio cambió, se avisa y el mapa permanece igual hasta pulsar Reanalizar.
- Si el `.json` cambió en disco desde que se abrió, se pregunta antes de sobrescribir.
- Un mapa con errores no se reemplaza en silencio: se muestra el motivo y crear uno nuevo exige confirmación.
- La escritura es atómica. En un `.zip`, el mapa se incorpora al propio pack; si Minecraft lo tiene bloqueado, se explica y las ediciones siguen en pantalla.
- Cerrar la ventana, abrir otro sonido o cambiar de destino con cambios pendientes pide confirmación.

## 7. Construcción

```text
IdeaProjects/Blizzard/
├── Blizzard.pyw          doble clic para abrir
├── blizzard/             servidor local, ventana, configuración, packs y mods
├── web/                  marco, inicio y estilos comunes
├── tools/
│   ├── musicas/          manifiesto, servidor y página
│   └── mapas/            manifiesto, servidor y página
├── engine/               programa Rust breve sobre audio-map-editor
├── bin/                  blizzard-engine.exe ya compilado
└── tests/
```

- **Servidor**: Python 3 con biblioteca estándar, solo en `127.0.0.1`, con las comprobaciones de origen actuales. Usa un puerto distinto de 8777 para convivir con Sound Studio. Abrir Blizzard dos veces reutiliza la instancia activa.
- **Ventana**: Edge en modo aplicación, como hoy. Sin Edge, el navegador predeterminado.
- **Interfaz**: HTML, CSS y JavaScript sin *framework* ni paso de compilación. Cada herramienta es una página aislada dentro del marco, para que sus estilos y atajos no se interfieran.
- **Contrato de herramienta**: una carpeta en `tools/` con un manifiesto (identificador, nombre, descripción, icono, orden), una página y, si la necesita, una parte de servidor. Blizzard las descubre al arrancar. Una herramienta defectuosa se señala y no impide abrir las demás.
- **Packs y mods**: la lógica de carpetas, `.zip` y mods de Sound Studio pasa a ser común.
- **Motor**: `blizzard-engine.exe` depende de `IdeaProjects\audio-framework\editor` sin su interfaz gráfica. Analiza, comprueba y escribe mapas. Se entrega compilado; Rust solo hace falta para recompilarlo.
- **Edición**: el estado de edición vive en la página, separado del dibujo para poder probarlo. Antes de guardar, el motor siempre valida.
- **Datos**: `%LOCALAPPDATA%\Blizzard`. En el primer arranque importa los recientes de Sound Studio sin modificarlos.

**Requisitos**: Windows, Python 3, Edge, y `yt-dlp` y `ffmpeg` para Músicas. Todos están instalados en este equipo.

## 8. Criterios de aceptación

1. Con los mismos datos, un mapa de Blizzard es **idéntico byte a byte** al del editor original, comprobado con el audio de prueba de `audio-framework`.
2. Los mapas válidos e inválidos de prueba de `audio-framework` reciben el mismo veredicto.
3. Flujo completo verificado en una carpeta de pack, un `.zip` y un mod: añadir sonido, crear mapa, etiquetar, guardar, reabrir.
4. Probados: audio sustituido, `.json` dañado, `.zip` bloqueado, archivo cambiado en disco, cancelación y cierre con cambios.
5. Línea de tiempo fluida con 5 000 eventos y 30 minutos de audio.
6. Interfaz revisada en ventana real, en temas claro y oscuro.
7. Los proyectos originales quedan sin cambios.

Las pruebas usan packs temporales, nunca sus proyectos reales.

## 9. A criterio de quien construye

Formato interno entre servidor y motor, puerto exacto, técnica de dibujo de la línea de tiempo, medidas y trazado del icono.
