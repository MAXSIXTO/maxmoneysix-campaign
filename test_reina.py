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
            self.assertEqual(scan.call_count,2)

    def test_metrics_refresh(self):
        from unittest.mock import patch
        def item(key,title,length):
            return dict(id=key, snippet=dict(title=title),contentDetails=dict(duration=length),
                        statistics=dict(viewCount="125"),status=dict(privacyStatus="public"))
        data = [item("old","Hoodie outfit","PT28S"),item("new","Minecraft hoodie","PT12S"),
                item("long","Hoodie outfit","PT3M1S")]
        with patch("trends.youtube_key",return_value="mock"), patch("trends.fetch_json",side_effect=[
                {"items":[{"id":{"videoId":"new"}}]}, {"items":data}]) as fetch:
            rows,error=trends.scan_youtube("hoodie",1800000000,["old"])
            self.assertIn("old",fetch.call_args.args[0])
            self.assertEqual([row["video_id"] for row in rows],["old"])

    def test_lane_balance(self):
        from unittest.mock import patch
        import tempfile, reina_scout
        from pathlib import Path
        def batch(lane):
            return dict(candidates=[dict(video_id=f"{lane}{i}",views=500,score=i) for i in range(36)])
        with tempfile.TemporaryDirectory() as tmp, patch("trends.scan",side_effect=[batch("a"),batch("b")]):
            reina_scout.run(Path(tmp))
            rows=reina_scout.latest(Path(tmp))["candidates"]
            self.assertEqual(len(rows),50)
            self.assertEqual(sum(row["lane"]=="apparel" for row in rows),25)
