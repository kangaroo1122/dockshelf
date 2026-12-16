import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dockshelf.desktop import MIN_SIZE, SIZE
from dockshelf.storage import read_settings, read_window_state, write_settings, write_window_state


class WindowStateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        config = patch("dockshelf.storage.settings_path", return_value=self.folder/"settings.json")
        config.start()
        self.addCleanup(config.stop)

    def test_default_and_invalid_state(self):
        expected = ("normal", SIZE)
        self.assertEqual(read_window_state(SIZE, MIN_SIZE), expected)
        for bad in ["broken", "null", "[]", '{"width":900}', *[
            json.dumps({"mode":mode, "width":w, "height":h})
            for mode,w,h in [("minimized",950,610), ("fullscreen",0,0),
                             ("normal","1234",650), ("maximized",100000,610)]
        ]]:
            (self.folder/"window.json").write_text(bad)
            self.assertEqual(read_window_state(SIZE, MIN_SIZE), expected)

    def test_independent_window_and_export_preferences(self):
        size = (1200, 800)
        for mode in ("fullscreen", "maximized", "normal"):
            write_window_state(mode, size)
            self.assertEqual(read_window_state(SIZE, MIN_SIZE), (mode,size))
            write_settings(str(self.folder), "number")
            self.assertEqual(read_window_state(SIZE, MIN_SIZE), (mode,size))
        self.assertEqual(read_settings(), {"folder":str(self.folder), "mode":"number"})

    @patch("dockshelf.storage._write_json", side_effect=PermissionError("read-only"))
    def test_cannot_write_does_not_prevent_exit(self, write):
        with patch("sys.stderr") as stderr:
            write_window_state("fullscreen",SIZE)
            stderr.write.assert_called()
