from pathlib import Path
import argparse
import re
import sys


ROOT = Path(__file__).resolve().parents[3]
DATA_INPUT = ROOT / "data_analysis" / "data" / "input"
EXTRACTION = ROOT / "data_extraction"
OUTPUT_DIR = ROOT / "data_analysis" / "outputs" / "index_exploratory" / "defensive_performance_index_three_sources_final"
LOCAL_DEPS = ROOT / "data_extraction" / ".deps"
if LOCAL_DEPS.exists():
    sys.path.insert(0, str(LOCAL_DEPS))
if str(EXTRACTION) not in sys.path:
    sys.path.insert(0, str(EXTRACTION))

import pandas as pd

from fifa_match_minutes import normalize_team_key


FINAL_INPUT = DATA_INPUT / "All_player_data_with_TSA_three_sources_reconciled.csv"

POSITION_KEEP = {"DF", "MF", "FW"}
MIN_COMPLETED_MINUTES = 90

LEVEL_CONFIG = {
    "U_17": {
        "player_file": EXTRACTION / "U_17_player_data.csv",
        "tsa_file": EXTRACTION / "TSA_U_17.csv",
        "team_data_files": [
            EXTRACTION / "U_17_player_data_team_data.csv",
            EXTRACTION / "U_17_player_data_all_team_data.csv",
        ],
        "final_level": "U_17",
        "tournament_year": 2025,
        "tournament": "fifa_u17_world_cup_2025",
        "group_match_max": 72,
        "all_match_max": 104,
    },
    "ADULT_WC_2022": {
        "player_file": EXTRACTION / "ADULT_WC_2022_player_data.csv",
        "tsa_file": EXTRACTION / "TSA_ADULT_WC_2022.csv",
        "team_data_files": [
            EXTRACTION / "ADULT_WC_2022_player_data_team_data.csv",
        ],
        "final_level": "FWC_2022",
        "tournament_year": 2022,
        "tournament": "fifa_world_cup_2022",
        "group_match_max": 48,
        "all_match_max": 64,
    },
    "ADULT_WC_2026": {
        "player_file": EXTRACTION / "ADULT_WC_2026_player_data.csv",
        "tsa_file": EXTRACTION / "TSA_ADULT_WC_2026.csv",
        "team_data_files": [
            EXTRACTION / "ADULT_WC_2026_player_data_team_data.csv",
        ],
        "final_level": "FWC_2026",
        "tournament_year": 2026,
        "tournament": "fifa_world_cup_2026",
        "group_match_max": 72,
        "all_match_max": 104,
    },
}

ZONE_RENAMES = {
    "zone_2_7_13_kmh_m": "zone_2_7_15_kmh_m",
    "zone_3_13_19_kmh_m": "zone_3_15_20_kmh_m",
    "zone_4_19_23_kmh_m": "zone_4_20_25_kmh_m",
    "zone_5_23_plus_kmh_m": "zone_5_25_plus_kmh_m",
}

TSA_COLUMN_RENAMES = {
    "Formation": "formation",
    "pushing_on": "team_pushing_on",
    "pushing_on_into_pressing": "team_pushing_on_into_pressing",
}

PHASE_VARIABLE_MAP = {
    "Long Ball": "long_ball_pct",
    "Build Up Unopposed": "build_up_unopposed_pct",
    "Build Up Opposed": "build_up_opposed_pct",
    "Progression": "progression_pct",
    "Final Third": "final_third_pct",
    "Set Piece": "set_piece_pct",
    "Attacking Transition": "attacking_transition_pct",
    "Defensive Transition": "defensive_transition_pct",
    "Counter-press": "counterpress_pct",
    "Recovery": "recovery_pct",
}

SUMMED_PLAYER_TO_TEAM = {
    "total_offers": "offers_made",
    "in_front": "team_in_front_movements",
    "in_between": "team_in_between_movements",
    "out_to_in": "team_out_to_in_movements",
    "in_to_out": "team_in_to_out_movements",
    "in_behind": "team_in_behind_movements",
}

PLAYER_NAME_FIXES = [
    {
        "level": "U_17",
        "match_number": 88,
        "team": "Portugal",
        "number": "9",
        "player_name": "ANISIO CABRAL",
    },
]


def read_csv(path: Path) -> pd.DataFrame:
    for encoding in ("utf-8", "latin-1", "cp1252"):
        try:
            return pd.read_csv(path, keep_default_na=False, encoding=encoding)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(path, keep_default_na=False)


def missing_like(series: pd.Series) -> pd.Series:
    return series.isna() | series.astype(str).str.strip().isin({"", "nan", "NaN", "None"})


def completed_at_least_90_minutes(df: pd.DataFrame) -> pd.Series:
    minutes = pd.to_numeric(df.get("minutes_played", ""), errors="coerce")
    return minutes.ge(MIN_COMPLETED_MINUTES)


def validate_player_minutes(df: pd.DataFrame, level: str) -> dict:
    required = {
        "minutes_played",
        "minutes_played_api",
        "minutes_played_source",
        "match_duration_minutes",
        "went_to_extra_time",
        "match_status",
        "fifa_match_id",
        "fifa_player_id",
        "fifa_role",
        "fifa_position_code",
        "fifa_position",
        "api_substitution_observed",
        "substitution_on_minute_api",
        "substitution_off_minute_api",
        "substitution_on_period_api",
        "substitution_off_period_api",
    }
    missing = sorted(required - set(df.columns))
    if missing:
        raise RuntimeError(
            f"{level}: player extraction predates the FIFA-duration fix; missing "
            f"columns: {', '.join(missing)}. Rerun main_workflow_optmized.py."
        )

    minutes = pd.to_numeric(df["minutes_played"], errors="coerce")
    api_minutes = pd.to_numeric(df["minutes_played_api"], errors="coerce")
    api_on = pd.to_numeric(df["substitution_on_minute_api"], errors="coerce")
    api_off = pd.to_numeric(df["substitution_off_minute_api"], errors="coerce")
    duration = pd.to_numeric(df["match_duration_minutes"], errors="coerce")
    invalid = minutes.isna() | duration.isna() | ~duration.isin([90, 120])
    invalid |= minutes.lt(0) | minutes.gt(duration)
    if invalid.any():
        bad = df.loc[
            invalid,
            ["match_number", "team", "number", "player_name", "minutes_played", "match_duration_minutes"],
        ].head(20)
        raise RuntimeError(
            f"{level}: found {int(invalid.sum())} invalid player-minute rows:\n"
            f"{bad.to_string(index=False)}"
        )

    missing_api = api_minutes.isna() | missing_like(df["fifa_player_id"])
    if missing_api.any():
        raise RuntimeError(
            f"{level}: {int(missing_api.sum())} players have no FIFA API exposure. "
            "PDF-derived minutes are not allowed as a fallback."
        )
    api_difference = minutes - api_minutes
    if api_difference.ne(0).any():
        raise RuntimeError(
            f"{level}: final minutes_played differs from minutes_played_api for "
            f"{int(api_difference.ne(0).sum())} rows. FIFA API exposure must be the "
            "sole source of truth."
        )
    invalid_sources = ~df["minutes_played_source"].astype(str).str.startswith("fifa_api_")
    if invalid_sources.any():
        raise RuntimeError(
            f"{level}: {int(invalid_sources.sum())} rows have a non-API player-minute "
            "source. Regenerate the extraction with the current workflow."
        )
    active = api_minutes.gt(0)
    invalid_intervals = active & (
        api_on.isna()
        | api_off.isna()
        | api_off.lt(api_on)
        | api_off.sub(api_on).ne(api_minutes)
    )
    if invalid_intervals.any():
        raise RuntimeError(
            f"{level}: {int(invalid_intervals.sum())} active players have an invalid "
            "FIFA API on/off interval."
        )
    role_mismatch = (
        df["role"].astype(str).str.lower().str.strip()
        != df["fifa_role"].astype(str).str.lower().str.strip()
    )
    if role_mismatch.any():
        raise RuntimeError(
            f"{level}: {int(role_mismatch.sum())} extracted roster roles disagree "
            "with FIFA API starter status."
        )
    position_mismatch = (
        df["position"].astype(str).str.upper().str.strip()
        != df["fifa_position"].astype(str).str.upper().str.strip()
    )
    if position_mismatch.any():
        raise RuntimeError(
            f"{level}: {int(position_mismatch.sum())} player positions disagree with "
            "the FIFA API roster."
        )

    extra_time = df["went_to_extra_time"].astype(str).str.lower().isin(["true", "1"])
    duration_mismatch = (extra_time & duration.ne(120)) | (~extra_time & duration.ne(90))
    if duration_mismatch.any():
        raise RuntimeError(
            f"{level}: {int(duration_mismatch.sum())} rows have inconsistent "
            "extra-time status and nominal match duration."
        )

    return {
        "fifa_duration_validated_rows": len(df),
        "fifa_api_player_rows": len(df),
        "fifa_api_active_rows": int(minutes.gt(0).sum()),
        "fifa_api_substitution_rows": int(
            df["api_substitution_observed"].astype(str).str.lower().isin(["true", "1"]).sum()
        ),
        "extra_time_player_rows": int(extra_time.sum()),
        "extra_time_matches": int(df.loc[extra_time, "match_number"].nunique()),
        "final_api_minute_disagreements": 0,
    }


def normalize_match_number(series: pd.Series) -> pd.Series:
    return pd.to_numeric(
        series.astype(str).str.strip().str.replace(r"\.0$", "", regex=True),
        errors="coerce",
    ).astype("Int64")


def clean_key_text(series: pd.Series) -> pd.Series:
    return series.astype(str).str.replace(r"\s+", " ", regex=True).str.strip()


def repair_missing_top_speed(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if "top_speed_kmh" not in df.columns or "sprints" not in df.columns:
        return df

    df["sprints"] = df["sprints"].astype("object")
    df["top_speed_kmh"] = df["top_speed_kmh"].astype("object")
    sprints_numeric = pd.to_numeric(df["sprints"], errors="coerce")
    top_speed_numeric = pd.to_numeric(df["top_speed_kmh"], errors="coerce")
    shifted_top_speed = top_speed_numeric.isna() & sprints_numeric.between(20, 40)

    df.loc[shifted_top_speed, "top_speed_kmh"] = df.loc[shifted_top_speed, "sprints"].astype(str)
    df.loc[shifted_top_speed, "sprints"] = ""
    return df


def filter_analysis_scope(df: pd.DataFrame, config: dict, scope: str) -> pd.DataFrame:
    df = df.copy()
    df["match_number"] = normalize_match_number(df["match_number"])
    match_max = config["group_match_max"] if scope == "group" else config["all_match_max"]
    return df[df["match_number"].between(1, match_max)].copy()


def load_player_data(config: dict, scope: str) -> tuple[pd.DataFrame, dict]:
    path = config["player_file"]
    if not path.exists():
        raise FileNotFoundError(f"Missing player extraction file: {path}")

    df = read_csv(path)
    df = df.rename(columns=ZONE_RENAMES)
    if "level" not in df.columns:
        df["level"] = config["final_level"]
    df["level"] = df["level"].replace({"ADULT_WC_2022": "FWC_2022", "ADULT_WC_2026": "FWC_2026"})
    df = repair_missing_top_speed(df)
    df = filter_analysis_scope(df, config, scope)
    lineup_rows = df[df["role"].isin(["starter", "substitute"])].copy()
    minutes_audit = validate_player_minutes(lineup_rows, config["final_level"])
    starter_outfield = lineup_rows[
        lineup_rows["position"].isin(POSITION_KEEP) & lineup_rows["role"].eq("starter")
    ].copy()
    completion_mask = completed_at_least_90_minutes(starter_outfield)
    completed = starter_outfield[completion_mask].copy()
    filter_audit = {
        "starter_outfield_rows_before_completion_filter": len(starter_outfield),
        "completed_90_starter_outfield_rows": len(completed),
        "removed_subbed_starter_outfield_rows": int((~completion_mask).sum()),
        **minutes_audit,
    }
    return completed, filter_audit


def load_tsa_data(config: dict, scope: str) -> pd.DataFrame:
    path = config["tsa_file"]
    if not path.exists():
        raise FileNotFoundError(f"Missing TSA extraction file: {path}")

    df = read_csv(path).rename(columns=TSA_COLUMN_RENAMES)
    if "level" not in df.columns:
        df["level"] = config["final_level"]
    df["level"] = df["level"].replace({"ADULT_WC_2022": "FWC_2022", "ADULT_WC_2026": "FWC_2026"})
    df = filter_analysis_scope(df, config, scope)
    return df


def first_existing(paths: list[Path]) -> Path | None:
    for path in paths:
        if path.exists():
            return path
    return None


def derive_phase_context(config: dict) -> pd.DataFrame:
    path = first_existing(config.get("team_data_files", []))
    if path is None:
        return pd.DataFrame(columns=["match_number", "game", "team"])

    long_df = read_csv(path)
    required = {"match_number", "game", "team", "section", "variable", "value"}
    if not required.issubset(long_df.columns):
        return pd.DataFrame(columns=["match_number", "game", "team"])

    phase = long_df[
        long_df["variable"].isin(PHASE_VARIABLE_MAP)
        & long_df["team"].eq("Phases of Play")
    ].copy()
    if phase.empty:
        return pd.DataFrame(columns=["match_number", "game", "team"])

    phase["team"] = phase["section"]
    phase["variable"] = phase["variable"].map(PHASE_VARIABLE_MAP)
    phase = phase[["match_number", "game", "team", "variable", "value"]]
    phase["match_number"] = normalize_match_number(phase["match_number"])
    wide = (
        phase
        .drop_duplicates(["match_number", "game", "team", "variable"])
        .pivot(index=["match_number", "game", "team"], columns="variable", values="value")
        .reset_index()
    )
    wide.columns.name = None
    return wide


def merge_level(raw_level: str, config: dict, scope: str) -> tuple[pd.DataFrame, dict]:
    player, player_filter_audit = load_player_data(config, scope)
    tsa = load_tsa_data(config, scope)

    # The API and TSA files use different human-readable game labels
    # (for example, "Qatar v Italy" versus "Qatar 0 - 1 Italy"). A label is
    # not an identifier, so reconcile on tournament, match number, and team.
    for df in (player, tsa):
        df["game"] = clean_key_text(df["game"])
        df["team"] = clean_key_text(df["team"])
        df["_team_key"] = df["team"].map(normalize_team_key)

    key_cols = ["match_number", "_team_key", "level"]
    duplicate_tsa = tsa.duplicated(key_cols, keep=False)
    duplicate_file = OUTPUT_DIR / f"{config['final_level']}_duplicate_tsa_keys.csv"
    if duplicate_tsa.any():
        tsa.loc[duplicate_tsa].sort_values(key_cols).to_csv(duplicate_file, index=False)
        raise RuntimeError(
            f"{raw_level}: TSA contains {int(duplicate_tsa.sum())} rows with duplicate "
            f"tournament-match-team keys. See {duplicate_file}"
        )
    if duplicate_file.exists():
        duplicate_file.unlink()

    tsa = tsa.rename(columns={"game": "tsa_game", "team": "tsa_team"})

    merged = player.merge(
        tsa,
        on=key_cols,
        how="left",
        indicator=True,
        suffixes=("", "_tsa"),
        validate="many_to_one",
    )
    unmatched = merged["_merge"].ne("both")
    unmatched_file = OUTPUT_DIR / f"{config['final_level']}_unmatched_tsa_rows.csv"
    if unmatched.any():
        merged.loc[
            unmatched,
            ["match_number", "game", "team", "level", "player_name", "number", "_team_key"],
        ].to_csv(unmatched_file, index=False)
        raise RuntimeError(
            f"{raw_level}: {int(unmatched.sum())} player rows did not match TSA rows. "
            f"See {unmatched_file}"
        )
    if unmatched_file.exists():
        unmatched_file.unlink()
    merged = merged.drop(columns=["_merge", "_team_key"])

    phase = derive_phase_context(config)
    if not phase.empty:
        merged = merged.merge(phase, on=["match_number", "game", "team"], how="left", suffixes=("", "_phase"))

    merged["level"] = config["final_level"]
    merged["tournament_year"] = config["tournament_year"]
    merged["tournament"] = config["tournament"]
    if "stage" not in merged.columns:
        merged["stage"] = merged.get("group_stage", "")
    if "source_pdf" not in merged.columns:
        merged["source_pdf"] = ""

    team_matches = merged[["match_number", "team"]].drop_duplicates().shape[0]
    expected_team_matches = (
        config["group_match_max"] if scope == "group" else config["all_match_max"]
    ) * 2
    audit = {
        "level": config["final_level"],
        "scope": scope,
        "player_file": str(config["player_file"]),
        "tsa_file": str(config["tsa_file"]),
        "team_data_file": str(first_existing(config.get("team_data_files", [])) or ""),
        "player_rows": len(merged),
        "matches": int(merged["match_number"].nunique()),
        "team_matches": team_matches,
        "expected_team_matches": expected_team_matches,
        "unmatched_tsa_rows": int(unmatched.sum()),
        **player_filter_audit,
    }

    if team_matches != expected_team_matches:
        raise RuntimeError(
            f"{raw_level}: expected {expected_team_matches} {scope}-scope team-match rows, "
            f"found {team_matches}"
        )

    return merged, audit


def parse_score(game: str, team: str):
    parts = str(game).split(" - ")
    if len(parts) != 2:
        return None, None
    left, right = parts
    if str(team) in left:
        team_part, opponent_part = left, right
    else:
        team_part, opponent_part = right, left
    team_goal = re.search(r"\d+", team_part)
    opponent_goal = re.search(r"\d+", opponent_part)
    if not team_goal or not opponent_goal:
        return None, None
    return int(team_goal.group()), int(opponent_goal.group())


def add_result_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    def score_for_team(row):
        team_key = normalize_team_key(row.get("team", ""))
        home_key = normalize_team_key(row.get("fifa_home_team", ""))
        away_key = normalize_team_key(row.get("fifa_away_team", ""))
        home_score = pd.to_numeric(row.get("fifa_home_score", ""), errors="coerce")
        away_score = pd.to_numeric(row.get("fifa_away_score", ""), errors="coerce")
        if pd.notna(home_score) and pd.notna(away_score):
            if team_key == home_key:
                return int(home_score), int(away_score)
            if team_key == away_key:
                return int(away_score), int(home_score)
        return parse_score(row.get("tsa_game", row.get("game", "")), row.get("team", ""))

    parsed = df.apply(score_for_team, axis=1)
    df["team_goals"] = [x[0] for x in parsed]
    df["opponent_goals"] = [x[1] for x in parsed]
    df["match_result"] = [
        "W" if tg is not None and og is not None and tg > og else
        "D" if tg is not None and og is not None and tg == og else
        "L" if tg is not None and og is not None else ""
        for tg, og in zip(df["team_goals"], df["opponent_goals"])
    ]
    df["team_points"] = df["match_result"].map({"W": 3, "D": 1, "L": 0}).fillna("")
    return df


def add_summed_team_metrics(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for source_col in SUMMED_PLAYER_TO_TEAM:
        if source_col not in df.columns:
            df[source_col] = ""
    preexisting_targets = set(df.columns)

    numeric = df[["level", "match_number", "team"] + list(SUMMED_PLAYER_TO_TEAM)].copy()
    for source_col in SUMMED_PLAYER_TO_TEAM:
        numeric[source_col] = pd.to_numeric(numeric[source_col], errors="coerce")

    summed = (
        numeric
        .groupby(["level", "match_number", "team"], as_index=False)
        .agg({source_col: "sum" for source_col in SUMMED_PLAYER_TO_TEAM})
        .rename(columns=SUMMED_PLAYER_TO_TEAM)
    )
    df = df.merge(summed, on=["level", "match_number", "team"], how="left", suffixes=("", "_derived"))
    for target_col in SUMMED_PLAYER_TO_TEAM.values():
        if target_col not in preexisting_targets:
            continue
        derived = f"{target_col}_derived"
        if derived in df.columns:
            missing = missing_like(df[target_col])
            df[target_col] = df[target_col].astype("object")
            df.loc[missing, target_col] = df.loc[missing, derived]
            df = df.drop(columns=[derived])
    return df


def apply_player_name_fixes(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for fix in PLAYER_NAME_FIXES:
        mask = (
            df["level"].eq(fix["level"])
            & pd.to_numeric(df["match_number"], errors="coerce").eq(fix["match_number"])
            & df["team"].eq(fix["team"])
            & df["number"].astype(str).eq(fix["number"])
            & missing_like(df["player_name"])
        )
        df.loc[mask, "player_name"] = fix["player_name"]
    return df


def add_unique_ids(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    match_num = pd.to_numeric(df["match_number"], errors="coerce").astype("Int64")
    df["match_id"] = df["level"].astype(str) + "_M" + match_num.astype(str).str.zfill(3)
    df["team_match_id"] = df["match_id"] + "_" + df["team"].astype(str)
    return df


def write_coverage(reconciled: pd.DataFrame) -> None:
    coverage_rows = []
    for col in reconciled.columns:
        if col in {"level", "match_number", "match_id", "team_match_id", "team", "player_name"}:
            continue
        for level, sub in reconciled.groupby("level"):
            non_missing = int((~missing_like(sub[col])).sum())
            coverage_rows.append({
                "variable": col,
                "level": level,
                "non_missing_rows": non_missing,
                "rows": len(sub),
                "coverage_pct": non_missing / len(sub) if len(sub) else 0,
            })
    pd.DataFrame(coverage_rows).to_csv(OUTPUT_DIR / "variable_coverage_by_level.csv", index=False)


def main(scope: str = "all"):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    merged_levels = []
    audit_rows = []
    for raw_level, config in LEVEL_CONFIG.items():
        merged, audit = merge_level(raw_level, config, scope)
        merged_levels.append(merged)
        audit_rows.append(audit)

    reconciled = pd.concat(merged_levels, ignore_index=True, sort=False)
    reconciled = add_result_columns(reconciled)
    reconciled = apply_player_name_fixes(reconciled)
    reconciled = add_summed_team_metrics(reconciled)
    reconciled = add_unique_ids(reconciled)

    preferred = [
        "tournament_year", "tournament", "match_id", "team_match_id",
        "match_number", "stage", "game", "level", "team", "number",
        "player_name", "position", "role", "minutes_played",
        "minutes_played_api", "minutes_played_source",
        "match_duration_minutes", "went_to_extra_time", "match_status",
        "fifa_match_id", "fifa_player_id", "source_pdf",
    ]
    remaining = [c for c in reconciled.columns if c not in preferred]
    reconciled = reconciled[preferred + remaining]

    FINAL_INPUT.parent.mkdir(parents=True, exist_ok=True)
    reconciled.to_csv(FINAL_INPUT, index=False)
    reconciled.to_csv(OUTPUT_DIR / "All_player_data_with_TSA_three_sources_reconciled.csv", index=False)

    summary = (
        reconciled
        .groupby("level")
        .agg(
            player_rows=("player_name", "size"),
            matches=("match_number", "nunique"),
            team_matches=("team_match_id", "nunique"),
            blank_player_names=("player_name", lambda s: int(missing_like(s).sum())),
        )
        .reset_index()
    )
    summary.to_csv(OUTPUT_DIR / "dataset_level_summary.csv", index=False)
    pd.DataFrame(audit_rows).to_csv(OUTPUT_DIR / "dataset_build_audit.csv", index=False)
    write_coverage(reconciled)

    print(summary.to_string(index=False))
    print(f"Saved reconciled input to {FINAL_INPUT}")
    print(f"Saved audit outputs to {OUTPUT_DIR}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Build the reconciled three-tournament DPI input dataset."
    )
    parser.add_argument(
        "--scope",
        choices=["group", "all"],
        default="all",
        help="Use group-stage reports only or all available tournament phases.",
    )
    main(parser.parse_args().scope)
