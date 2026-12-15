"""HTML (Jinja2) -> PDF. WeasyPrint when its native libraries are present, else headless Edge/Chrome."""

import base64
import os
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.errors import AppError
from app.exporters.document import Context, Page

_env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                   autoescape=select_autoescape(default=True, default_for_string=True))

BROWSERS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)


@lru_cache
def _weasyprint() -> Any:
    try:
        import contextlib
        import io

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            import weasyprint
        return weasyprint
    except (ImportError, OSError):
        return None


def _browser() -> str | None:
    configured = os.environ.get("FSAT_PDF_BROWSER")
    if configured:
        return configured
    found = next((shutil.which(n) for n in ("msedge", "chromium", "chromium-browser", "google-chrome")
                  if shutil.which(n)), None)
    return found or next((p for p in BROWSERS if Path(p).exists()), None)


def engine_name() -> str | None:
    return "weasyprint" if _weasyprint() else ("browser" if _browser() else None)


def render_html(pages: list[Page], ctx: Context, toc: bool = False, logo_path: str | None = None) -> str:
    logo = None
    if logo_path and Path(logo_path).is_file():
        suffix = Path(logo_path).suffix.lstrip(".") or "png"
        logo = f"data:image/{suffix};base64," + base64.b64encode(Path(logo_path).read_bytes()).decode()
    return _env.get_template("document.html.j2").render(
        pages=pages, header_lines=ctx.header_lines, draft=ctx.draft, toc=toc, logo=logo,
        title=f"Emploi du temps {ctx.year}")


def html_to_pdf(html: str) -> bytes:
    weasyprint = _weasyprint()
    if weasyprint:
        return bytes(weasyprint.HTML(string=html).write_pdf())
    browser = _browser()
    if not browser:
        raise AppError("Export PDF indisponible : installez les bibliothèques GTK (WeasyPrint) ou Edge/Chrome, "
                       "ou utilisez l'export Excel.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        source, target = Path(folder) / "doc.html", Path(folder) / "doc.pdf"
        source.write_text(html, encoding="utf-8")
        subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--no-first-run",
             f"--user-data-dir={Path(folder) / 'profile'}", f"--print-to-pdf={target}", source.as_uri()],
            check=True, capture_output=True, timeout=120)
        if not target.exists():
            raise AppError("La génération du PDF a échoué.")
        return target.read_bytes()
