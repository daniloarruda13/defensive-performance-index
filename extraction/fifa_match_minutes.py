"""Build and load authoritative FIFA match-duration and player-exposure data.

The FIFA calendar endpoint identifies whether a match ended in normal time,
extra time, or penalties. The live endpoint identifies starters and every
player-on/player-off substitution event. Together they allow nominal exposure
to be calculated consistently as an interval on a 90- or 120-minute clock.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import time
import unicodedata
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = SCRIPT_DIR.parent / "data" / "sources"

TOURNAMENTS = {
    "U_17": {
        "id_competition": "102",
        "id_season": "290184",
        "expected_matches": 104,
        "expected_extra_time_matches": 0,
        "extra_time_before_penalties": False,
    },
    "ADULT_WC_2022": {
        "id_competition": "17",
        "id_season": "255711",
        "expected_matches": 64,
        "expected_extra_time_matches": 5,
        "extra_time_before_penalties": True,
    },
    "ADULT_WC_2026": {
        "id_competition": "17",
        "id_season": "285023",
        "expected_matches": 104,
        "expected_extra_time_matches": 9,
        "extra_time_before_penalties": True,
    },
}

LEVEL_ALIASES = {
    "U17": "U_17",
    "U_17": "U_17",
    "FWC_2022": "ADULT_WC_2022",
    "ADULT_WC_2022": "ADULT_WC_2022",
    "FWC_2026": "ADULT_WC_2026",
    "ADULT_WC_2026": "ADULT_WC_2026",
}

TEAM_ALIASES = {
    "capeverde": "caboverde",
    "iriran": "iran",
    "koreadpr": "dprkorea",
    "southkorea": "korearepublic",
    "uae": "unitedarabemirates",
    "unitedstates": "usa",
    "unitedstatesofamerica": "usa",
}

# The 2022 feed uses Position=4 for players listed as substitutes rather than
# assigning their playing line. Starter positions remain 0-3 in all feeds.
FIFA_POSITION_LABELS = {
    0: "GK",
    1: "DF",
    2: "MF",
    3: "FW",
    4: "SUB",
}

MATCH_METADATA_COLUMNS = [
    "level",
    "match_number",
    "fifa_match_id",
    "fifa_stage_id",
    "fifa_stage",
    "fifa_group",
    "fifa_date_utc",
    "fifa_local_date",
    "fifa_stadium",
    "fifa_stadium_city",
    "fifa_attendance",
    "fifa_result_type",
    "fifa_match_time",
    "fifa_home_team",
    "fifa_away_team",
    "fifa_home_abbreviation",
    "fifa_away_abbreviation",
    "fifa_home_tactics",
    "fifa_away_tactics",
    "fifa_home_score",
    "fifa_away_score",
    "fifa_home_penalty_score",
    "fifa_away_penalty_score",
    "went_to_extra_time",
    "match_status",
    "match_duration_minutes",
    "fifa_calendar_url",
    "fifa_live_url",
]

PLAYER_EXPOSURE_COLUMNS = [
    "level",
    "match_number",
    "fifa_match_id",
    "match_duration_minutes",
    "went_to_extra_time",
    "match_status",
    "team",
    "team_key",
    "player_number",
    "fifa_player_id",
    "fifa_player_name",
    "fifa_role",
    "fifa_starting",
    "fifa_position_code",
    "fifa_position",
    "fifa_captain",
    "fifa_field_status",
    "substitution_on_minute_raw",
    "substitution_on_minute",
    "substitution_on_minute_source",
    "substitution_on_period",
    "substitution_off_minute_raw",
    "substitution_off_minute",
    "substitution_off_minute_source",
    "substitution_off_period",
    "api_substitution_observed",
    "minutes_played_api",
    "minutes_played_source",
    "fifa_live_url",
]


def canonical_level(value: Any) -> str:
    text = str(value).strip().upper().replace("-", "_")
    return LEVEL_ALIASES.get(text, text)


def normalize_team_key(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = text.encode("ascii", "ignore").decode("ascii")
    key = re.sub(r"[^a-zA-Z0-9]", "", text).lower()
    return TEAM_ALIASES.get(key, key)


def normalize_player_number(value: Any) -> str:
    text = str(value or "").strip()
    try:
        return str(int(float(text)))
    except (TypeError, ValueError):
        return text


def api_value(value: Any, default: Any = None) -> Any:
    while isinstance(value, list):
        if not value:
            return default
        value = value[0]
    return default if value is None else value


def api_description(value: Any) -> str:
    item = api_value(value, {})
    if isinstance(item, dict):
        return str(item.get("Description") or "")
    return ""


def as_int(value: Any) -> int | None:
    value = api_value(value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def as_bool(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def parse_nominal_minute(value: Any, match_duration: int) -> int | None:
    match = re.match(r"\s*(\d+)", str(value or ""))
    if not match:
        return None
    return min(int(match.group(1)), match_duration)


def parse_substitution_minute(
    value: Any,
    period: int | None,
    match_duration: int,
) -> tuple[int | None, str]:
    minute = parse_nominal_minute(value, match_duration)
    if minute is not None:
        return minute, "fifa_minute"

    # FIFA leaves Minute blank for substitutions made at a period boundary.
    # An audit of all 104 World Cup 2026 live-match records found these three
    # boundary codes and no others: halftime, before extra time, and the
    # extra-time interval. Keep the mapping explicit so an unknown code fails
    # instead of silently assigning an incorrect exposure.
    period_boundaries = {
        4: (45, "fifa_period_4_halftime"),
        17: (90, "fifa_period_17_before_extra_time"),
        8: (105, "fifa_period_8_extra_time_halftime"),
    }
    boundary = period_boundaries.get(period)
    if boundary is not None and boundary[0] <= match_duration:
        return boundary
    return None, "missing_fifa_minute"


def fetch_json(url: str, retries: int = 3, timeout: int = 45) -> dict:
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 FIFA-report-research-extractor/1.0",
        },
    )
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(attempt * 2)
    raise RuntimeError(f"Could not retrieve FIFA API URL after {retries} attempts: {url}") from last_error


def classify_match(config: dict, result_type: int | None) -> tuple[bool, str, int]:
    went_to_extra_time = bool(
        config["extra_time_before_penalties"] and result_type in {2, 3}
    )
    if went_to_extra_time and result_type == 2:
        status = "extra_time_then_penalties"
    elif went_to_extra_time and result_type == 3:
        status = "extra_time"
    elif result_type == 2:
        status = "penalties_after_normal_time"
    else:
        status = "normal_time"
    return went_to_extra_time, status, 120 if went_to_extra_time else 90


def calendar_rows(level: str, config: dict) -> list[dict]:
    url = (
        "https://api.fifa.com/api/v3/calendar/matches"
        f"?language=en&count=500&idSeason={config['id_season']}"
    )
    payload = fetch_json(url)
    matches = payload.get("Results") or []
    rows = []
    for match in matches:
        match_number = as_int(match.get("MatchNumber"))
        if match_number is None:
            continue
        result_type = as_int(match.get("ResultType"))
        went_to_extra_time, status, duration = classify_match(config, result_type)
        id_competition = str(api_value(match.get("IdCompetition"), config["id_competition"]))
        id_season = str(api_value(match.get("IdSeason"), config["id_season"]))
        id_stage = str(api_value(match.get("IdStage"), ""))
        fifa_match_id = str(api_value(match.get("IdMatch"), ""))
        home = match.get("Home") or {}
        away = match.get("Away") or {}
        stadium = match.get("Stadium") or {}
        live_url = (
            "https://api.fifa.com/api/v3/live/football/"
            f"{id_competition}/{id_season}/{id_stage}/{fifa_match_id}?language=en"
        )
        rows.append(
            {
                "level": level,
                "match_number": match_number,
                "fifa_match_id": fifa_match_id,
                "fifa_stage_id": id_stage,
                "fifa_stage": api_description(match.get("StageName")),
                "fifa_group": api_description(match.get("GroupName")),
                "fifa_date_utc": str(api_value(match.get("Date"), "")),
                "fifa_local_date": str(api_value(match.get("LocalDate"), "")),
                "fifa_stadium": api_description(stadium.get("Name")),
                "fifa_stadium_city": api_description(stadium.get("CityName")),
                "fifa_attendance": str(api_value(match.get("Attendance"), "")),
                "fifa_result_type": result_type,
                "fifa_match_time": str(api_value(match.get("MatchTime"), "")),
                "fifa_home_team": str(api_value(home.get("ShortClubName"), "")),
                "fifa_away_team": str(api_value(away.get("ShortClubName"), "")),
                "fifa_home_abbreviation": str(api_value(home.get("Abbreviation"), "")),
                "fifa_away_abbreviation": str(api_value(away.get("Abbreviation"), "")),
                "fifa_home_tactics": str(api_value(home.get("Tactics"), "")),
                "fifa_away_tactics": str(api_value(away.get("Tactics"), "")),
                "fifa_home_score": as_int(match.get("HomeTeamScore")),
                "fifa_away_score": as_int(match.get("AwayTeamScore")),
                "fifa_home_penalty_score": as_int(match.get("HomeTeamPenaltyScore")),
                "fifa_away_penalty_score": as_int(match.get("AwayTeamPenaltyScore")),
                "went_to_extra_time": went_to_extra_time,
                "match_status": status,
                "match_duration_minutes": duration,
                "fifa_calendar_url": url,
                "fifa_live_url": live_url,
            }
        )
    return rows


def team_exposure_rows(team: dict, match: dict) -> list[dict]:
    players = team.get("Players") or []
    substitutions = team.get("Substitutions") or []
    duration = int(match["match_duration_minutes"])
    team_name = str(api_value(team.get("ShortClubName"), ""))
    roster_player_ids = {
        str(api_value(player.get("IdPlayer"), "")) for player in players
    }

    events_on: dict[str, list[tuple[int, str, str, int | None]]] = {}
    events_off: dict[str, list[tuple[int, str, str, int | None]]] = {}
    for event in substitutions:
        raw_minute = str(api_value(event.get("Minute"), ""))
        period = as_int(event.get("Period"))
        minute, minute_source = parse_substitution_minute(
            raw_minute,
            period,
            duration,
        )
        if minute is None:
            raise RuntimeError(
                f"FIFA substitution has no interpretable minute in "
                f"{match['level']} match {match['match_number']} ({team_name}): "
                f"Minute={raw_minute!r}, Period={period!r}, "
                f"IdPlayerOff={api_value(event.get('IdPlayerOff'), '')!r}, "
                f"IdPlayerOn={api_value(event.get('IdPlayerOn'), '')!r}."
            )
        player_on = str(api_value(event.get("IdPlayerOn"), ""))
        player_off = str(api_value(event.get("IdPlayerOff"), ""))
        if not player_on or not player_off:
            raise RuntimeError(
                f"Incomplete FIFA substitution IDs in {match['level']} match "
                f"{match['match_number']} ({team_name}) at minute {minute}: "
                f"IdPlayerOff={player_off!r}, IdPlayerOn={player_on!r}."
            )
        unknown_ids = {
            player_id for player_id in (player_on, player_off)
            if player_id and player_id not in roster_player_ids
        }
        if unknown_ids:
            raise RuntimeError(
                f"FIFA substitution references player IDs absent from the roster in "
                f"{match['level']} match {match['match_number']} ({team_name}): "
                + ", ".join(sorted(unknown_ids))
            )
        if player_on:
            events_on.setdefault(player_on, []).append(
                (minute, raw_minute, minute_source, period)
            )
        if player_off:
            events_off.setdefault(player_off, []).append(
                (minute, raw_minute, minute_source, period)
            )

    rows = []
    for player in players:
        player_id = str(api_value(player.get("IdPlayer"), ""))
        status = as_int(player.get("Status"))
        if status not in {1, 2}:
            raise RuntimeError(
                f"Unknown FIFA roster status in {match['level']} match "
                f"{match['match_number']} ({team_name}): player {player_id}, "
                f"Status={status!r}."
            )
        position_code = as_int(player.get("Position"))
        position = FIFA_POSITION_LABELS.get(position_code)
        if position is None:
            raise RuntimeError(
                f"Unknown FIFA position code in {match['level']} match "
                f"{match['match_number']} ({team_name}): player {player_id}, "
                f"Position={position_code!r}."
            )
        starting = status == 1
        on_events = sorted(events_on.get(player_id, []))
        off_events = sorted(events_off.get(player_id, []))

        if starting:
            on_minute = 0
            on_raw = "0'"
            on_source = "starting_lineup"
            on_period = None
        elif on_events:
            on_minute, on_raw, on_source, on_period = on_events[0]
        else:
            on_minute, on_raw, on_source, on_period = None, "", "unused_substitute", None

        valid_off_events = [event for event in off_events if on_minute is None or event[0] >= on_minute]
        if valid_off_events:
            off_minute, off_raw, off_source, off_period = valid_off_events[0]
        elif on_minute is not None:
            off_minute, off_raw, off_source, off_period = (
                duration,
                f"{duration}'",
                "match_end",
                None,
            )
        else:
            off_minute, off_raw, off_source, off_period = (
                None,
                "",
                "unused_substitute",
                None,
            )

        if on_minute is None:
            minutes_played = 0
            source = "fifa_api_unused_substitute"
        else:
            minutes_played = max(min(off_minute - on_minute, duration), 0)
            source = (
                "fifa_api_substitution_interval"
                if on_events or off_events
                else "fifa_api_full_match"
            )

        rows.append(
            {
                "level": match["level"],
                "match_number": match["match_number"],
                "fifa_match_id": match["fifa_match_id"],
                "match_duration_minutes": duration,
                "went_to_extra_time": match["went_to_extra_time"],
                "match_status": match["match_status"],
                "team": team_name,
                "team_key": normalize_team_key(team_name),
                "player_number": normalize_player_number(player.get("ShirtNumber")),
                "fifa_player_id": player_id,
                "fifa_player_name": api_description(player.get("PlayerName")),
                "fifa_role": "starter" if starting else "substitute",
                "fifa_starting": starting,
                "fifa_position_code": position_code,
                "fifa_position": position,
                "fifa_captain": as_bool(api_value(player.get("Captain"), False)),
                "fifa_field_status": as_int(player.get("FieldStatus")),
                "substitution_on_minute_raw": on_raw,
                "substitution_on_minute": on_minute,
                "substitution_on_minute_source": on_source,
                "substitution_on_period": on_period,
                "substitution_off_minute_raw": off_raw,
                "substitution_off_minute": off_minute,
                "substitution_off_minute_source": off_source,
                "substitution_off_period": off_period,
                "api_substitution_observed": bool(on_events or off_events),
                "minutes_played_api": minutes_played,
                "minutes_played_source": source,
                "fifa_live_url": match["fifa_live_url"],
            }
        )
    return rows


def player_exposure_rows(match: dict) -> list[dict]:
    payload = fetch_json(match["fifa_live_url"])
    return team_exposure_rows(payload.get("HomeTeam") or {}, match) + team_exposure_rows(
        payload.get("AwayTeam") or {}, match
    )


def write_rows(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def load_match_metadata(path: Path) -> dict[tuple[str, int], dict]:
    if not path.exists():
        raise FileNotFoundError(f"Missing FIFA match metadata: {path}")
    lookup = {}
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        required_columns = {
            "fifa_group",
            "fifa_date_utc",
            "fifa_local_date",
            "fifa_stadium",
            "fifa_stadium_city",
            "fifa_home_tactics",
            "fifa_away_tactics",
            "fifa_home_score",
            "fifa_away_score",
        }
        missing_columns = required_columns - set(reader.fieldnames or [])
        if missing_columns:
            raise RuntimeError(
                "FIFA match cache predates API-owned match metadata; missing "
                f"{', '.join(sorted(missing_columns))}. Rerun fifa_match_minutes.py."
            )
        for row in reader:
            level = canonical_level(row.get("level") or row.get("level_raw"))
            match_number = as_int(row.get("match_number"))
            if match_number is None:
                continue
            row["level"] = level
            row["match_number"] = match_number
            row["match_duration_minutes"] = int(row["match_duration_minutes"])
            row["went_to_extra_time"] = as_bool(row.get("went_to_extra_time"))
            key = (level, match_number)
            if key in lookup:
                raise ValueError(f"Duplicate FIFA match metadata key: {key}")
            lookup[key] = row
    return lookup


def load_player_exposures(path: Path) -> dict[tuple[str, int, str, str], dict]:
    if not path.exists():
        raise FileNotFoundError(f"Missing FIFA player exposure data: {path}")
    lookup = {}
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        required_columns = {
            "fifa_player_id",
            "fifa_role",
            "fifa_position_code",
            "fifa_position",
            "fifa_captain",
            "fifa_field_status",
            "minutes_played_api",
            "minutes_played_source",
            "api_substitution_observed",
            "substitution_on_minute_raw",
            "substitution_on_minute",
            "substitution_on_minute_source",
            "substitution_on_period",
            "substitution_off_minute_raw",
            "substitution_off_minute",
            "substitution_off_minute_source",
            "substitution_off_period",
        }
        missing_columns = required_columns - set(reader.fieldnames or [])
        if missing_columns:
            raise RuntimeError(
                "FIFA player exposure cache predates substitution reconciliation; "
                f"missing {', '.join(sorted(missing_columns))}. Rerun "
                "fifa_match_minutes.py."
            )
        for row in reader:
            level = canonical_level(row.get("level") or row.get("level_raw"))
            match_number = as_int(row.get("match_number"))
            if match_number is None:
                continue
            team_key = normalize_team_key(row.get("team_key") or row.get("team"))
            player_number = normalize_player_number(
                row.get("player_number") or row.get("number")
            )
            row["level"] = level
            row["match_number"] = match_number
            row["team_key"] = team_key
            row["player_number"] = player_number
            row["minutes_played_api"] = as_int(row.get("minutes_played_api"))
            row["fifa_position_code"] = as_int(row.get("fifa_position_code"))
            row["fifa_captain"] = as_bool(row.get("fifa_captain"))
            row["fifa_field_status"] = as_int(row.get("fifa_field_status"))
            row["substitution_on_minute"] = as_int(row.get("substitution_on_minute"))
            row["substitution_off_minute"] = as_int(row.get("substitution_off_minute"))
            row["substitution_on_period"] = as_int(row.get("substitution_on_period"))
            row["substitution_off_period"] = as_int(row.get("substitution_off_period"))
            row["api_substitution_observed"] = as_bool(
                row.get("api_substitution_observed")
            )
            key = (level, match_number, team_key, player_number)
            if key in lookup:
                raise ValueError(f"Duplicate FIFA player exposure key: {key}")
            lookup[key] = row
    return lookup


def validate_calendar(level: str, config: dict, rows: list[dict], filtered: bool) -> None:
    keys = {(row["level"], row["match_number"]) for row in rows}
    if len(keys) != len(rows):
        raise RuntimeError(f"FIFA returned duplicate match numbers for {level}.")
    if filtered:
        return
    if len(rows) != config["expected_matches"]:
        raise RuntimeError(
            f"{level}: expected {config['expected_matches']} matches, received {len(rows)}."
        )
    extra_time_count = sum(bool(row["went_to_extra_time"]) for row in rows)
    if extra_time_count != config["expected_extra_time_matches"]:
        raise RuntimeError(
            f"{level}: expected {config['expected_extra_time_matches']} extra-time matches, "
            f"received {extra_time_count}."
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Cache FIFA match duration and player on-field exposure data."
    )
    parser.add_argument(
        "--levels",
        nargs="+",
        choices=sorted(TOURNAMENTS),
        default=list(TOURNAMENTS),
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--match-number-min", type=int, default=None)
    parser.add_argument("--match-number-max", type=int, default=None)
    parser.add_argument(
        "--metadata-only",
        action="store_true",
        help="Write match metadata without querying live player/substitution endpoints.",
    )
    args = parser.parse_args()

    metadata_rows = []
    exposure_rows = []
    filtered = args.match_number_min is not None or args.match_number_max is not None

    for level in args.levels:
        config = TOURNAMENTS[level]
        rows = calendar_rows(level, config)
        validate_calendar(level, config, rows, filtered=False)
        rows = [
            row
            for row in rows
            if (args.match_number_min is None or row["match_number"] >= args.match_number_min)
            and (args.match_number_max is None or row["match_number"] <= args.match_number_max)
        ]
        validate_calendar(level, config, rows, filtered=filtered)
        metadata_rows.extend(rows)
        print(f"[FIFA] {level}: retained {len(rows)} match records", flush=True)

        if not args.metadata_only:
            for index, match in enumerate(rows, start=1):
                exposure_rows.extend(player_exposure_rows(match))
                print(
                    f"[FIFA] {level} match {match['match_number']} "
                    f"({index}/{len(rows)}): player exposure cached",
                    flush=True,
                )

    metadata_path = args.output_dir / "fifa_match_metadata.csv"
    exposure_path = args.output_dir / "fifa_player_exposure.csv"
    write_rows(metadata_path, MATCH_METADATA_COLUMNS, metadata_rows)
    print(f"Saved {len(metadata_rows)} match records to {metadata_path}")
    if not args.metadata_only:
        write_rows(exposure_path, PLAYER_EXPOSURE_COLUMNS, exposure_rows)
        print(f"Saved {len(exposure_rows)} player exposure records to {exposure_path}")


if __name__ == "__main__":
    main()
