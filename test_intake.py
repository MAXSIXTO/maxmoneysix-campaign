import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import intake

class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.r = dict(video_id="abcdefghijk", rights="owned",commercial_edit_clearance=True,
            observations=[dict(unix_time=1,views=100),dict(unix_time=7201,views=500)])

    def test_flat(self):
        self.r["observations"][1]["views"]=100
        with self.assertRaises(ValueError):
            intake.review(self.r)

    def test_missing_clearance(self):
        self.r["commercial_edit_clearance"]=False
        with self.assertRaises(ValueError):
            intake.review(self.r)

    @patch("intake.subprocess.check_output",return_value=b'{"streams":[{"width":720,"height":1280,"duration":"20"}]}')
    def test_local(self, probe):
        with tempfile.TemporaryDirectory() as tmp:
            for field in ("master","evidence"):
                p=Path(tmp)/field
                p.write_text(field)
                self.r[field]=str(p)
            result=intake.review(self.r)
            self.assertEqual(result["views_per_hour"],200)
            self.assertEqual(result["status"],"HUMAN_REVIEW_ONLY")
