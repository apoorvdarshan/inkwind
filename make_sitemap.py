"""Write site/sitemap.xml for the public page.

Runs before every `wrangler deploy` (the build command in wrangler.jsonc), so
the sitemap always ships with up-to-date last-modified dates. Per page: the
newest of the last commit touching its files, today when those have
uncommitted changes, and (for the results page) when site/data was rebuilt.
"""

from datetime import date, datetime, timezone
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
SITE_URL = "https://inkwind.apoorvdarshan.com/"
# Each page and the paths whose changes change it.
PAGES = {
    "": ["site/index.html", "site/app.js", "site/styles.css", "site/og.jpg", "results"],
    "use/": ["site/use", "site/styles.css", "results"],
}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def last_modified(paths: list[str], with_data: bool) -> date:
    dates = []
    committed = git("log", "-1", "--format=%cs", "--", *paths)
    if committed:
        dates.append(date.fromisoformat(committed))
    if git("status", "--porcelain", "--untracked-files=all", "--", *paths):
        dates.append(datetime.now(timezone.utc).date())
    status = ROOT / "site" / "data" / "status.json"
    if with_data and status.exists():
        dates.append(datetime.fromtimestamp(status.stat().st_mtime, timezone.utc).date())
    if not dates:
        raise SystemExit("make_sitemap: no history or site data to date the page")
    return max(dates)


def main() -> None:
    urls = []
    for page, paths in PAGES.items():
        lastmod = last_modified(paths, with_data=page == "").isoformat()
        urls.append(f"  <url>\n    <loc>{SITE_URL}{page}</loc>\n    <lastmod>{lastmod}</lastmod>\n  </url>\n")
        print(f"sitemap.xml: {SITE_URL}{page} last modified {lastmod}")
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(urls) + "</urlset>\n"
    )
    (ROOT / "site" / "sitemap.xml").write_text(xml)


if __name__ == "__main__":
    main()
