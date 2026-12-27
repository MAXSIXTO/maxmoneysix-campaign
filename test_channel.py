import unittest
from unittest.mock import patch
import youtube

class ChannelTests(unittest.TestCase):
    @patch("youtube.api",side_effect=[{"items":[{"id":"x"}]},{"items":[{"id":"y"}]}])
    def test_mismatch(self, api):
        with self.assertRaises(youtube.YouTubeError):
            youtube.verify_channel("dummy")

    @patch("youtube._token",return_value={"access_token":"dummy"})
    @patch("youtube.verify_channel",return_value="owned")
    @patch("youtube.api")
    def test_dry_run(self, api, check, token):
        api.return_value={"items":[{"snippet":{"channelId":"owned","categoryId":"22","title":"old","tags":["tee"]}}]}
        result=youtube.update("abcdefghijk", title="new")
        self.assertFalse(result["applied"])
        self.assertEqual(result["snippet"]["tags"],["tee"])
        self.assertEqual(api.call_count,1)
