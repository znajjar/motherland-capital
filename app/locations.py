"""Secret-backed location dataset loader and schema validator."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path


def parse_locations_json(raw_text: str) -> bytes:
    """Validate and normalize a locations JSON string into compact UTF-8 bytes."""
    data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError("Locations payload must be a JSON object.")

    members = data.get("members")
    if not isinstance(members, list) or not members:
        raise ValueError("Locations payload must contain a non-empty 'members' list.")

    cleaned_members = []
    seen_ids: set[str] = set()
    for i, member in enumerate(members):
        if not isinstance(member, dict):
            raise ValueError(f"members[{i}] must be an object.")
        mid = str(member.get("id", "")).strip()
        name = str(member.get("name", "")).strip()
        if not mid or not name:
            raise ValueError(f"members[{i}] requires non-empty 'id' and 'name'.")
        if mid in seen_ids:
            raise ValueError(f"Duplicate member id: {mid!r}")
        seen_ids.add(mid)

        lat = float(member["lat"])
        lon = float(member["lon"])
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise ValueError(f"members[{i}] coordinates out of range.")

        cleaned_members.append(
            {
                "id": mid,
                "name": name,
                "lat": lat,
                "lon": lon,
                "area": str(member.get("area", "")),
                "labelPos": str(member.get("labelPos", "top")),
            }
        )

    raw_eras = data.get("eras")
    cleaned_eras = []
    if isinstance(raw_eras, list) and raw_eras:
        for i, era in enumerate(raw_eras):
            if not isinstance(era, dict):
                raise ValueError(f"eras[{i}] must be an object.")
            entry: dict[str, object] = {
                "idx": i,
                "tickDay": str(era.get("tickDay", f"Step {i}")),
                "tickYr": str(era.get("tickYr", "")),
                "dateLabel": str(era.get("dateLabel", era.get("fullDate", f"Step {i}"))),
                "fullDate": str(era.get("fullDate", era.get("dateLabel", f"Step {i}"))),
                "event": str(era.get("event", "")),
                "moverId": era.get("moverId"),
            }
            if era.get("subtitle"):
                entry["subtitle"] = str(era["subtitle"])
            if entry["moverId"] is not None:
                mover_id = str(entry["moverId"])
                if mover_id not in seen_ids:
                    raise ValueError(f"eras[{i}].moverId {mover_id!r} not found in members.")
                entry["moverId"] = mover_id
                frm = era.get("from")
                if not isinstance(frm, dict):
                    raise ValueError(f"eras[{i}] with moverId requires 'from' coordinates.")
                flat = float(frm["lat"])
                flon = float(frm["lon"])
                if not (-90.0 <= flat <= 90.0 and -180.0 <= flon <= 180.0):
                    raise ValueError(f"eras[{i}].from coordinates out of range.")
                entry["from"] = {"lat": flat, "lon": flon}
            cleaned_eras.append(entry)
    else:
        cleaned_eras.append(
            {
                "idx": 0,
                "tickDay": "Current",
                "tickYr": "",
                "dateLabel": "Current positions",
                "fullDate": "Current positions",
                "event": "Current map",
                "subtitle": "Current active locations",
                "moverId": None,
            }
        )

    return json.dumps(
        {"members": cleaned_members, "eras": cleaned_eras},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def load_locations_from_env() -> bytes:
    """Load locations secret from LOCATIONS_FILE, LOCATIONS_JSON_B64, or LOCATIONS_JSON."""
    loc_file = os.environ.get("LOCATIONS_FILE", "").strip()
    if loc_file:
        return parse_locations_json(Path(loc_file).read_text(encoding="utf-8"))

    loc_b64 = os.environ.get("LOCATIONS_JSON_B64", "").strip()
    if loc_b64:
        return parse_locations_json(base64.b64decode(loc_b64).decode("utf-8"))

    loc_json = os.environ.get("LOCATIONS_JSON", "").strip()
    if loc_json:
        return parse_locations_json(loc_json)

    raise ValueError(
        "Missing locations secret. Set LOCATIONS_FILE, LOCATIONS_JSON_B64, or LOCATIONS_JSON."
    )
