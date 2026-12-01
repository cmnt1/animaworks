"""Check whether the daily used-car report needs drafting or review."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

JST = timezone(timedelta(hours=9))
TASK_CODE = "ADM-USED-CAR-DAILY"


def load_record(animas_dir: Path, anima: str, kind: str, day: date) -> dict[str, Any]:
    path = animas_dir / anima / "state" / "task_results" / f"daily-used-car-{kind}-{day:%Y%m%d}.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8-sig"))
    except (FileNotFoundError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return record if isinstance(record, dict) else {}


def draft_status(draft: dict[str, Any], day: date) -> str | None:
    if (
        draft.get("status") != "done"
        or draft.get("task_code") != TASK_CODE
        or draft.get("report_date") != day.isoformat()
        or not draft.get("code")
    ):
        return None
    try:
        lines = Path(draft["report_path"]).read_text(encoding="utf-8-sig").splitlines()
        with Path(draft["source_json"]).open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        header = lines[1 : lines.index("---", 1)] if lines[0] == "---" else []
    except (FileNotFoundError, IndexError, KeyError, TypeError, ValueError):
        return None
    if digest != draft.get("source_json_sha256") or f"source_json_sha256: {digest}" not in header:
        return None
    return "complete" if "status: 完了" in header else "draft"


def decide(animas_dir: Path, mode: str, now: datetime, discord_channel: str | None = None) -> str:
    day = now.date()
    draft = load_record(animas_dir, "sora", "draft", day)
    status = draft_status(draft, day)
    if mode == "draft":
        if status is not None:
            return f"NOOP_ALREADY_CREATED: {day} {draft['code']}"
        return f"RUN_DRAFT: {day} slot={now:%H:%M}"

    if status is None:
        return f"NOT_READY: {day} no validated draft"
    code = draft["code"]
    review = load_record(animas_dir, "sakura", "review", day)
    if (
        review.get("report_date") == day.isoformat()
        and review.get("code") == code
        and review.get("source_json_sha256") == draft["source_json_sha256"]
    ):
        discord = review.get("discord")
        if (
            status == "complete"
            and isinstance(discord, dict)
            and discord.get("message_id")
            and str(discord.get("channel_id")) == discord_channel
            and discord.get("status") in {"sent_confirmed", "verified_existing"}
        ):
            return f"NOOP_ALREADY_REPORTED: {day} {code}"
        if review.get("status") == "hold":
            return f"HOLD_REVIEW_PENDING: {day} {code} unchanged"
    return f"RUN_REVIEW: {day} {code} slot={now:%H:%M}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("draft", "review"))
    parser.add_argument("--animas-dir", type=Path, required=True)
    parser.add_argument("--discord-channel")
    args = parser.parse_args()
    if args.mode == "review" and not args.discord_channel:
        parser.error("--discord-channel is required for review")
    print(decide(args.animas_dir, args.mode, datetime.now(JST), args.discord_channel))


if __name__ == "__main__":
    main()
