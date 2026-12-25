import json
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlencode

from helpers import AF, OGG, OGG2, Client, make_target

from blizzard import targets

SETTINGS = {"windowMs": 20, "suggest": True, "sensitivity": 1, "minSpacingMs": 50, "minStrength": 0.1, "band": None}
O, M = "assets/demo/sounds/m/p.ogg", "assets/demo/audio_maps/m/p.json"
SOUNDS = json.dumps({"campanas": {"sounds": ["demo:m/p"]}}).encode()


class MapasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = Client()

    @classmethod
    def tearDownClass(cls):
        cls.c.close()

    def post(self, route, body, expect=200):
        status, res = self.c(f"t/mapas/api/{route}", body)
        self.assertEqual(status, expect, res)
        return res

    def items(self, path):
        status, res = self.c("t/mapas/api/list?" + urlencode({"path": path, "ns": "demo"}))
        self.assertEqual(status, 200, res)
        return {i["path"]: i for i in res["items"]}

    def analyze(self, token, settings=SETTINGS):
        job = self.post("analyze", {"token": token, "settings": settings})["id"]
        while (state := self.c(f"t/mapas/api/job?id={job}")[1])["status"] == "running":
            time.sleep(0.02)
        self.assertEqual(state["status"], "done", state)
        result = self.c(f"t/mapas/api/result?id={job}")[1]
        self.assertEqual(len(self.c.raw(f"t/mapas/api/wave?id={job}")[1]), result["durationMs"] * 4)
        self.post("discard", {"id": job})
        return result

    def new_doc(self, opened, a):
        return {"sound": opened["sound"], "resource": opened["resource"], "sha256": a["sha256"],
                "durationMs": a["durationMs"], "intensity": a["intensity"],
                "events": [{"timeMs": 500, "type": "bell", "strength": 0.9}]}

    def test_full_flow_everywhere(self):
        for kind in ("pack", "zip", "mod"):
            with self.subTest(kind), tempfile.TemporaryDirectory() as tmp:
                path = str(make_target(kind, tmp, {O: OGG, "assets/demo/sounds.json": SOUNDS}))
                t, _ = targets.resolve_target(path)
                self.assertEqual(self.items(path)["m/p"]["state"], "none")
                opened = self.post("open", {"target": path, "ns": "demo", "path": "m/p"})
                self.assertEqual((opened["sound"], opened["resource"]), ("demo:campanas", "demo:m/p"))
                doc = self.new_doc(opened, self.analyze(opened["token"]))
                self.assertIsNone(t.read(M), "nada se escribe antes de guardar")
                save = {"token": opened["token"], "doc": doc, "rev": opened["rev"], "audioSha": opened["audioSha"]}
                rev = self.post("save", save)["rev"]
                first = t.read(M)
                self.assertEqual(self.items(path)["m/p"], {"path": "m/p", "state": "ready", "events": 1, "error": None})
                # Reabrir y guardar sin tocar nada conserva los bytes.
                again = self.post("open", {"target": path, "ns": "demo", "path": "m/p"})
                self.assertEqual(again["rev"], rev)
                self.post("save", {**save, "token": again["token"], "doc": again["map"], "rev": rev})
                self.assertEqual(t.read(M), first)
                # Cambio externo del mapa: conflicto y nada se pierde.
                t.apply({M: first + b"\n"})
                self.assertEqual(self.post("save", {**save, "rev": rev})["conflict"], ["map"])
                self.assertEqual(t.read(M), first + b"\n")
                self.assertTrue(self.post("save", {**save, "rev": rev, "force": True})["ok"])
                # Audio sustituido.
                t.apply({O: OGG2})
                self.assertEqual(self.items(path)["m/p"]["state"], "stale")
                self.assertEqual(self.post("save", {**save, "rev": rev})["conflict"], ["audio"])

    def test_unchanged_fixture_maps_round_trip(self):
        for name in ("events-only.json", "custom-types.json", "partial-final-window.json"):
            original = (AF / "fixtures/maps/valid" / name)
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                loose = Path(tmp) / "m.json"
                loose.write_bytes(original.read_bytes())
                o = self.post("open", {"map": str(loose)})
                self.post("save", {"token": o["token"], "doc": o["map"], "rev": o["rev"], "audioSha": None})
                once = loose.read_bytes()
                self.assertEqual(json.loads(once), {"events": [], **json.loads(original.read_bytes())})

    def test_errors_are_visible(self):
        copied = (AF / "fixtures/audio/pulses.analyzed.json").read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            path = str(make_target("pack", tmp, {
                O: OGG, M: copied, "assets/demo/sounds/roto.ogg": OGG, "assets/demo/audio_maps/roto.json": b"{",
                "assets/demo/sounds/no.ogg": b"no soy audio"}))
            items = self.items(path)
            self.assertEqual(items["m/p"]["error"]["code"], "RESOURCE_MISMATCH")
            self.assertEqual(items["roto"]["error"]["code"], "INVALID_JSON")
            self.assertEqual(self.post("open", {"target": path, "ns": "demo", "path": "roto"})["mapError"]["code"], "INVALID_JSON")
            bad = self.post("open", {"target": path, "ns": "demo", "path": "no"})
            job = self.post("analyze", {"token": bad["token"], "settings": SETTINGS})["id"]
            while (s := self.c(f"t/mapas/api/job?id={job}")[1])["status"] == "running":
                time.sleep(0.02)
            self.assertIn("Ogg Vorbis", s["error"])
            self.post("open", {"target": path, "ns": "demo", "path": "../x"}, 400)
            ok = self.post("open", {"target": path, "ns": "demo", "path": "m/p"})
            doc = self.new_doc(ok, self.analyze(ok["token"]))
            doc["events"][0]["timeMs"] = 999999
            self.assertEqual(self.post("save", {"token": ok["token"], "doc": doc})["problems"][0]["code"], "EVENT_TIME_OUT_OF_RANGE")

    def test_locked_zip_keeps_the_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = make_target("zip", tmp, {O: OGG})
            before = path.read_bytes()
            o = self.post("open", {"target": str(path), "ns": "demo", "path": "m/p"})
            doc = self.new_doc(o, self.analyze(o["token"]))
            with open(path, "rb"):  # como Minecraft con el pack activo
                res = self.post("save", {"token": o["token"], "doc": doc, "rev": None, "audioSha": o["audioSha"]}, 400)
            self.assertIn("en uso", res["error"])
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["pack.zip"])

    def test_loose_upload_copy_and_cancel(self):
        up = json.loads(self.c.raw("t/mapas/api/upload?name=Mi%20Tema.ogg", OGG, {"Content-Type": "application/octet-stream"})[1])
        o = self.post("open", {"audio": up["path"], "name": up["name"]})
        self.assertEqual((o["title"], o["resource"]), ("Mi Tema.ogg", "example:mi_tema"))
        doc = self.new_doc(o, self.analyze(o["token"]))
        self.assertTrue(self.post("save", {"token": o["token"], "doc": doc})["needsPath"])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "x.json"
            self.post("save", {"token": o["token"], "doc": doc, "copyTo": str(out)})
            self.assertTrue(out.exists())
            self.assertTrue(self.post("save", {"token": o["token"], "doc": doc})["needsPath"], "una copia no cambia el destino")
            self.post("save", {"token": o["token"], "doc": doc, "saveTo": str(Path(tmp) / "y.json")})
            self.assertEqual((Path(tmp) / "y.json").read_bytes(), out.read_bytes())
        dropped = json.loads(self.c.raw("t/mapas/api/upload?name=a.json", (AF / "fixtures/maps/valid/basic.json").read_bytes())[1])
        d = self.post("open", {"map": dropped["path"], "name": "a.json", "uploaded": True})
        self.assertTrue(self.post("save", {"token": d["token"], "doc": d["map"], "rev": d["rev"]})["needsPath"])
        job = self.post("analyze", {"token": o["token"], "settings": {**SETTINGS, "windowMs": 11}})["id"]
        self.post("cancel", {"id": job})
        self.assertIn(self.c(f"t/mapas/api/job?id={job}")[1]["status"], ("cancelled", "done"))


if __name__ == "__main__":
    unittest.main()
