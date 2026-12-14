import csv
import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image


SCRIPT = Path(__file__).resolve().parents[1] / "skills/creative-analyst/scripts/portfolio.py"


class ThumbnailReview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for video, h in {"A": 1, "B": 127, "C": 8191, "flat": 0}.items():
            image = Image.new("L", (9, 8))
            bits = f"{h:064b}"
            for y in range(8):
                value = 128
                image.putpixel((0, y), value)
                for x in range(8):
                    value -= int(bits[8 * y + x])
                    image.putpixel((x + 1, y), value)
            image.save(self.root / f"{video}.png")

    def report(self, videos):
        with (self.root / "meta.csv").open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["account", "ad_id", "video_id", "image_hash", "spend", "results"])
            for video in videos:
                writer.writerow([video, video, video, "", 400 if video == "C" else 50, 100])
                writer.writerow([video, "img" + video, "", "same-image", 50, 100])
                writer.writerow([video, "base" + video, "", "", 400, 100])
        subprocess.run([sys.executable, str(SCRIPT), "meta.csv", "--thumbs", "."],
                       cwd=self.root, check=True, capture_output=True)
        return json.loads((self.root / "portfolio.json").read_text())

    def test_bridge_permutations(self):
        for order in itertools.permutations("ABC"):
            with self.subTest(order=order):
                report = self.report(order)
                candidate, = report["thumbnail_review"]
                self.assertEqual(candidate["agreement"], "ambiguous bridge")
                self.assertEqual([x["ad_id"] for x in candidate["members"]], list("ABC"))
                winners = {w["concept"]: w["markets"] for w in report["winners"]}
                self.assertEqual(winners, {"same-image": list("ABC"), "ad:A": ["A"], "ad:B": ["B"]})

    def test_pair_and_unmatched(self):
        report = self.report(["B", "A", "missing", "flat"])
        candidate, = report["thumbnail_review"]
        self.assertEqual(candidate["agreement"], "pairwise")
        self.assertEqual([(x["ad_id"], x["scored"], round(x["gap"], 1)) for x in candidate["members"]],
                         [("A", True, -0.7), ("B", True, -0.7)])
        self.assertTrue({"ad:missing", "ad:flat"} <= {w["concept"] for w in report["winners"]})
        (self.root / "B.bmp").touch()
        self.assertEqual(self.report("AB")["thumbnail_review"], [])
