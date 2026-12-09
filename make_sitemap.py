"""Write site/sitemap.xml for the public page.

Runs before every `wrangler deploy` (the build command in wrangler.jsonc), so
the sitemap always ships with an up-to-date last-modified date: the newest of
the last commit touching the page or its results, today when those have
uncommitted changes, and the time site/data was last rebuilt.
"""

from datetime import date, datetime, timezone
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
SITE_URL = "https://inkwind.apoorvdarshan.com/"
TRACKED = ["site", "results"]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def last_modified() -> date:
    dates = []
    committed = git("log", "-1", "--format=%cs", "--", *TRACKED)
    if committed:
        dates.append(date.fromisoformat(committed))
    if git("status", "--porcelain", "--", *TRACKED):
        dates.append(datetime.now(timezone.utc).date())
    status = ROOT / "site" / "data" / "status.json"
    if status.exists():
        dates.append(datetime.fromtimestamp(status.stat().st_mtime, timezone.utc).date())
    if not dates:
        raise SystemExit("make_sitemap: no history or site data to date the page")
    return max(dates)


def main() -> None:
    lastmod = last_modified().isoformat()
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url>\n    <loc>{SITE_URL}</loc>\n    <lastmod>{lastmod}</lastmod>\n  </url>\n"
        "</urlset>\n"
    )
    (ROOT / "site" / "sitemap.xml").write_text(xml)
    print(f"sitemap.xml: {SITE_URL} last modified {lastmod}")


if __name__ == "__main__":
    main()
