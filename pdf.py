"""HTML file to a one-inch-margin PDF: python pdf.py in.html out.pdf"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); g = b.new_page(); g.goto(Path(sys.argv[1]).resolve().as_uri())
    g.pdf(path=sys.argv[2], format="Letter", margin=dict(top="1in", bottom="1in", left="1in", right="1in")); b.close()
