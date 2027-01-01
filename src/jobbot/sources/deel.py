"""Deel careers page parser (fallback since Ashby public board 'deel' returns 404).

Deel's main careers page (https://www.deel.com/careers/) embeds its active Ashby-backed
job records inside Next.js RSC script chunks."""

from __future__ import annotations

import json
import re
from typing import Any

from ..filters import parse_experience
from ..models import Job
from ..util import clean, parse_datetime

DEEL_CAREERS_URL = "https://www.deel.com/careers/"
_DEEL_JOB_LINK_RE = re.compile(
    r"https://jobs\.deel\.com/deel/job-details/([0-9a-f-]+)/application", re.I
)


def _extract_job_objects(html: str) -> list[dict[str, Any]]:
    """Extract embedded Deel job JSON dicts from Next.js RSC payload."""
    text = html.replace('\\"', '"').replace("\\\\", "\\")
    decoder = json.JSONDecoder()
    seen_pos: set[int] = set()
    objects: list[dict[str, Any]] = []
    for match in _DEEL_JOB_LINK_RE.finditer(text):
        # Walk backwards to the start of the enclosing JSON object with "title"
        start = text.rfind('{"id":"', 0, match.start())
        if start == -1 or start in seen_pos:
            start = text.rfind("{", 0, match.start())
        if start == -1 or start in seen_pos:
            continue
        seen_pos.add(start)
        try:
            obj, _ = decoder.raw_decode(text, start)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("external_link") and obj.get("title"):
            objects.append(obj)
    return objects


def parse_deel_careers_html(html: str) -> list[Job]:
    """Parse active Deel openings embedded in https://www.deel.com/careers/."""
    jobs: list[Job] = []
    seen_ids: set[str] = set()
    for item in _extract_job_objects(html):
        if item.get("is_listed") is False:
            continue
        url = str(item.get("external_link") or "").strip()
        title = clean(item.get("title"))
        if not title or not url:
            continue
        m = _DEEL_JOB_LINK_RE.search(url)
        job_id = m.group(1) if m else str(item.get("id") or url)
        if job_id in seen_ids:
            continue
        seen_ids.add(job_id)

        places: list[str] = []
        primary = clean(item.get("location_name"))
        if primary:
            places.append(primary)
        for loc in item.get("locations_list") or []:
            if isinstance(loc, dict):
                name = clean(loc.get("location") or loc.get("name"))
                if name:
                    places.append(name)
        location = "; ".join(dict.fromkeys(places))

        found = parse_experience(title)
        low, high = (found[0], found[1]) if found else (None, None)
        jobs.append(
            Job(
                source="ashby",
                source_label="Ashby",
                job_id=f"deel-{job_id}",
                title=title,
                company="Deel",
                location=location or "Remote",
                url=url,
                posted_at=parse_datetime(item.get("ashby_published_date") or item.get("ashby_updated_at")),
                remote=True if "remote" in location.lower() or "worldwide" in location.lower() else None,
                work_mode="remote" if "remote" in location.lower() else None,
                yoe_min=low,
                yoe_max=high,
            )
        )
    return jobs
