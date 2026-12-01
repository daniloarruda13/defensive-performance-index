import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
LOCAL_DEPS = SCRIPT_DIR / ".deps"
if LOCAL_DEPS.exists():
    sys.path.insert(0, str(LOCAL_DEPS))

import fitz
import pdfplumber
import pandas as pd
import numpy as np
import re 
import argparse
import zipfile
from xml.sax.saxutils import escape

from fifa_match_minutes import (
    canonical_level,
    load_match_metadata,
    load_player_exposures,
    normalize_player_number,
    normalize_team_key,
)

# ======================================================
# COLUMN DEFINITIONS
# ======================================================
EXPECTED_COLUMNS = [
    "match_number", "game", "level", "group_stage", "match_date", "kick_off",
    "stadium", "source_pdf", "team", "number", "player_name",
    "position", "role", "minutes_played", "minutes_played_api",
    "minutes_played_source", "match_duration_minutes",
    "went_to_extra_time", "match_status", "fifa_match_id",
    "fifa_stage_id", "fifa_stage", "fifa_group", "fifa_date_utc",
    "fifa_local_date", "fifa_stadium", "fifa_stadium_city",
    "fifa_attendance", "fifa_result_type", "fifa_match_time",
    "fifa_home_team", "fifa_away_team", "fifa_home_abbreviation",
    "fifa_away_abbreviation", "fifa_home_tactics", "fifa_away_tactics",
    "fifa_home_score", "fifa_away_score", "fifa_home_penalty_score",
    "fifa_away_penalty_score", "fifa_calendar_url", "fifa_live_url",
    "fifa_player_id", "fifa_player_name", "fifa_role",
    "fifa_position_code", "fifa_position", "fifa_captain",
    "fifa_field_status",
    "api_substitution_observed", "substitution_on_minute",
    "substitution_off_minute", "substitution_on_minute_api",
    "substitution_off_minute_api", "substitution_on_minute_raw_api",
    "substitution_off_minute_raw_api", "substitution_on_minute_source_api",
    "substitution_off_minute_source_api", "substitution_on_period_api",
    "substitution_off_period_api",
    "total_distance_m", "zone_1_0_7_kmh_m", "zone_2_7_13_kmh_m",
    "zone_3_13_19_kmh_m", "zone_4_19_23_kmh_m", "zone_5_23_plus_kmh_m",
    "high_speed_runs", "sprints", "top_speed_kmh",
    "passes_attempted", "passes_completed", "pass_completion_pct",
    "switches_of_play", "crosses_attempted", "crosses_completed",
    "line_breaks_attempted", "line_breaks_completed", "line_break_completion_pct",
    "ball_progressions", "take_ons", "step_ins", "attempts_at_goal", "goals",
    "total_offers", "in_front", "in_between", "out_to_in", "in_to_out",
    "in_behind", "no_movement", "offers_received",
    "tackles_made_won", "blocks", "interceptions", "pressing_direct",
    "pressing_indirect", "player_forced_turnovers",
    "duels_won_aerial", "duels_won_physical",
    "possession_contests_won", "clearances", "loose_ball_receptions",
    "pushing_on", "pushing_on_into_pressing", "possession_regains",
    "possession_interrupted", "physical_page", "in_possession_page",
    "offers_page", "out_possession_page", "page", "physical_metrics_found"
]

AUDIT_COLUMNS = [
    "match_number", "game", "pdf_file", "api_roster_rows", "physical_rows",
    "in_possession_rows", "offers_rows", "out_possession_rows",
    "merged_rows", "final_rows", "missing_position_rows",
    "invalid_number_rows", "missing_physical_rows", "missing_in_possession_rows",
    "missing_offers_rows", "missing_out_possession_rows", "match_status",
    "went_to_extra_time", "match_duration_minutes", "fifa_match_id",
    "fifa_exposure_rows", "missing_fifa_exposure_rows"
]

RAW_TABLE_COLUMNS = [
    "match_number", "game", "pdf_file", "page", "table_index",
    "row_index", "column_index", "value"
]

MATCH_INFO_COLUMNS = [
    "match_number", "game", "pdf_file", "group_stage", "match_date",
    "kick_off", "stadium", "report_title", "match_metadata_source", "match_status",
    "went_to_extra_time", "match_duration_minutes", "fifa_match_id",
    "fifa_stage_id", "fifa_stage", "fifa_group", "fifa_date_utc",
    "fifa_local_date", "fifa_stadium", "fifa_stadium_city",
    "fifa_attendance", "fifa_result_type", "fifa_match_time",
    "fifa_home_team", "fifa_away_team", "fifa_home_abbreviation",
    "fifa_away_abbreviation", "fifa_home_tactics", "fifa_away_tactics",
    "fifa_home_score", "fifa_away_score", "fifa_home_penalty_score",
    "fifa_away_penalty_score", "fifa_calendar_url", "fifa_live_url"
]

TEAM_DATA_COLUMNS = [
    "match_number", "game", "pdf_file", "group_stage", "match_date",
    "kick_off", "stadium", "page", "section", "team", "variable",
    "value", "value_type", "source", "context"
]

PAGE_TEXT_COLUMNS = [
    "match_number", "game", "pdf_file", "page", "line_index",
    "section", "text"
]

DETECTED_VARIABLE_COLUMNS = [
    "match_number", "game", "pdf_file", "page", "line_index",
    "section", "team_or_context", "variable", "value", "value_type",
    "previous_label", "next_label", "context"
]

def clean_pdf_text(value):
    if value is None:
        return value
    return value.replace("\x00", "ff")


def clean_label(value):
    value = re.sub(r"\s+", " ", str(value or "")).strip()
    return value.strip(":-")


def is_numeric_value(value):
    text = clean_label(value)
    if not text:
        return False

    patterns = [
        r"^\d+(?:\.\d+)?\s*%$",
        r"^\d+(?:\.\d+)?\s*(?:km|m|km/h|m/s)$",
        r"^\d+(?:\.\d+)?$",
        r"^\d+\s*/\s*\d+$",
        r"^\d+\s*\(\d+\)$",
        r"^\d+\s*-\s*\d+$",
        r"^\d+\+\d+'?$",
        r"^\d+'$",
    ]
    return any(re.match(pattern, text, flags=re.IGNORECASE) for pattern in patterns)


def classify_value(value):
    text = clean_label(value)
    if re.search(r"%$", text):
        return "percentage"
    if re.search(r"\bkm/h\b", text, flags=re.IGNORECASE):
        return "speed"
    if re.search(r"\bkm\b", text, flags=re.IGNORECASE):
        return "distance_km"
    if re.search(r"\bm\b", text, flags=re.IGNORECASE):
        return "distance_m"
    if re.match(r"^\d+\s*/\s*\d+$", text):
        return "made_won"
    if re.match(r"^\d+\s*\(\d+\)$", text):
        return "total_and_subvalue"
    if re.match(r"^\d+\s*-\s*\d+$", text):
        return "score_or_range"
    if re.match(r"^\d+\+?\d*'?$", text):
        return "minute_or_count"
    return "numeric"


def collect_neighbor_label(lines, start_idx, direction, max_lines=4):
    labels = []
    idx = start_idx + direction
    while 0 <= idx < len(lines) and len(labels) < max_lines:
        candidate = clean_label(lines[idx])
        if not candidate:
            idx += direction
            continue
        if is_numeric_value(candidate):
            break
        if candidate.upper() in {"DIRECTION", "STARTING", "SUBSTITUTES", "#"}:
            idx += direction
            continue
        labels.append(candidate)
        idx += direction

    if direction < 0:
        labels.reverse()
    return clean_label(" ".join(labels))


def infer_team_or_context(lines):
    if len(lines) > 1 and not is_numeric_value(lines[1]):
        return clean_label(lines[1])
    return None


def extract_page_text_and_detected_variables(fitz_text_pages, file_path, match_number=None, game=None):
    pdf_file = Path(file_path).name
    text_rows = []
    variable_rows = []

    for page_idx, page_text in fitz_text_pages.items():
        lines = [clean_label(line) for line in page_text.split("\n") if clean_label(line)]
        section = lines[0] if lines else None
        team_or_context = infer_team_or_context(lines)
        page_number = page_idx + 1

        for line_idx, line in enumerate(lines):
            text_rows.append({
                "match_number": match_number,
                "game": game,
                "pdf_file": pdf_file,
                "page": page_number,
                "line_index": line_idx,
                "section": section,
                "text": line,
            })

            if not is_numeric_value(line):
                continue

            previous_label = collect_neighbor_label(lines, line_idx, -1)
            next_label = collect_neighbor_label(lines, line_idx, 1)
            variable = next_label or previous_label or section
            context_start = max(0, line_idx - 3)
            context_end = min(len(lines), line_idx + 4)

            variable_rows.append({
                "match_number": match_number,
                "game": game,
                "pdf_file": pdf_file,
                "page": page_number,
                "line_index": line_idx,
                "section": section,
                "team_or_context": team_or_context,
                "variable": variable,
                "value": line,
                "value_type": classify_value(line),
                "previous_label": previous_label,
                "next_label": next_label,
                "context": " | ".join(lines[context_start:context_end]),
            })

    return text_rows, variable_rows


def make_team_row(metadata, page, section, team, variable, value, source, context=None):
    return {
        "match_number": metadata.get("match_number"),
        "game": metadata.get("game"),
        "pdf_file": metadata.get("pdf_file"),
        "group_stage": metadata.get("group_stage"),
        "match_date": metadata.get("match_date"),
        "kick_off": metadata.get("kick_off"),
        "stadium": metadata.get("stadium"),
        "page": page,
        "section": section,
        "team": team,
        "variable": clean_label(variable),
        "value": clean_label(value),
        "value_type": classify_value(value) if is_numeric_value(value) else "text",
        "source": source,
        "context": context,
    }


def extract_key_stats_team_rows(lines, metadata, page, section):
    rows = []
    if len(lines) < 4:
        return rows

    team_a = lines[1]
    team_b = lines[2]
    i = 3
    while i < len(lines) - 2:
        first = lines[i]
        label = lines[i + 1]
        second = lines[i + 2]

        if (
            is_numeric_value(first)
            and not is_numeric_value(label)
            and is_numeric_value(second)
            and (i == 0 or not is_numeric_value(lines[i - 1]))
        ):
            if clean_label(label).lower() == "goals":
                i += 3
                continue
            context = " | ".join(lines[max(0, i - 2): min(len(lines), i + 5)])
            rows.append(make_team_row(metadata, page, section, team_a, label, first, "key_stats_pair", context))
            rows.append(make_team_row(metadata, page, section, team_b, label, second, "key_stats_pair", context))
            i += 3
            continue

        i += 1

    return rows


def extract_single_team_summary_rows(lines, metadata, page, section):
    rows = []
    if len(lines) < 3:
        return rows

    team = lines[1]
    table_start = next((i for i, line in enumerate(lines) if line == "#"), len(lines))
    summary_lines = lines[2:table_start]

    i = 0
    while i < len(summary_lines) - 1:
        value = summary_lines[i]
        label = summary_lines[i + 1]

        if is_numeric_value(value) and not is_numeric_value(label):
            # Merge wrapped labels such as "Offers Made in Defensive" + "Third".
            if i + 2 < len(summary_lines) and not is_numeric_value(summary_lines[i + 2]):
                label = f"{label} {summary_lines[i + 2]}"
                i += 1

            context = " | ".join(summary_lines[max(0, i - 2): min(len(summary_lines), i + 4)])
            rows.append(make_team_row(metadata, page, section, team, label, value, "team_summary", context))
            i += 2
            continue

        i += 1

    return rows


def extract_defensive_pressure_team_rows(lines, metadata, page, section):
    rows = []
    if len(lines) < 3:
        return rows

    team_left = lines[1]
    team_right = lines[2]
    metric_labels = {
        "Total Pressures": "total_pressures",
        "Direct Pressures": "direct_pressures",
        "Avg Pressure Duration": "avg_pressure_duration",
        "Forced Turnovers": "forced_turnovers",
        "Ball Recovery Time": "ball_recovery_time",
        "Pushing on into Pressing": "pushing_on_into_pressing",
        "Pushing on": "pushing_on",
        "Pressing Direction Inside": "pressing_direction_inside",
        "Pressing Direction Outside": "pressing_direction_outside",
    }

    for i, line in enumerate(lines):
        if line == "DIRECTION":
            break
        if line not in metric_labels or i == 0 or i + 1 >= len(lines):
            continue

        variable = metric_labels[line]
        context = " | ".join(lines[max(0, i - 2): min(len(lines), i + 3)])
        rows.append(make_team_row(
            metadata, page, section, team_left, variable, lines[i - 1],
            "defensive_pressure_pair", context
        ))
        rows.append(make_team_row(
            metadata, page, section, team_right, variable, lines[i + 1],
            "defensive_pressure_pair", context
        ))

    return rows


def extract_team_data(fitz_text_pages, file_path, metadata):
    metadata = dict(metadata)
    rows = []

    for page_idx, page_text in fitz_text_pages.items():
        lines = [clean_label(line) for line in page_text.split("\n") if clean_label(line)]
        if not lines:
            continue

        section = lines[0]
        page = page_idx + 1
        if section == "Match Summary - Teams":
            continue

        if section == "Match Summary - Key Statistics":
            rows.extend(extract_key_stats_team_rows(lines, metadata, page, section))
            continue

        if section == "Defensive Pressure":
            rows.extend(extract_defensive_pressure_team_rows(lines, metadata, page, section))
            continue

        if len(lines) > 2 and any(is_numeric_value(line) for line in lines[2:15]):
            rows.extend(extract_single_team_summary_rows(lines, metadata, page, section))

    return metadata, rows


# ======================================================
# HELPER FUNCTIONS
# ======================================================
def parse_player_line(items):
    """Extract player number, name, and stats from a split line."""
    if not items or not items[0].isdigit():
        return None, None, None
    
    player_number = items[0]
    name_parts = []
    stat_start_idx = None
    
    for idx, item in enumerate(items[1:], start=1):
        if item.replace('%', '').replace('.', '').replace('-', '').isdigit():
            stat_start_idx = idx
            break
        name_parts.append(item)
    
    if stat_start_idx is None:
        return None, None, None
    
    return player_number, " ".join(name_parts), items[stat_start_idx:]


# ======================================================
# EXTRACTION FUNCTIONS
# ======================================================
PHYSICAL_COLUMNS = [
    "total_distance_m",
    "zone_1_0_7_kmh_m",
    "zone_2_7_13_kmh_m",
    "zone_3_13_19_kmh_m",
    "zone_4_19_23_kmh_m",
    "zone_5_23_plus_kmh_m",
    "high_speed_runs",
    "sprints",
    "top_speed_kmh",
]

def extract_physical_data_with_roster(fitz_text_pages, roster_by_team):
    """Extract physical pages using API roster numbers to identify player rows."""

    rows = []
    expected_metrics = len(PHYSICAL_COLUMNS)

    def is_number_token(value):
        try:
            float(str(value).strip())
            return True
        except Exception:
            return False

    def is_name_line(value):
        value = str(value).strip()
        return bool(value) and not is_number_token(value) and any(ch.isalpha() for ch in value)

    for page_idx, page_text in fitz_text_pages.items():
        if "Physical Data" not in page_text:
            continue

        lines = [line.strip() for line in page_text.split("\n") if line.strip()]

        try:
            team_idx = lines.index("Physical Data")
            team = lines[team_idx + 1].strip()
        except (ValueError, IndexError):
            continue

        roster_numbers = {
            str(n)
            for n in roster_by_team.get(normalize_team_key(team), set())
            if pd.notna(n)
        }
        if not roster_numbers:
            continue

        try:
            start_idx = lines.index("(km/h)") + 1
        except ValueError:
            try:
                start_idx = lines.index("Top Speed") + 1
            except ValueError:
                continue

        i = start_idx
        while i < len(lines) - 1:
            number = lines[i].strip()

            if number not in roster_numbers or not is_name_line(lines[i + 1]):
                i += 1
                continue

            i += 2

            metrics = []
            while i < len(lines):
                next_value = lines[i].strip()
                next_is_player = (
                    next_value in roster_numbers
                    and i + 1 < len(lines)
                    and is_name_line(lines[i + 1])
                )
                if next_is_player:
                    break

                if is_number_token(next_value):
                    metrics.append(float(next_value))

                i += 1

            found_metrics = len(metrics)
            if found_metrics == expected_metrics - 1:
                # Some reports omit sprint count while still listing top speed.
                metrics = metrics[:7] + [np.nan, metrics[7]]
            elif found_metrics < expected_metrics:
                metrics.extend([np.nan] * (expected_metrics - found_metrics))

            rows.append({
                "page": page_idx,
                "physical_page": page_idx + 1,
                "team": team,
                "number": number,
                **dict(zip(PHYSICAL_COLUMNS, metrics[:expected_metrics])),
                "physical_metrics_found": found_metrics,
            })

    return rows




def extract_inpossession_distribution(plumber_lines_pages):
    """Extract in-possession distribution data."""
    rows = []
    
    for page_idx, page in plumber_lines_pages.items():
        if not page or "Possession - Distributions" not in page:
            continue
        
        lines = page.split("\n")
        team = lines[1].replace("In Possession - Distributions", "").strip()
        
        for player in lines[6:]:
            if not player.strip():
                continue
            
            items = player.split()
            player_number, _, stats = parse_player_line(items)
            
            if player_number is None or len(stats) < 14:
                continue
            
            rows.append({
                "team": team,
                "number": player_number,
                "in_possession_page": page_idx + 1,
                "passes_attempted": stats[0],
                "passes_completed": stats[1],
                "pass_completion_pct": stats[2],
                "switches_of_play": stats[3],
                "crosses_attempted": stats[4],
                "crosses_completed": stats[5],
                "line_breaks_attempted": stats[6],
                "line_breaks_completed": stats[7],
                "line_break_completion_pct": stats[8],
                "ball_progressions": stats[9],
                "take_ons": stats[10],
                "step_ins": stats[11],
                "attempts_at_goal": stats[12],
                "goals": stats[13]
            })
    
    return rows


def extract_offers_receptions(plumber_lines_pages):
    """Extract offers & receptions data."""
    rows = []
    
    for page_idx, page in plumber_lines_pages.items():
        if not page or "Offers & Receptions" not in page:
            continue
        
        lines = page.split("\n")
        team = lines[1].replace("In Possession - Offers & Receptions", "").strip()
        
        for player in lines[4:]:
            if not player.strip():
                continue
            
            items = player.split()
            player_number, _, stats = parse_player_line(items)
            
            if player_number is None or len(stats) < 8:
                continue
            
            rows.append({
                "team": team,
                "number": player_number,
                "offers_page": page_idx + 1,
                "total_offers": stats[0],
                "in_front": stats[1],
                "in_between": stats[2],
                "out_to_in": stats[3],
                "in_to_out": stats[4],
                "in_behind": stats[5],
                "no_movement": stats[6],
                "offers_received": stats[7]
            })
    
    return rows


def extract_outpossession_distribution(plumber_lines_pages):
    """Extract out-of-possession data."""
    rows = []
    
    for page_idx, page in plumber_lines_pages.items():
        if not page or "Out of Possession" not in page:
            continue
        
        lines = page.split("\n")
        team = lines[1].replace("Out of Possession", "").strip()
        has_forced_turnovers = "Forced" in page and "Turnovers" in page
        
        for player in lines:
            if not player.strip():
                continue
            
            items = player.split()
            player_number, _, stats = parse_player_line(items)
            
            expected_len = 17 if has_forced_turnovers else 16
            if player_number is None or len(stats) < expected_len:
                continue
            
            tackles_total = f"{stats[0]}{stats[1]}{stats[2]}"
            forced_offset = 1 if has_forced_turnovers else 0
            player_forced_turnovers = stats[7] if has_forced_turnovers else None
            
            rows.append({
                "team": team,
                "number": player_number,
                "out_possession_page": page_idx + 1,
                "tackles_made_won": str(tackles_total),
                "blocks": stats[3],
                "interceptions": stats[4],
                "pressing_direct": stats[5],
                "pressing_indirect": stats[6],
                "player_forced_turnovers": player_forced_turnovers,
                "duels_won_aerial": stats[7 + forced_offset],
                "duels_won_physical": stats[8 + forced_offset],
                "possession_contests_won": stats[9 + forced_offset],
                "clearances": stats[10 + forced_offset],
                "loose_ball_receptions": stats[11 + forced_offset],
                "pushing_on": stats[12 + forced_offset],
                "pushing_on_into_pressing": stats[13 + forced_offset],
                "possession_regains": stats[14 + forced_offset],
                "possession_interrupted": stats[15 + forced_offset]
            })
    
    return rows


def extract_match_number_quick(file_path):
    """Read the match number from the filename, with a first-page fallback."""
    filename_match = re.search(
        r"(?:^|[-_\s])M0*(\d+)\b",
        Path(file_path).stem,
        re.IGNORECASE,
    )
    if filename_match:
        return int(filename_match.group(1))

    with fitz.open(file_path) as doc:
        if len(doc) == 0:
            return None
        first_page_text = clean_pdf_text(doc[0].get_text("text"))
    match = re.search(r"Match\s+(\d+)", first_page_text or "", re.IGNORECASE)
    return int(match.group(1)) if match else None


def filter_files_by_match_number(files, match_number_min=None, match_number_max=None):
    if match_number_min is None and match_number_max is None:
        return sorted(files)

    selected = []
    skipped = []
    for file_path in files:
        match_number = extract_match_number_quick(file_path)
        if match_number is None:
            raise RuntimeError(f"Could not read match number from first page: {file_path}")
        if match_number_min is not None and match_number < match_number_min:
            skipped.append((file_path, match_number))
            continue
        if match_number_max is not None and match_number > match_number_max:
            skipped.append((file_path, match_number))
            continue
        selected.append((match_number, file_path))

    selected = [file_path for _, file_path in sorted(selected, key=lambda item: (item[0], item[1].name))]
    if skipped:
        print(
            f"Skipped {len(skipped)} PDFs outside match-number filter "
            f"{match_number_min or '-inf'}-{match_number_max or 'inf'}",
            flush=True,
        )
    return selected


def extract_raw_pdf_tables(file_path, match_number=None, game=None, first_page=3):
    """Extract table cells from PDF-only pages for optional forensic auditing."""
    rows = []
    pdf_file = Path(file_path).name

    with pdfplumber.open(file_path) as pdf:
        for page_idx, page in enumerate(pdf.pages, start=1):
            if page_idx < first_page:
                continue
            try:
                tables = page.extract_tables() or []
            except Exception as exc:
                rows.append({
                    "match_number": match_number,
                    "game": game,
                    "pdf_file": pdf_file,
                    "page": page_idx,
                    "table_index": None,
                    "row_index": None,
                    "column_index": None,
                    "value": f"[TABLE_EXTRACTION_ERROR] {exc}",
                })
                continue

            for table_idx, table in enumerate(tables, start=1):
                for row_idx, table_row in enumerate(table, start=1):
                    for col_idx, value in enumerate(table_row, start=1):
                        rows.append({
                            "match_number": match_number,
                            "game": game,
                            "pdf_file": pdf_file,
                            "page": page_idx,
                            "table_index": table_idx,
                            "row_index": row_idx,
                            "column_index": col_idx,
                            "value": clean_pdf_text(value),
                        })

    return rows


def excel_column_name(index):
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def xlsx_cell(row_idx, col_idx, value):
    ref = f"{excel_column_name(col_idx)}{row_idx}"
    if pd.isna(value):
        return f'<c r="{ref}"/>'

    if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool):
        return f'<c r="{ref}"><v>{value}</v></c>'

    text = escape(str(value), {'"': "&quot;"})
    return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'


def dataframe_to_sheet_xml(df):
    rows = []
    columns = list(df.columns)
    header_cells = "".join(xlsx_cell(1, col_idx, col) for col_idx, col in enumerate(columns, start=1))
    rows.append(f'<row r="1">{header_cells}</row>')

    for row_idx, (_, row) in enumerate(df.iterrows(), start=2):
        cells = "".join(
            xlsx_cell(row_idx, col_idx, row[col])
            for col_idx, col in enumerate(columns, start=1)
        )
        rows.append(f'<row r="{row_idx}">{cells}</row>')

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData>'
        + "".join(rows)
        + '</sheetData></worksheet>'
    )


def write_basic_xlsx(path, sheets):
    sheet_items = list(sheets.items())
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            + "".join(
                f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                for i in range(1, len(sheet_items) + 1)
            )
            + "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>',
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
            + "".join(
                f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>'
                for i, (name, _) in enumerate(sheet_items, start=1)
            )
            + "</sheets></workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(
                f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                for i in range(1, len(sheet_items) + 1)
            )
            + "</Relationships>",
        )

        for i, (_, sheet_df) in enumerate(sheet_items, start=1):
            zf.writestr(f"xl/worksheets/sheet{i}.xml", dataframe_to_sheet_xml(sheet_df))


def index_player_exposures_by_match(player_exposure_lookup):
    by_match = {}
    for exposure in player_exposure_lookup.values():
        key = (canonical_level(exposure["level"]), int(exposure["match_number"]))
        by_match.setdefault(key, []).append(exposure)
    return by_match


def fifa_match_metadata(match_record, file_path):
    local_date = str(match_record.get("fifa_local_date") or "")
    home = match_record.get("fifa_home_team", "")
    away = match_record.get("fifa_away_team", "")
    group_or_stage = match_record.get("fifa_group") or match_record.get("fifa_stage")
    return {
        "match_number": int(match_record["match_number"]),
        "game": f"{home} v {away}",
        "pdf_file": Path(file_path).name,
        "group_stage": group_or_stage,
        "match_date": local_date[:10],
        "kick_off": local_date[11:16] if len(local_date) >= 16 else "",
        "stadium": match_record.get("fifa_stadium", ""),
        "report_title": f"{home} v {away} FIFA Post Match Summary",
        "match_metadata_source": "fifa_api",
        **{field: match_record.get(field, "") for field in MATCH_INFO_COLUMNS if field.startswith("fifa_")},
        "match_status": match_record.get("match_status", ""),
        "went_to_extra_time": match_record.get("went_to_extra_time", False),
        "match_duration_minutes": int(match_record["match_duration_minutes"]),
    }


def fifa_team_metadata_rows(metadata, match_record):
    rows = []
    for side in ("home", "away"):
        team = match_record.get(f"fifa_{side}_team", "")
        for variable, value in (
            ("goals", match_record.get(f"fifa_{side}_score")),
            ("formation", match_record.get(f"fifa_{side}_tactics")),
            ("team_abbreviation", match_record.get(f"fifa_{side}_abbreviation")),
        ):
            if value not in (None, ""):
                rows.append(make_team_row(
                    metadata,
                    None,
                    "FIFA API Match Metadata",
                    team,
                    variable,
                    value,
                    "fifa_api",
                ))
    return rows


def fifa_roster_rows(level, match_number, match_record, exposures_by_match):
    canonical = canonical_level(level)
    exposures = exposures_by_match.get((canonical, int(match_number)), [])
    if not exposures:
        raise RuntimeError(
            f"No FIFA API roster/exposure rows found for {canonical} match {match_number}. "
            "Rerun fifa_match_minutes.py; PDF lineup fallback is intentionally disabled."
        )

    expected_teams = {
        normalize_team_key(match_record.get("fifa_home_team")),
        normalize_team_key(match_record.get("fifa_away_team")),
    }
    observed_teams = {normalize_team_key(row.get("team")) for row in exposures}
    if observed_teams != expected_teams:
        raise RuntimeError(
            f"FIFA roster teams do not match calendar teams for {canonical} match "
            f"{match_number}: calendar={sorted(expected_teams)}, "
            f"roster={sorted(observed_teams)}."
        )

    metadata_fields = {
        field: match_record.get(field, "")
        for field in EXPECTED_COLUMNS
        if field.startswith("fifa_")
    }
    rows = []
    for exposure in exposures:
        api_minutes = exposure.get("minutes_played_api")
        api_on = exposure.get("substitution_on_minute")
        api_off = exposure.get("substitution_off_minute")
        duration = int(match_record["match_duration_minutes"])
        if api_minutes is None or not 0 <= int(api_minutes) <= duration:
            raise RuntimeError(
                f"Invalid FIFA exposure in {canonical} match {match_number}: "
                f"{exposure.get('team')} #{exposure.get('player_number')} "
                f"has minutes_played_api={api_minutes}."
            )
        rows.append({
            **metadata_fields,
            "team": exposure.get("team"),
            "number": normalize_player_number(exposure.get("player_number")),
            "player_name": exposure.get("fifa_player_name"),
            "position": exposure.get("fifa_position"),
            "role": exposure.get("fifa_role"),
            "minutes_played": int(api_minutes),
            "minutes_played_api": int(api_minutes),
            "minutes_played_source": exposure.get("minutes_played_source"),
            "match_duration_minutes": duration,
            "went_to_extra_time": match_record.get("went_to_extra_time", False),
            "match_status": match_record.get("match_status", ""),
            "fifa_player_id": exposure.get("fifa_player_id"),
            "fifa_player_name": exposure.get("fifa_player_name"),
            "fifa_role": exposure.get("fifa_role"),
            "fifa_position_code": exposure.get("fifa_position_code"),
            "fifa_position": exposure.get("fifa_position"),
            "fifa_captain": exposure.get("fifa_captain"),
            "fifa_field_status": exposure.get("fifa_field_status"),
            "api_substitution_observed": exposure.get("api_substitution_observed"),
            "substitution_on_minute": api_on,
            "substitution_off_minute": api_off,
            "substitution_on_minute_api": api_on,
            "substitution_off_minute_api": api_off,
            "substitution_on_minute_raw_api": exposure.get("substitution_on_minute_raw"),
            "substitution_off_minute_raw_api": exposure.get("substitution_off_minute_raw"),
            "substitution_on_minute_source_api": exposure.get("substitution_on_minute_source"),
            "substitution_off_minute_source_api": exposure.get("substitution_off_minute_source"),
            "substitution_on_period_api": exposure.get("substitution_on_period"),
            "substitution_off_period_api": exposure.get("substitution_off_period"),
        })

    starters_by_team = {}
    for row in rows:
        if row["role"] == "starter":
            starters_by_team[row["team"]] = starters_by_team.get(row["team"], 0) + 1
    if set(starters_by_team.values()) != {11} or len(starters_by_team) != 2:
        raise RuntimeError(
            f"FIFA API did not return 11 starters per team for {canonical} match "
            f"{match_number}: {starters_by_team}."
        )
    return rows


def process_pdf(
    file_path,
    level,
    return_audit=False,
    return_details=False,
    match_metadata_lookup=None,
    player_exposure_lookup=None,
    player_exposures_by_match=None,
):
    """Merge API-owned roster/exposure with PDF-only report statistics."""
    match_number = extract_match_number_quick(file_path)
    if match_number is None:
        raise RuntimeError(f"Could not determine match number for {Path(file_path).name}.")
    if match_metadata_lookup is None:
        raise RuntimeError(
            "FIFA match metadata is required. Run fifa_match_minutes.py and pass "
            "the generated cache to this workflow."
        )
    if player_exposures_by_match is None:
        if player_exposure_lookup is None:
            raise RuntimeError(
                "FIFA player roster/exposure data is required. Run "
                "fifa_match_minutes.py; PDF lineup fallback is disabled."
            )
        player_exposures_by_match = index_player_exposures_by_match(
            player_exposure_lookup
        )

    match_key = (canonical_level(level), int(match_number))
    match_record = match_metadata_lookup.get(match_key)
    if match_record is None:
        raise RuntimeError(
            f"No FIFA match metadata found for {match_key}. The extractor will not "
            "silently assume a 90-minute match."
        )
    match_duration = int(match_record["match_duration_minutes"])
    if match_duration not in {90, 120}:
        raise RuntimeError(f"Invalid nominal match duration for {match_key}: {match_duration}")

    metadata = fifa_match_metadata(match_record, file_path)
    match_name = metadata["game"]
    roster_rows = fifa_roster_rows(
        level,
        match_number,
        match_record,
        player_exposures_by_match,
    )

    # FIFA already supplies the cover and lineup data on PDF pages 1-2.
    # Read only pages 3 onward for report-specific statistics.
    fitz_text_pages = {}
    with fitz.open(file_path) as doc:
        for page_idx in range(2, len(doc)):
            fitz_text_pages[page_idx] = clean_pdf_text(doc[page_idx].get_text("text"))

    plumber_lines_pages = {}
    with pdfplumber.open(file_path) as pdf:
        for page_idx in range(2, len(pdf.pages)):
            plumber_lines_pages[page_idx] = clean_pdf_text(
                pdf.pages[page_idx].extract_text(x_tolerance=1, y_tolerance=3)
            )

    roster_by_team = {}
    for row in roster_rows:
        team = row.get("team")
        number = row.get("number")
        if team is not None and number is not None:
            roster_by_team.setdefault(normalize_team_key(team), set()).add(str(number))

    physical_rows = extract_physical_data_with_roster(fitz_text_pages, roster_by_team)
    in_possession_rows = extract_inpossession_distribution(plumber_lines_pages)
    offers_rows = extract_offers_receptions(plumber_lines_pages)
    out_possession_rows = extract_outpossession_distribution(plumber_lines_pages)
    team_rows = fifa_team_metadata_rows(metadata, match_record)
    _, pdf_team_rows = extract_team_data(fitz_text_pages, file_path, metadata)
    team_rows.extend(pdf_team_rows)

    all_rows = [
        roster_rows,
        physical_rows,
        in_possession_rows,
        offers_rows,
        out_possession_rows,
    ]

    
    # Seed the merge from the authoritative API roster. PDF tables may only add
    # report-specific metrics to an existing API player.
    player_data = {}
    api_team_names = {
        normalize_team_key(row["team"]): row["team"] for row in roster_rows
    }
    unmatched_pdf_rows = []

    for rows in all_rows:
        for row in rows:
            team = row.get("team")
            number = row.get("number")

            if team is None or number is None:
                continue

            team_key = normalize_team_key(team)
            number_key = normalize_player_number(number)
            canonical_team = api_team_names.get(team_key)
            key = (team_key, number_key)

            if canonical_team is None or (key not in player_data and rows is not roster_rows):
                unmatched_pdf_rows.append(
                    f"{team} #{number}"
                )
                continue

            if key not in player_data:
                player_data[key] = {
                    "match_number": match_number,
                    "game": match_name,
                    "level": level,
                    "group_stage": metadata.get("group_stage"),
                    "match_date": metadata.get("match_date"),
                    "kick_off": metadata.get("kick_off"),
                    "stadium": metadata.get("stadium"),
                    "match_status": metadata.get("match_status", ""),
                    "went_to_extra_time": metadata.get("went_to_extra_time", False),
                    "match_duration_minutes": match_duration,
                    "source_pdf": Path(file_path).name,
                    "team": canonical_team,
                    "number": number_key,
                }

            for k, v in row.items():
                if k not in player_data[key] or pd.isna(player_data[key][k]):
                    player_data[key][k] = v

    if unmatched_pdf_rows:
        raise RuntimeError(
            f"{len(unmatched_pdf_rows)} PDF statistic rows did not match the FIFA "
            f"roster in {canonical_level(level)} match {match_number}: "
            + ", ".join(unmatched_pdf_rows[:8])
        )

    merged_rows = list(player_data.values())

    if not return_audit:
        return merged_rows

    merged_df = pd.DataFrame(merged_rows)
    if merged_df.empty:
        audit = {
            "match_number": match_number,
            "game": match_name,
            "pdf_file": Path(file_path).name,
            "api_roster_rows": len(roster_rows),
            "physical_rows": len(physical_rows),
            "in_possession_rows": len(in_possession_rows),
            "offers_rows": len(offers_rows),
            "out_possession_rows": len(out_possession_rows),
            "merged_rows": 0,
            "final_rows": 0,
            "missing_position_rows": 0,
            "invalid_number_rows": 0,
            "missing_physical_rows": 0,
            "missing_in_possession_rows": 0,
            "missing_offers_rows": 0,
            "missing_out_possession_rows": 0,
            "match_status": match_record.get("match_status", ""),
            "went_to_extra_time": match_record.get("went_to_extra_time", False),
            "match_duration_minutes": match_duration,
            "fifa_match_id": match_record.get("fifa_match_id", ""),
            "fifa_exposure_rows": len(roster_rows),
            "missing_fifa_exposure_rows": 0,
        }
        if return_details:
            return merged_rows, audit, metadata, team_rows
        return merged_rows, audit

    for col in EXPECTED_COLUMNS:
        if col not in merged_df.columns:
            merged_df[col] = np.nan

    final_mask = (
        merged_df["position"].isin({"DF", "MF", "FW"})
        & merged_df["role"].eq("starter")
    )
    numbers = pd.to_numeric(merged_df["number"], errors="coerce")
    audit = {
        "match_number": match_number,
        "game": match_name,
        "pdf_file": Path(file_path).name,
        "api_roster_rows": len(roster_rows),
        "physical_rows": len(physical_rows),
        "in_possession_rows": len(in_possession_rows),
        "offers_rows": len(offers_rows),
        "out_possession_rows": len(out_possession_rows),
        "merged_rows": len(merged_df),
        "final_rows": int(final_mask.sum()),
        "missing_position_rows": int(merged_df["position"].isna().sum()),
        "invalid_number_rows": int(((numbers < 1) | (numbers > 26) | numbers.isna()).sum()),
        "missing_physical_rows": int(merged_df.loc[final_mask, "total_distance_m"].isna().sum()),
        "missing_in_possession_rows": int(merged_df.loc[final_mask, "passes_attempted"].isna().sum()),
        "missing_offers_rows": int(merged_df.loc[final_mask, "total_offers"].isna().sum()),
        "missing_out_possession_rows": int(merged_df.loc[final_mask, "blocks"].isna().sum()),
        "match_status": match_record.get("match_status", ""),
        "went_to_extra_time": match_record.get("went_to_extra_time", False),
        "match_duration_minutes": match_duration,
        "fifa_match_id": match_record.get("fifa_match_id", ""),
        "fifa_exposure_rows": len(roster_rows),
        "missing_fifa_exposure_rows": 0,
    }
    if return_details:
        return merged_rows, audit, metadata, team_rows
    return merged_rows, audit


def extract_pdf_comprehensive_rows(file_path, metadata):
    """Optional forensic export of PDF-only pages (page 3 onward)."""
    fitz_text_pages = {}
    with fitz.open(file_path) as doc:
        for page_idx in range(2, len(doc)):
            fitz_text_pages[page_idx] = clean_pdf_text(doc[page_idx].get_text("text"))

    text_rows, variable_rows = extract_page_text_and_detected_variables(
        fitz_text_pages,
        file_path,
        match_number=metadata.get("match_number"),
        game=metadata.get("game"),
    )
    return text_rows, variable_rows

DEFAULT_LEVEL = "ADULT_WC_2022"
DEFAULT_INPUT_DIR = "adult_wc22"
DEFAULT_2026_LEVEL = "ADULT_WC_2026"
DEFAULT_2026_INPUT_DIR = "adult_wc_2026"
DEFAULT_MATCH_METADATA = SCRIPT_DIR.parent / "data" / "sources" / "fifa_match_metadata.csv"
DEFAULT_PLAYER_EXPOSURE = SCRIPT_DIR.parent / "data" / "sources" / "fifa_player_exposure.csv"

# ======================================================
# MAIN
# ======================================================
def main():
    parser = argparse.ArgumentParser(
        description="Extract player-level data from FIFA post-match report PDFs."
    )
    parser.add_argument("--level", default=DEFAULT_LEVEL)
    parser.add_argument("--input-dir", default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output", default=None)
    parser.add_argument(
        "--filtered-output",
        default=None,
        help="Optional legacy output containing only starting DF/MF/FW rows.",
    )
    parser.add_argument(
        "--workbook",
        default=None,
        help="Optional .xlsx workbook with normalized player, team, match, and audit data.",
    )
    parser.add_argument(
        "--forensic-exports",
        action="store_true",
        help=(
            "Also scan PDF-only pages into raw table, page-text, and detected-variable "
            "outputs. Disabled by default because these exports reopen each PDF."
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Process only the first N PDFs, useful for parser testing.",
    )
    parser.add_argument(
        "--match-number-min",
        type=int,
        default=None,
        help="Process only PDFs with match number >= this value.",
    )
    parser.add_argument(
        "--match-number-max",
        type=int,
        default=None,
        help="Process only PDFs with match number <= this value.",
    )
    parser.add_argument(
        "--match-metadata",
        type=Path,
        default=DEFAULT_MATCH_METADATA,
        help="Cached FIFA match metadata created by fifa_match_minutes.py.",
    )
    parser.add_argument(
        "--player-exposure",
        type=Path,
        default=DEFAULT_PLAYER_EXPOSURE,
        help="Cached FIFA roster, position, substitution, and exposure data.",
    )
    args = parser.parse_args()

    folder_path = Path(args.input_dir)
    if not folder_path.is_absolute():
        folder_path = SCRIPT_DIR / folder_path

    output_file = Path(args.output) if args.output else SCRIPT_DIR.parent / "data" / "sources" / f"{args.level}_player_data.csv"
    workbook_file = Path(args.workbook) if args.workbook else output_file.with_suffix(".xlsx")
    match_metadata_lookup = load_match_metadata(args.match_metadata)
    player_exposure_lookup = load_player_exposures(args.player_exposure)
    player_exposures_by_match = index_player_exposures_by_match(
        player_exposure_lookup
    )
    files = filter_files_by_match_number(
        sorted(folder_path.glob("*.pdf")),
        match_number_min=args.match_number_min,
        match_number_max=args.match_number_max,
    )
    if args.limit is not None:
        files = files[:args.limit]
    all_players = []
    audit_rows = []
    match_info_rows = []
    team_data_rows = []
    raw_table_rows = []
    page_text_rows = []
    detected_variable_rows = []
    processing_errors = []
    
    for file_path in files:  # Remove [:2] to process all
        try:
            rows, audit, metadata, team_rows = process_pdf(
                file_path,
                args.level,
                return_audit=True,
                return_details=True,
                match_metadata_lookup=match_metadata_lookup,
                player_exposures_by_match=player_exposures_by_match,
            )
            all_players.extend(rows)
            audit_rows.append(audit)
            match_info_rows.append(metadata)
            team_data_rows.extend(team_rows)
            if args.forensic_exports:
                text_rows, variable_rows = extract_pdf_comprehensive_rows(
                    file_path,
                    metadata,
                )
                page_text_rows.extend(text_rows)
                detected_variable_rows.extend(variable_rows)
                raw_table_rows.extend(
                    extract_raw_pdf_tables(
                        file_path,
                        match_number=audit.get("match_number"),
                        game=audit.get("game"),
                    )
                )
            print(
                f"[OK] Match {audit['match_number']}: final={audit['final_rows']} "
                f"physical_missing={audit['missing_physical_rows']} "
                f"in_poss_missing={audit['missing_in_possession_rows']} "
                f"out_poss_missing={audit['missing_out_possession_rows']} "
                f"file={file_path.name}",
                flush=True,
            )
        except Exception as e:
            print(f"[ERROR] {file_path.name}: {e}", flush=True)
            processing_errors.append({"pdf_file": file_path.name, "error": str(e)})

    error_file = output_file.with_name(output_file.stem + "_errors.csv")
    if processing_errors:
        pd.DataFrame(processing_errors).to_csv(error_file, index=False)
        raise RuntimeError(
            f"Extraction stopped because {len(processing_errors)} PDFs failed. "
            f"See {error_file}; no partial player output was written."
        )
    if error_file.exists():
        error_file.unlink()
    
    # Create DataFrame with consistent columns
    df = pd.DataFrame(all_players)
    
    # Add missing columns and reorder
    for col in EXPECTED_COLUMNS:
        if col not in df.columns:
            df[col] = None
    
    extra_columns = [col for col in df.columns if col not in EXPECTED_COLUMNS]
    df = df[EXPECTED_COLUMNS + sorted(extra_columns)]
    missing_names = df["player_name"].isna() | df["player_name"].astype(str).str.strip().eq("")
    if missing_names.any():
        raise RuntimeError(
            f"FIFA API returned {int(missing_names.sum())} roster rows without a "
            "player name; PDF name repair is intentionally disabled."
        )

    numbers = pd.to_numeric(df["number"], errors="coerce")
    invalid_rows = df[
        (df["role"].eq("starter") & ~df["position"].isin({"GK", "DF", "MF", "FW"}))
        | (numbers < 1)
        | (numbers > 26)
        | numbers.isna()
    ]
    if len(invalid_rows) > 0:
        invalid_file = output_file.with_name(output_file.stem + "_invalid_rows.csv")
        invalid_rows.to_csv(invalid_file, index=False)
        print(f"[WARN] Wrote {len(invalid_rows)} invalid/parser-debris rows to {invalid_file}")

    filtered_df = df[
        df["position"].isin({"DF", "MF", "FW"})
        & df["role"].eq("starter")
        & numbers.between(1, 26)
    ].copy()

    df.to_csv(output_file, index=False)
    if args.filtered_output:
        filtered_file = Path(args.filtered_output)
        filtered_df.to_csv(filtered_file, index=False)
        print(f"Saved {len(filtered_df)} filtered starting outfield players to {filtered_file}")

    audit_file = output_file.with_name(output_file.stem + "_audit.csv")
    audit_df = pd.DataFrame(audit_rows).reindex(columns=AUDIT_COLUMNS)
    audit_df.to_csv(audit_file, index=False)
    match_info_df = pd.DataFrame(match_info_rows).reindex(columns=MATCH_INFO_COLUMNS)
    match_info_file = output_file.with_name(output_file.stem + "_match_info.csv")
    match_info_df.to_csv(match_info_file, index=False)
    team_data_df = pd.DataFrame(team_data_rows).reindex(columns=TEAM_DATA_COLUMNS)
    team_data_file = output_file.with_name(output_file.stem + "_team_data.csv")
    team_data_df.to_csv(team_data_file, index=False)

    workbook_sheets = {
        "player_data_all": df,
        "starter_outfield": filtered_df,
        "match_info": match_info_df,
        "team_data": team_data_df,
        "extraction_audit": audit_df,
    }
    if args.forensic_exports:
        raw_tables_df = pd.DataFrame(raw_table_rows).reindex(columns=RAW_TABLE_COLUMNS)
        raw_tables_file = output_file.with_name(output_file.stem + "_raw_pdf_tables.csv")
        raw_tables_df.to_csv(raw_tables_file, index=False)
        page_text_df = pd.DataFrame(page_text_rows).reindex(columns=PAGE_TEXT_COLUMNS)
        page_text_file = output_file.with_name(output_file.stem + "_page_text.csv")
        page_text_df.to_csv(page_text_file, index=False)
        detected_variables_df = pd.DataFrame(detected_variable_rows).reindex(
            columns=DETECTED_VARIABLE_COLUMNS
        )
        detected_variables_file = output_file.with_name(
            output_file.stem + "_detected_variables.csv"
        )
        detected_variables_df.to_csv(detected_variables_file, index=False)
        workbook_sheets.update({
            "raw_pdf_tables": raw_tables_df,
            "page_text": page_text_df,
            "detected_variables": detected_variables_df,
        })
    else:
        for suffix in (
            "_raw_pdf_tables.csv",
            "_page_text.csv",
            "_detected_variables.csv",
        ):
            stale_file = output_file.with_name(output_file.stem + suffix)
            if stale_file.exists():
                stale_file.unlink()

    try:
        with pd.ExcelWriter(workbook_file) as writer:
            for sheet_name, sheet_df in workbook_sheets.items():
                sheet_df.to_excel(writer, sheet_name=sheet_name, index=False)
        print(f"Saved workbook to {workbook_file}")
    except Exception as exc:
        write_basic_xlsx(workbook_file, workbook_sheets)
        print(f"Saved workbook to {workbook_file} using built-in XLSX fallback ({exc})")

    missing_summary = {
        "total_distance_m": int(filtered_df["total_distance_m"].isna().sum()),
        "passes_attempted": int(filtered_df["passes_attempted"].isna().sum()),
        "total_offers": int(filtered_df["total_offers"].isna().sum()),
        "blocks": int(filtered_df["blocks"].isna().sum()),
        "top_speed_kmh": int(filtered_df["top_speed_kmh"].isna().sum()),
        "player_name": int(filtered_df["player_name"].isna().sum()),
    }
    
    print(f"\nSaved {len(df)} player rows to {output_file}")
    print(f"Saved extraction audit to {audit_file}")
    print(f"Saved match info to {match_info_file}")
    print(f"Saved team data to {team_data_file}")
    if args.forensic_exports:
        print(f"Saved raw PDF table cells to {raw_tables_file}")
        print(f"Saved page text lines to {page_text_file}")
        print(f"Saved detected PDF variables to {detected_variables_file}")
    print(f"Missing critical values after filtering: {missing_summary}")


if __name__ == "__main__":
    main()
