import sys
import os
import re
import csv
import traceback
import argparse

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LOCAL_DEPS = os.path.join(SCRIPT_DIR, ".deps")
if os.path.isdir(LOCAL_DEPS):
    sys.path.insert(0, LOCAL_DEPS)

import pymupdf
DEFAULT_LEVEL = "ADULT_WC_2022"
DEFAULT_INPUT_DIR = "adult_wc22"

def extract_formations(text):
    lines = [ln.strip() for ln in text.splitlines()]
    if not lines:
        return {}

    # --- 1. Flexible pattern for "FORMATION" (handles spaces inside) and numbers like "4 - 4 - 2" ---
    pattern = re.compile(
        r'F\s*O\s*R\s*M\s*A\s*T\s*I\s*O\s*N\s+((?:\d+\s*-\s*)+\d+|N\s*/?\s*A)',
        flags=re.IGNORECASE
    )

    formation_info = []
    for i, ln in enumerate(lines):
        m = pattern.search(ln)
        if m:
            # remove any extra spaces around hyphens (e.g. "4 - 4 - 2" -> "4-4-2")
            clean_formation = re.sub(r'\s*-\s*', '-', m.group(1).strip())
            formation_info.append((i, clean_formation))

    if len(formation_info) < 2:
        return {}

    # --- 2. Get first two formations ---
    formations = [f for _, f in formation_info[:2]]

    # --- 3. Find next two team names after the second formation line ---
    second_index = formation_info[1][0]
    teams = []
    for ln in lines[second_index + 1:]:
        ln = ln.strip()
        if not ln:  # skip empty
            continue
        if re.search(r'[A-Za-z]', ln):  # must contain at least one letter
            teams.append(ln)
        if len(teams) == 2:
            break

    # --- 4. Build dictionary ---
    if len(teams) == 2:
        return {teams[0]: formations[0], teams[1]: formations[1]}
    else:
        return {}


def extract_defensive_pressure(page_text):
    lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
    if len(lines) < 3 or lines[0] != "Defensive Pressure":
        raise ValueError("Expected a Defensive Pressure page")

    team_left = lines[1]
    team_right = lines[2]

    metrics = {
        "team_left": team_left,
        "team_right": team_right
    }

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
        # Stop before the schematic/field-direction legend.
        if line == "DIRECTION":
            break

        if line not in metric_labels:
            continue
        if i == 0 or i + 1 >= len(lines):
            continue

        clean_label = metric_labels[line]
        metrics[f"{clean_label}_left"] = lines[i - 1]
        metrics[f"{clean_label}_right"] = lines[i + 1]

    return metrics

def extract_match_possession(text):
    """
    Extract possession % from Match Summary page.
    Handles layout:

    Japan
    Egypt
    Possession
    Total
    47.6%
    8.6%
    43.7%
    """



    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    # Find index of "Possession"
    try:
        pos_index = lines.index("Possession")
    except ValueError:
        return {}

    # Teams are two lines BEFORE "Possession"
    if pos_index < 2:
        return {}

    team_left = lines[pos_index - 2]
    team_right = lines[pos_index - 1]

    # After "Total" the next 3 % values appear
    try:
        total_index = lines.index("Total", pos_index)
    except ValueError:
        return {}

    percentages = []
    for ln in lines[total_index + 1:]:
        if "%" in ln:
            percentages.append(float(ln.replace("%", "")))
        if len(percentages) == 3:
            break

    if len(percentages) < 3:
        return {}

    return {
        team_left: percentages[0],
        team_right: percentages[2]
    }

parser = argparse.ArgumentParser(
    description="Extract team-level TSA and pressure data from FIFA post-match report PDFs."
)
parser.add_argument("--level", default=DEFAULT_LEVEL)
parser.add_argument("--input-dir", default=DEFAULT_INPUT_DIR)
parser.add_argument("--output", default=None)
parser.add_argument("--match-number-min", type=int, default=None)
parser.add_argument("--match-number-max", type=int, default=None)
args = parser.parse_args()

LEVEL = args.level
folder_path = args.input_dir
if not os.path.isabs(folder_path):
    folder_path = os.path.join(SCRIPT_DIR, folder_path)
output_file = args.output or os.path.join(SCRIPT_DIR, f"TSA_{LEVEL}.csv")

# Keywords to identify relevant pages
keywords = ["In Possession Line Height & Team Length", "Defensive Line Height & Team Length"]

# Open the CSV file and write headers first
with open(output_file, "w", newline='') as outfile:
    writer = csv.writer(outfile)
    
    # Define the header based on the expected structure
    header = [
        "match_number", "level",
        "game", "team", "Formation","possession_pct",

        # Possession
        "possession_build_width", "possession_build_height", "possession_build_distance",
        "possession_progression_width", "possession_progression_height", "possession_progression_distance",
        "possession_third_width", "possession_third_height", "possession_third_distance",

        # Defensive block
        "defensive_high_width", "defensive_high_height", "defensive_high_distance",
        "defensive_mid_width", "defensive_mid_height", "defensive_mid_distance",
        "defensive_low_width", "defensive_low_height", "defensive_low_distance",

        # Defensive pressure
        "total_pressures",
        "direct_pressures",
        "avg_pressure_duration",
        "forced_turnovers",
        "ball_recovery_time",
        "pushing_on_into_pressing",
        "pushing_on",
        "pressing_direction_inside",
        "pressing_direction_outside"
    ]

    writer.writerow(header)
    
    # Iterate through each PDF file in the folder
    for filename in os.listdir(folder_path):
        if filename.endswith(".pdf"):
            pdf_path = os.path.join(folder_path, filename)

            try:
                # Open the PDF
                doc = pymupdf.open(pdf_path)
                first_page_text = doc[0].get_text("text")
                third_page_text = doc[2].get_text("text")
                possession_percentages = extract_match_possession(third_page_text)
                # Find the dedicated Defensive Pressure page. The match summary
                # also contains "Defensive Pressures Applied", so require the
                # page title instead of matching any occurrence of the phrase.
                defensive_pressure_page = None
                for page_num in range(len(doc)):
                    text = doc[page_num].get_text("text")
                    first_non_empty = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
                    if first_non_empty == "Defensive Pressure":
                        defensive_pressure_page = page_num
                        break
                if defensive_pressure_page is None:
                    raise ValueError("Could not find Defensive Pressure page")

                #Import first number after the world "match" using RE
                match_number = re.search(r'Match\s+(\d+)', first_page_text).group(1)
                match_number_int = int(match_number)
                if args.match_number_min is not None and match_number_int < args.match_number_min:
                    doc.close()
                    continue
                if args.match_number_max is not None and match_number_int > args.match_number_max:
                    doc.close()
                    continue
                print(f"Processing Match {match_number} from file {filename}")
                second_page_text = doc[1].get_text("text")

                formations = extract_formations(second_page_text)
                defensive_pressure = extract_defensive_pressure(doc[defensive_pressure_page].get_text("text"))
                pressure_by_team = {}

                left = defensive_pressure["team_left"]
                right = defensive_pressure["team_right"]

                def build_pressure(team_side):
                    suffix = "left" if team_side == "left" else "right"
                    return {
                        "total_pressures": defensive_pressure.get(f"total_pressures_{suffix}"),
                        "direct_pressures": defensive_pressure.get(f"direct_pressures_{suffix}"),
                        "avg_pressure_duration": defensive_pressure.get(f"avg_pressure_duration_{suffix}"),
                        "forced_turnovers": defensive_pressure.get(f"forced_turnovers_{suffix}"),
                        "ball_recovery_time": defensive_pressure.get(f"ball_recovery_time_{suffix}"),
                        "pushing_on_into_pressing": defensive_pressure.get(f"pushing_on_into_pressing_{suffix}"),
                        "pushing_on": defensive_pressure.get(f"pushing_on_{suffix}"),
                        "pressing_direction_inside": defensive_pressure.get(f"pressing_direction_inside_{suffix}"),
                        "pressing_direction_outside": defensive_pressure.get(f"pressing_direction_outside_{suffix}")
                    }


                pressure_by_team[left] = build_pressure("left")
                pressure_by_team[right] = build_pressure("right")



                # Get match identifier (first line of the first page)
                first_line = first_page_text.split("\n")[0].strip()

                match_data = {
                    'possession': {},
                    'defensive': {}
                }

                # Process each page in the document
                for page_num in range(len(doc)):
                    text = doc[page_num].get_text("text")

                    # Check if any relevant keyword is present in the text
                    for keyword in keywords:
                        if keyword in text:
                            lines = text.split("\n")
                            
                            # Find the line containing the keyword
                            for i, line in enumerate(lines):
                                if keyword in line:
                                    team = lines[i + 1].strip() if i + 1 < len(lines) else "Unknown"
                                    first_word = lines[0].split()[0].strip()  # Get the first word ("In" or "Defensive")
                                    break

                            # Extract the direction numbers (distance data)
                            direction_numbers = direction_numbers = re.findall(r'(?:DIRECTION|DI\s+REC\s+T\s+I\s+ON)\s+(\d+)m\s+(\d+)m\s+(\d+)m', text)
                            extracted_data = {
                                "first_word": first_word,
                                "team": team,
                                "distances": [list(map(int, nums)) for nums in direction_numbers]
                            }

                            if first_word == "In":
                                match_data['possession'][team] = extracted_data['distances']
                                #print (f"{extracted_data['distances']} fimmmmmm")
                            elif first_word == "Defensive":
                                match_data['defensive'][team] = extracted_data['distances']
                                #print (f"{extracted_data['distances']} fimmmmmm")
                # Now add the data for each team in the match
                for team, possession_data in match_data['possession'].items():
                    if team in match_data['defensive']:
                        
                        # Write data row for each team
                        
                        pressure = pressure_by_team.get(team, {})

                        row = [
                            match_number,
                            LEVEL,
                            first_line,
                            team,
                            formations.get(team),
                            possession_percentages.get(team),

                            # Possession
                            possession_data[0][0], possession_data[0][1], possession_data[0][2],
                            possession_data[1][0], possession_data[1][1], possession_data[1][2],
                            possession_data[2][0], possession_data[2][1], possession_data[2][2],

                            # Defensive block
                            match_data['defensive'][team][0][0], match_data['defensive'][team][0][1], match_data['defensive'][team][0][2],
                            match_data['defensive'][team][1][0], match_data['defensive'][team][1][1], match_data['defensive'][team][1][2],
                            match_data['defensive'][team][2][0], match_data['defensive'][team][2][1], match_data['defensive'][team][2][2],

                            # Defensive pressure
                            pressure.get("total_pressures"),
                            pressure.get("direct_pressures"),
                            pressure.get("avg_pressure_duration"),
                            pressure.get("forced_turnovers"),
                            pressure.get("ball_recovery_time"),
                            pressure.get("pushing_on_into_pressing"),
                            pressure.get("pushing_on"),
                            pressure.get("pressing_direction_inside"),
                            pressure.get("pressing_direction_outside"),
                        ]

                        writer.writerow(row)  # Write the row for the current match and team
                doc.close()  # Close the document

            except Exception as e:
                print(f"Error processing {filename}: {e}")
                traceback.print_exc()
                break
