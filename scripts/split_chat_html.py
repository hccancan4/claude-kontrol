"""One-shot helper: split chat.html into chat.html + static/styles.css + static/app.js.

Verbatim extraction:
  - Content between the LAST <style>...</style> in <head> → static/styles.css
  - Content of the inline <script>...</script> in <body> (the big one without
    src=) → static/app.js
  - Original chat.html replaced with link/script-src references.

The original is backed up to chat.html.bak before any write.
Idempotent: if chat.html already references /static/styles.css, exits no-op.

Run from repo root:  python scripts/split_chat_html.py
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML_PATH = ROOT / "chat.html"
CSS_OUT = ROOT / "static" / "styles.css"
JS_OUT = ROOT / "static" / "app.js"
BACKUP = ROOT / "chat.html.bak"


def main():
    src = HTML_PATH.read_text(encoding="utf-8")

    if 'href="/static/styles.css"' in src and 'src="/static/app.js"' in src:
        print("chat.html already split — nothing to do.")
        return

    # ---- Find the <style>...</style> block in <head> ----
    style_re = re.compile(r"[ \t]*<style>(.*?)</style>", re.DOTALL)
    m_style = style_re.search(src)
    if not m_style:
        raise SystemExit("No <style> block found in chat.html")
    style_body = m_style.group(1)

    # ---- Find inline (no src=) <script>...</script> block ----
    # Match <script> with no attributes (the inline app code) — skip the two
    # CDN scripts which have src=.
    script_re = re.compile(r"[ \t]*<script>(.*?)</script>", re.DOTALL)
    m_script = script_re.search(src)
    if not m_script:
        raise SystemExit("No inline <script> block found in chat.html")
    script_body = m_script.group(1)

    # ---- Backup original (only first time) ----
    if not BACKUP.exists():
        shutil.copy2(HTML_PATH, BACKUP)
        print(f"Backed up original  ->  {BACKUP.name}")

    # ---- Write extracted files ----
    # Strip leading/trailing blank lines but otherwise preserve content verbatim.
    CSS_OUT.write_text(style_body.strip("\n") + "\n", encoding="utf-8")
    JS_OUT.write_text(script_body.strip("\n") + "\n", encoding="utf-8")
    print(f"Wrote {CSS_OUT.relative_to(ROOT)}  ({CSS_OUT.stat().st_size} bytes)")
    print(f"Wrote {JS_OUT.relative_to(ROOT)}  ({JS_OUT.stat().st_size} bytes)")

    # ---- Replace blocks in HTML ----
    new_html = (
        src[: m_style.start()]
        + '    <link rel="stylesheet" href="/static/styles.css">'
        + src[m_style.end() : m_script.start()]
        + '<script src="/static/app.js" defer></script>'
        + src[m_script.end() :]
    )
    HTML_PATH.write_text(new_html, encoding="utf-8")
    new_lines = new_html.count("\n") + 1
    print(f"Rewrote chat.html  ({new_lines} lines, was 2685)")


if __name__ == "__main__":
    main()
