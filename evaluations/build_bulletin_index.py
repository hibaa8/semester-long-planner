"""Refresh structured prerequisite evidence from Columbia's public department indexes."""

import argparse
import asyncio
from datetime import date
import json
from pathlib import Path
import re

from bs4 import BeautifulSoup
import httpx

from planner.guardrails import public_evidence_get
from planner.programs import COLLEGE, ENGINEERING
from planner.sources import bulletin_sections


async def build():
    semaphore = asyncio.Semaphore(5)
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        async def fetch(url):
            for attempt in range(3):
                try:
                    async with semaphore:
                        response = await public_evidence_get(client, url)
                        response.raise_for_status()
                        return response.text
                except httpx.HTTPError:
                    if attempt == 2:
                        raise
                    await asyncio.sleep(attempt + 1)

        async def departments(root):
            html = await fetch(f"{root}/")
            path = root.removeprefix("https://bulletin.columbia.edu")
            urls = {f"https://bulletin.columbia.edu{link['href']}" for link in BeautifulSoup(html, "html.parser").select("a[href]")
                    if re.fullmatch(rf"{re.escape(path)}/[a-z0-9-]+/", link["href"])
                    and not link["href"].endswith(("/search/", "/key-course-listings/"))}
            if not urls:
                raise ValueError(f"Department index is empty: {root}")
            return sorted(urls)

        urls = [url for group in await asyncio.gather(departments(ENGINEERING), departments(COLLEGE)) for url in group]
        pages = await asyncio.gather(*(fetch(url) for url in urls), return_exceptions=True)
    catalog = {}
    unavailable = []
    for url, page in zip(urls, pages):
        if not isinstance(page, str):
            unavailable.append(url)
            print(f"Unavailable Bulletin page: {url} ({type(page).__name__})")
            continue
        templates = {}
        list(bulletin_sections(page, url, "", course_templates=templates, with_sections=False))
        for code, template in templates.items():
            if template.prerequisites is not None:
                catalog.setdefault(code, [url, template.credits, template.prerequisites,
                                          template.title, template.catalog_terms, template.catalog_expectations])
    return {"observed_on": date.today().isoformat(), "department_pages": len(urls) - len(unavailable), "unavailable": unavailable, "courses": catalog}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    index = asyncio.run(build())
    if len(index["courses"]) < 1000 or index["department_pages"] < 65:
        raise SystemExit("Bulletin coverage unexpectedly low.")
    courses = index.pop("courses")
    header = json.dumps(index, separators=(",", ":"), sort_keys=True)
    rows = [json.dumps({code: courses[code]}, separators=(",", ":"), ensure_ascii=False)[1:-1] for code in sorted(courses)]
    args.output.write_text(header[:-1] + ',"courses":{\n' + ',\n'.join(rows) + '\n}}\n', encoding="utf-8")
    print(f"{len(courses):,} course rules from {index['department_pages']} department pages")


if __name__ == "__main__":
    main()
