import json
import tempfile
import time
import unittest
from pathlib import Path

from helpers import OGG, Client, make_target

from blizzard import core, targets
from blizzard.server import Clients

SOUNDS = json.dumps({"a": {"sounds": ["demo:a", "demo:compartido"]}, "b": {"sounds": [{"name": "demo:compartido"}]}}).encode()
FILES = {"assets/demo/sounds.json": SOUNDS, "assets/demo/sounds/a.ogg": OGG,
         "assets/demo/sounds/compartido.ogg": OGG, "assets/demo/audio_maps/a.json": b"{}",
         "assets/demo/audio_maps/compartido.json": b"{}"}


class CoreTest(unittest.TestCase):
    def test_every_kind_of_target(self):
        for kind in ("pack", "zip", "mod"):
            with self.subTest(kind), tempfile.TemporaryDirectory() as tmp:
                t, info = targets.resolve_target(str(make_target(kind, tmp, FILES)))
                self.assertEqual((info["kind"], info["namespace"]), (kind, "demo"))
                before = t.files("assets/demo/sounds/")
                self.assertEqual(sorted(before), ["assets/demo/sounds/a.ogg", "assets/demo/sounds/compartido.ogg"])
                t.apply({"assets/demo/sounds/a.ogg": b"nuevo", "assets/demo/x.json": b"1"})
                self.assertNotEqual(t.files("assets/demo/sounds/")["assets/demo/sounds/a.ogg"], before["assets/demo/sounds/a.ogg"])
                self.assertEqual(dict(t.read_many(["assets/demo/x.json", "nada"])), {"assets/demo/x.json": b"1", "nada": None})
                # Solo cuenta el mapa del .ogg que nadie más usa.
                self.assertEqual([s["maps"] for s in targets.list_sounds(t, "demo")], [1, 0])

    def test_map_path(self):
        self.assertEqual(targets.map_rel("assets/x/sounds/music/a.b.ogg"), "assets/x/audio_maps/music/a.b.json")
        self.assertIsNone(targets.map_rel("assets/x/textures/a.png"))

    def test_legacy_recents_are_imported_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "config.json"
            old.write_text(json.dumps({"recents": ["C:/x"], "otra": 1}))
            core.CONFIG_FILE.unlink(missing_ok=True)
            core.import_legacy(old)
            self.assertEqual(core.load_config(), {"recents": ["C:/x"]})
            core.save_config({"recents": []})
            core.import_legacy(old)
            self.assertEqual(core.load_config(), {"recents": []})

    def test_closing_one_window_keeps_the_other(self):
        c, now = Clients(), time.time()
        c.beat("1")
        c.beat("2")
        c.bye("1")
        self.assertTrue(c.alive(now + 20))
        c.bye("2")
        self.assertFalse(c.alive(now + 20))

    def test_broken_tool_is_isolated_and_origin_is_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, code in (("bien", "ROUTES = {('GET', 'x'): lambda r: {'v': 1}}"), ("rota", "esto no es python")):
                (Path(tmp) / name / "web").mkdir(parents=True)
                (Path(tmp) / name / "web/index.html").write_text("hola")
                (Path(tmp) / name / "tool.json").write_text('{"name": "%s", "order": 1}' % name)
                (Path(tmp) / name / "backend.py").write_text(code)
            c = Client(Path(tmp))
            try:
                found = {t["id"]: t["error"] for t in c("api/tools")[1]["tools"]}
                self.assertIsNone(found["bien"])
                self.assertIn("SyntaxError", found["rota"])
                self.assertEqual(c("t/bien/api/x"), (200, {"v": 1}))
                self.assertEqual(c.raw("t/bien/")[1], b"hola")
                self.assertEqual(c("t/bien/api/x", headers={"Origin": "http://mala.example"})[0], 403)
                self.assertEqual(c("api/forget", {}, {"X-Blizzard": "0"})[0], 403)
                self.assertEqual(c("t/bien/..%2fbackend.py")[0], 404)
                self.assertEqual(c.raw("t/bien/", headers={"Range": "bytes=1-2"}), (206, b"ol"))
            finally:
                c.close()


if __name__ == "__main__":
    unittest.main()
