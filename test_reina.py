import unittest
from reina_scout import compare
import trends

class ScoutTests(unittest.TestCase):
    def test_velocity(self):
        rows = [dict(video_id=k, views=v, score=50) for k,v in zip("abc",[40,100,300])]
        ranked = compare(rows, [dict(video_id="a",views=20),dict(video_id="b",views=105)],2)
        self.assertEqual([r["recent_views_per_hour"] for r in ranked],[10,None,None])

    def test_search_alternatives(self):
        items = [dict(id="example",snippet=dict(title="Sudadera negra"))]
        rows = trends.youtube_rows(items,"hoodie|sudadera",1000)
        self.assertEqual(rows[0]["rights"],"research only")

    def test_restart(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import reina_scout
        row = dict(video_id="example",views=90,score=1)
        with tempfile.TemporaryDirectory() as d, patch("trends.scan", return_value={"candidates":[row]}) as scan:
            self.assertEqual(reina_scout.run(Path(d)),"saved")
            self.assertEqual(reina_scout.run(Path(d)),"cached")
            self.assertEqual(scan.call_count,1)
