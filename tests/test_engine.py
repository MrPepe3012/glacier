import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "bin" / "blizzard-engine.exe"
AF = ROOT.parent / "audio-framework"
CLI = AF / "editor" / "target" / "release" / "audio-map-editor.exe"
DEFAULTS = {"window_ms": 20, "max_duration_ms": 3600000, "onsets": {
    "enabled": True, "sensitivity": 1.0, "min_spacing_ms": 50, "min_strength": 0.1, "band_hz": None}}


def call(command, payload):
    r = subprocess.run([str(ENGINE), command], input=json.dumps(payload).encode(), capture_output=True)
    return json.loads(r.stdout)


class EngineTest(unittest.TestCase):
    def analyze(self, audio, tmp, settings=DEFAULTS):
        tmp = Path(tmp)
        (tmp / "s.json").write_text(json.dumps(settings))
        r = subprocess.run([str(ENGINE), "analyze", str(audio), "--settings", str(tmp / "s.json"), "--cache-dir",
                            str(tmp / "c"), "--out", str(tmp / "o.json"), "--wave", str(tmp / "o.wave")], capture_output=True)
        return r, json.loads((tmp / "o.json").read_text()) if r.returncode == 0 else json.loads(r.stdout)

    def test_same_bytes_as_original_editor(self):
        with tempfile.TemporaryDirectory() as tmp:
            r, a = self.analyze(AF / "fixtures/audio/pulses.ogg", tmp)
            self.assertEqual(r.returncode, 0)
            self.assertEqual((Path(tmp) / "o.wave").stat().st_size, a["durationMs"] * 4)
            rid = "audio_framework_testmod:pulses"
            doc = {"sound": rid, "resource": rid, "sha256": a["sha256"], "durationMs": a["durationMs"],
                   "intensity": a["intensity"],
                   "events": [{"timeMs": int(o["timeMs"] + .5), "type": "bell",
                               "strength": int(o["strength"] * 1000 + .5) / 1000} for o in a["onsets"]]}
            built = call("build", doc)
            self.assertTrue(built["ok"], built)
            self.assertEqual(built["json"].encode(), (AF / "fixtures/audio/pulses.analyzed.json").read_bytes())

    def test_verdicts_match_fixtures(self):
        maps = AF / "fixtures/maps"
        expected = json.loads((maps / "expected.json").read_text("utf-8"))
        bad = expected["invalid"]
        for e, got in zip(bad, call("parse", [str(maps / "invalid" / e["file"]) for e in bad]), strict=True):
            self.assertFalse(got["ok"], e["file"])
            self.assertEqual((got["error"]["code"], got["error"]["path"]), (e["code"], e["path"]), e["file"])
        good = [str(maps / "valid" / f) for f in expected["valid"]]
        for path, got in zip(good, call("parse", good), strict=True):
            self.assertTrue(got["ok"], path)
            if CLI.is_file():  # opcional: se compila con «cargo build --release» en audio-framework/editor
                original = subprocess.run([str(CLI), "format", path], capture_output=True).stdout
                self.assertEqual(call("build", got["map"])["json"].encode(), original, path)

    def test_all_problems_and_unreadable_audio(self):
        doc = {"sound": "Mal", "resource": "a:b", "sha256": "0" * 64, "durationMs": 10, "intensity": None,
               "events": [{"timeMs": 20, "type": "bell", "strength": 0.5}]}
        self.assertEqual([p["path"] for p in call("build", doc)["problems"]], ["/source/sound", "/events/0/timeMs"])
        with tempfile.TemporaryDirectory() as tmp:
            junk = Path(tmp) / "x.ogg"
            junk.write_bytes(b"no soy audio")
            r, err = self.analyze(junk, tmp)
            self.assertEqual((r.returncode, err["code"]), (1, "UNSUPPORTED"))


if __name__ == "__main__":
    unittest.main()
