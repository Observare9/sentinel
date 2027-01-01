"""Keep the README's evidence, source and chart links reproducible offline."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class DocumentationTests(unittest.TestCase):
    def test_local_links_and_evidence_sections(self):
        for name in ("README.md", "bench/README.md", "evidence/README.md", "mqtt-remediation.md"):
            page = ROOT / name
            for link in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
                if link.startswith(("https://", "http://")):
                    continue
                with self.subTest(page=name, link=link):
                    path, _, section = link.partition("#")
                    target = (page.parent / path).resolve() if path else page
                    self.assertTrue(target.is_relative_to(ROOT) and target.is_file())
                    if section and target.suffix == ".md":
                        headings = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.M)
                        anchors = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-")
                                   for h in headings}
                        self.assertIn(section, anchors)
