# Blizzard Studio

Centro de herramientas de escritorio para proyectos de Minecraft, en Windows. Reúne en una sola ventana:

- **Músicas**: convierte un enlace de YouTube en un sonido y lo añade a su resource pack, `.zip` o mod.
- **Mapas de audio**: analiza un sonido, permite etiquetar sus eventos y guarda el `.json` que lee [audio-framework](https://github.com/MrPepe3012/audio-framework).

## Empezar

```powershell
winget install -e --id Python.Python.3.12
```
```powershell
winget install -e --id Gyan.FFmpeg
```
```powershell
winget install -e --id yt-dlp.yt-dlp
```

Después, doble clic en `BlizzardStudio.pyw`.

## Documentación

| Documento | Para qué sirve |
|---|---|
| [Guía](docs/GUIA.md) | Instalar en otro equipo, usar la aplicación, ampliarla y resolver problemas |
| [CLAUDE.md](CLAUDE.md) | Contexto que Claude lee por sí solo al abrir esta carpeta |
| [Diseño](docs/superpowers/specs/2026-12-24-blizzard-design.md) | Decisiones aprobadas y criterios de aceptación |
| [Plan](docs/superpowers/plans/2026-12-24-blizzard.md) | Cómo se construyó, por partes |
