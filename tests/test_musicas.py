import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import OGG, Client, make_target

from blizzard import core, targets

VID = "prueba12345"


class MusicasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cache = core.DATA_DIR / "youtube"
        cache.mkdir(parents=True, exist_ok=True)
        subprocess.run([core.program("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", "sine=440:duration=3",
                        str(cache / f"{VID}.webm")], check=True)
        (cache / f"{VID}.json").write_text(json.dumps({"id": VID, "title": "Tono", "duration": 3}))
        cls.c = Client()

    @classmethod
    def tearDownClass(cls):
        cls.c.close()

    def add(self, path, name, mode="new", **extra):
        body = {"target": str(path), "namespace": "demo", "name": name, "videoId": VID, "start": 0.5, "end": 1.5,
                "mode": mode, **extra}
        status, res = self.c("t/musicas/api/add", body)
        self.assertEqual(status, 200, res)
        return res

    def test_load_from_cache(self):
        _, job = self.c("t/musicas/api/fetch", {"url": f"https://youtu.be/{VID}"})
        for _ in range(100):
            _, state = self.c(f"t/musicas/api/job?id={job['id']}")
            if state["status"] in ("done", "error"):
                break
            __import__("time").sleep(0.05)
        self.assertEqual(state["status"], "done", state)
        self.assertEqual(self.c("t/musicas/api/fetch", {"url": "https://mala.example/x"})[0], 400)

    def test_add_variant_replace_delete(self):
        for kind in ("pack", "zip", "mod"):
            with self.subTest(kind), tempfile.TemporaryDirectory() as tmp:
                path = make_target(kind, tmp, {})
                t, _ = targets.resolve_target(str(path))
                res = self.add(path, "music.tono", subtitle="Suena", fadeIn=0.2, volume=0.5)
                self.assertEqual((res["path"], res["staleMap"]), ("music/tono", False))
                self.assertEqual(t.read("assets/demo/sounds/music/tono.ogg")[:4], b"OggS")
                self.assertTrue(self.add(path, "music.tono")["exists"])
                self.assertEqual(self.add(path, "music.tono", "variant")["path"], "music/tono_2")
                t.apply({"assets/demo/audio_maps/music/tono.json": b"1", "assets/demo/audio_maps/music/tono_2.json": b"2"})
                self.assertTrue(self.add(path, "music.tono", "replace")["staleMap"])
                # El mapa propio espera revisión; el de la variante desaparecida se va con ella.
                self.assertEqual(sorted(t.files("assets/demo/audio_maps/")), ["assets/demo/audio_maps/music/tono.json"])
                self.assertIsNone(t.read("assets/demo/sounds/music/tono_2.ogg"))
                self.assertEqual(self.c("t/musicas/api/delete", {"target": str(path), "namespace": "demo", "event": "music.tono"})[0], 200)
                self.assertEqual(t.files("assets/demo/audio_maps/"), {})
                self.assertEqual(t.files("assets/demo/sounds/"), {})

    def test_shared_ogg_survives(self):
        shared = {"sounds": ["demo:comun"]}
        files = {"assets/demo/sounds.json": json.dumps({"a": shared, "b": shared}).encode(),
                 "assets/demo/sounds/comun.ogg": OGG, "assets/demo/audio_maps/comun.json": b"{}"}
        for action in ("replace", "delete"):
            with self.subTest(action), tempfile.TemporaryDirectory() as tmp:
                path = make_target("pack", tmp, files)
                if action == "replace":
                    self.add(path, "a", "replace")
                else:
                    self.c("t/musicas/api/delete", {"target": str(path), "namespace": "demo", "event": "a"})
                self.assertEqual((path / "assets/demo/sounds/comun.ogg").read_bytes(), OGG)
                self.assertTrue((path / "assets/demo/audio_maps/comun.json").exists())


if __name__ == "__main__":
    unittest.main()
