import unittest

from thai_ocr.report import render


class ReportTest(unittest.TestCase):
    def test_comparison(self):
        runs = [dict(name=n, pages=679, success=s, calls=c, first=f, seconds=t, cost_usd=d)
                for n, s, c, f, t, d in (("Typhoon R1", 678, 696, 667, 439.4, None),
                                        ("Typhoon R2", 679, 694, 666, 443.7, None),
                                        ("Gemini 3.5 Flash-Lite", 677, 681, 677, 197.05, 1.53248))]
        html = render(dict(title="Example", source="Replay", reliability=runs))
        for metric in ("99.93%", "99.71%", "2.24×", "$2.26", "Unmeasured", "7m 22s"):
            self.assertIn(metric, html)
        self.assertNotIn("ThaiOCRBench accuracy", html)

    def test_accuracy_summary_uses_optimized(self):
        scores = [dict(name=n, pages=197, success=197, cer=c, ordered_cer=.08,
                       numbers=2900, missed=m)
                  for n, c, m in (("Registered", .0988, 566), ("Optimized", .0694, 133),
                                  ("Gemini 3.5 Flash-Lite", .0805, 210))]
        html = render(dict(title="Example", source="Replay", accuracy=scores))
        summary, detail = html.split("ThaiOCRBench accuracy")
        for value in ("93.06%", "91.95%", "95.41%", "92.76%"):
            self.assertIn(value, summary)
        self.assertNotIn("90.12%", summary)
        self.assertIn("90.12%", detail)
        self.assertIn("Typhoon + Qwen (Registered)", detail)

    def test_partial(self):
        row = dict(name="Optimized", pages=197, success=197, cer=.069445, ordered_cer=.08309,
                   numbers=2900, missed=133)
        html = render(dict(title="<script>", source="A & B", accuracy=[row]))
        for label in ("&lt;script&gt;", "A &amp; B", "93.06%", "95.41%", "8.31%"):
            self.assertIn(label, html)
        self.assertNotIn("<script>", html)
        self.assertNotIn("Executive summary", html)
