"""Build docs/architecture.pdf from docs/architecture.md via HTML + headless Edge."""
import shutil
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

import markdown
from pypdf import PdfReader

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = REPO_ROOT / "docs"
MD_PATH = DOCS_DIR / "architecture.md"
HTML_PATH = DOCS_DIR / "architecture.html"
PDF_PATH = DOCS_DIR / "architecture.pdf"
EDGE_PATH = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

CSS = """
@page {
  size: A4;
  margin: 2cm 1.8cm 2cm 1.8cm;
  @top-left {
    content: "Multi-Tenant Workflow Engine, Architecture Document";
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 8pt;
    color: #64748b;
  }
  @bottom-right {
    content: "Page " counter(page) " of " counter(pages);
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 8pt;
    color: #64748b;
  }
}
body {
  font-family: "Segoe UI", Arial, sans-serif;
  font-size: 10pt;
  line-height: 1.45;
  color: #0f172a;
}
h1 { font-size: 18pt; color: #1e1b4b; border-bottom: 2px solid #4f46e5; padding-bottom: 6px; margin-top: 0; }
h2 { font-size: 13.5pt; color: #1e293b; border-bottom: 1px solid #cbd5e1; padding-bottom: 3px; margin-top: 18px; page-break-after: avoid; }
h3 { font-size: 11pt; color: #334155; margin-top: 14px; page-break-after: avoid; }
h4 { font-size: 10pt; color: #334155; margin-top: 10px; page-break-after: avoid; }
table { width: 100%; border-collapse: collapse; margin: 6px 0 10px 0; font-size: 8pt; page-break-inside: avoid; }
th, td { border: 1px solid #cbd5e1; padding: 3px 5px; text-align: left; vertical-align: top; }
th { background: #f1f5f9; font-weight: 600; }
code { font-family: Consolas, "Courier New", monospace; font-size: 8pt; background: #f1f5f9; padding: 1px 3px; border-radius: 3px; }
pre { background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 4px; padding: 8px 10px; overflow-x: auto; page-break-inside: avoid; }
pre code { background: transparent; padding: 0; font-size: 8.5pt; line-height: 1.35; }
img { max-width: 100%; height: auto; display: block; margin: 10px auto; border: 1px solid #e2e8f0; border-radius: 4px; page-break-inside: avoid; }
"""


def main() -> None:
    md_text = MD_PATH.read_text(encoding="utf-8")
    body_html = markdown.markdown(
        md_text, extensions=["tables", "fenced_code"]
    )
    full_html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>Multi-Tenant Workflow Engine — Architecture Document</title>"
        f"<style>{CSS}</style></head><body>{body_html}</body></html>"
    )
    HTML_PATH.write_text(full_html, encoding="utf-8")

    prof_dir = Path(tempfile.gettempdir()) / f"edge-pdf-{uuid4().hex}"
    prof_dir.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            [
                str(EDGE_PATH),
                "--headless=new",
                "--no-first-run",
                "--no-default-browser-check",
                f"--user-data-dir={prof_dir}",
                "--disable-gpu",
                f"--print-to-pdf={PDF_PATH}",
                "--no-pdf-header-footer",
                HTML_PATH.resolve().as_uri(),
            ],
            check=True,
        )
    finally:
        shutil.rmtree(prof_dir, ignore_errors=True)

    reader = PdfReader(str(PDF_PATH))
    print(f"Generated {PDF_PATH} ({len(reader.pages)} pages)")
    for idx, page in enumerate(reader.pages, 1):
        first_line = (page.extract_text() or "").strip().splitlines()[0:2]
        print(f"  Page {idx}: {' | '.join(first_line)}")


if __name__ == "__main__":
    main()
