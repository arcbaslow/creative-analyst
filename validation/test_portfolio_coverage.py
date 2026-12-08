import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "skills/creative-analyst/scripts/portfolio.py"
HEADER = "ad_id,installs,orders\n"


class PortfolioCoverage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "meta.csv").write_text("account,ad_id,spend,results\nm,A,100,100\nm,B,100,100\n")

    def run_cli(self, mmp=None, judge="orders"):
        args = [sys.executable, str(SCRIPT), "meta.csv"]
        if mmp is not None:
            (self.root / "mmp.csv").write_text(mmp)
            args += ["--mmp", "mmp.csv", "--judge", judge]
        return subprocess.run(args, cwd=self.root, text=True, capture_output=True)

    def check_report(self, mmp, cpa, uncovered, winners, invalid=0, judge="orders"):
        result = self.run_cli(mmp, judge)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads((self.root / "portfolio.json").read_text())
        market, = report["markets"]
        self.assertEqual(market["spend"], 200)
        self.assertEqual(market["cpa"], cpa)
        self.assertEqual(market["unmatched_spend"], uncovered)
        self.assertEqual(market.get("invalid_judge_spend", 0), invalid)
        self.assertEqual([w["concept"] for w in report["winners"]], winners)
        return report

    def test_incomplete(self):
        for count in ["unknown", "", "nan", "inf", "-1", "1.5"]:
            with self.subTest(count=count):
                self.check_report(HEADER + f"A,100,100\nB,100,{count}\n", 1, .5, [], .5)
        self.check_report(HEADER + "A,100,100\nB,100\n", 1, .5, [], .5)

    def test_duplicate_rows(self):
        for rows in ["B,50,50\nB,50,\n", "B,50,\nB,50,50\n"]:
            self.check_report(HEADER + "A,100,100\n" + rows, 1, .5, [], .5)
        self.check_report(HEADER + "A,100,100\nB,50,50\nB,50,50\n", 1, 0, [])

    def test_valid_zero_and_absent(self):
        self.check_report(HEADER + "A,100,100\nB,100,100\n", 1, 0, [])
        self.check_report(HEADER + "A,100,100\nB,100,0\n", 2, 0, ["ad:A"])
        self.check_report(HEADER + "A,100,100\nC,100,100\n", 1, .5, [])
        self.check_report(HEADER + "A,100,\nB,100,\n", None, 1, [], 1)

    def test_headers(self):
        for header, field in [("ad_id,installs", "orders"), ("installs,orders", "ad_id"),
                              ("ad_id,orders", "installs"), ("ad_id,installs,orders,orders", "orders")]:
            with self.subTest(header=header):
                result = self.run_cli(header + "\n")
                self.assertEqual(result.returncode, 2)
                self.assertIn(field, result.stderr)

    def test_installs_as_judge(self):
        self.check_report("ad_id,installs\nA,100\nB,100\n", 1, 0, [], judge="installs")

    def test_meta_only(self):
        report = self.check_report(None, 1, 0, [])
        self.assertEqual(report["rank_by"], "results")
        self.assertEqual(report["markets"][0]["results"], 200)


if __name__ == "__main__":
    unittest.main()
