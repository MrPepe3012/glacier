import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from blizzard.app import main
    main()
except Exception as exc:  # sin consola, un fallo de arranque sería invisible
    from tkinter import Tk, messagebox
    root = Tk()
    root.withdraw()
    messagebox.showerror("Blizzard Studio", f"No se pudo iniciar Blizzard Studio.\n\n{type(exc).__name__}: {exc}")
