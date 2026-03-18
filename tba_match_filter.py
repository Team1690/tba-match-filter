"""
TBA Match Filter — Find FRC 2026 matches based on score and climb conditions.

Uses The Blue Alliance API v3.
Run the script and it will prompt you for all settings interactively.
"""

import requests
import csv
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import inquirer

# Max parallel requests to TBA API — keep reasonable to avoid rate limits
MAX_WORKERS = 10

# ──────────────────────────────────────────────
# Default API key — replace or enter at prompt
# ──────────────────────────────────────────────
DEFAULT_API_KEY = "Q7k2X4Erid8KqVXRt82GICzJAC9ZkIpBogQHJ4sIwJACU9u29bHNE6AElJWRKMk4"

# Year is hardcoded to 2026 — change only in code
YEAR = 2026


# ──────────────────────────────────────────────
# Interactive prompts using inquirer
# ──────────────────────────────────────────────

def prompt_config():
    """Walk the user through all filter settings with arrow-key menus."""

    print()
    print("=" * 50)
    print("  TBA Match Filter — Configuration")
    print("=" * 50)
    print()

    # --- Page 1: General ---
    general = inquirer.prompt([
        inquirer.Text(
            "api_key",
            message="TBA API key",
            default=DEFAULT_API_KEY,
        ),
        inquirer.List(
            "event_scope",
            message="Event scope",
            choices=["All 2026 events", "Specific event"],
            default="All 2026 events",
        ),
    ])
    if general is None:
        sys.exit(0)

    event_key = None
    if general["event_scope"] == "Specific event":
        ev = inquirer.prompt([
            inquirer.Text("event_key", message="Event key (e.g. 2026casj)"),
        ])
        if ev is None:
            sys.exit(0)
        event_key = ev["event_key"]

    # --- Page 2: Score filter ---
    print()
    score_toggle = inquirer.prompt([
        inquirer.List(
            "score_enabled",
            message="Score filter",
            choices=["Enabled", "Disabled"],
            default="Disabled",
        ),
    ])
    if score_toggle is None:
        sys.exit(0)

    score_enabled = score_toggle["score_enabled"] == "Enabled"
    score_field = "totalPoints"
    score_min = 0
    score_mode = "any"

    if score_enabled:
        score_opts = inquirer.prompt([
            inquirer.List(
                "field",
                message="Score field to filter on",
                choices=[
                    ("Total Points", "totalPoints"),
                    ("Auto Points", "totalAutoPoints"),
                    ("Teleop Points", "totalTeleopPoints"),
                ],
                default="totalPoints",
            ),
            inquirer.Text(
                "min_value",
                message="Minimum score",
                default="100",
                validate=lambda _, v: v.isdigit() or "Enter a number",
            ),
            inquirer.List(
                "mode",
                message="Which alliances must meet the score?",
                choices=[
                    ("Any alliance (red OR blue)", "any"),
                    ("Both alliances (red AND blue)", "both"),
                ],
                default="any",
            ),
        ])
        if score_opts is None:
            sys.exit(0)
        score_field = score_opts["field"]
        score_min = int(score_opts["min_value"])
        score_mode = score_opts["mode"]

    # --- Page 3: Auto climb filter ---
    print()
    auto_toggle = inquirer.prompt([
        inquirer.List(
            "auto_climb_enabled",
            message="Auto climb filter",
            choices=["Enabled", "Disabled"],
            default="Disabled",
        ),
    ])
    if auto_toggle is None:
        sys.exit(0)

    auto_climb_enabled = auto_toggle["auto_climb_enabled"] == "Enabled"
    auto_climb_min_robots = 1
    auto_climb_mode = "any"

    if auto_climb_enabled:
        auto_opts = inquirer.prompt([
            inquirer.List(
                "min_robots",
                message="Min robots that must climb in AUTO per alliance",
                choices=[("1", 1), ("2", 2), ("3", 3)],
                default=1,
            ),
            inquirer.List(
                "mode",
                message="Which alliances must meet the auto climb?",
                choices=[
                    ("Any alliance (red OR blue)", "any"),
                    ("Both alliances (red AND blue)", "both"),
                ],
                default="any",
            ),
        ])
        if auto_opts is None:
            sys.exit(0)
        auto_climb_min_robots = auto_opts["min_robots"]
        auto_climb_mode = auto_opts["mode"]

    # --- Page 4: Endgame climb filter ---
    print()
    endgame_toggle = inquirer.prompt([
        inquirer.List(
            "endgame_climb_enabled",
            message="Endgame climb filter",
            choices=["Enabled", "Disabled"],
            default="Disabled",
        ),
    ])
    if endgame_toggle is None:
        sys.exit(0)

    endgame_climb_enabled = endgame_toggle["endgame_climb_enabled"] == "Enabled"
    endgame_climb_min_robots = 1
    endgame_climb_mode = "any"

    if endgame_climb_enabled:
        endgame_opts = inquirer.prompt([
            inquirer.List(
                "min_robots",
                message="Min robots that must climb in ENDGAME per alliance",
                choices=[("1", 1), ("2", 2), ("3", 3)],
                default=1,
            ),
            inquirer.List(
                "mode",
                message="Which alliances must meet the endgame climb?",
                choices=[
                    ("Any alliance (red OR blue)", "any"),
                    ("Both alliances (red AND blue)", "both"),
                ],
                default="any",
            ),
        ])
        if endgame_opts is None:
            sys.exit(0)
        endgame_climb_min_robots = endgame_opts["min_robots"]
        endgame_climb_mode = endgame_opts["mode"]

    # --- Page 5: Output ---
    print()
    output = inquirer.prompt([
        inquirer.Text(
            "output_file",
            message="Output CSV filename",
            default="filtered_matches.csv",
        ),
    ])
    if output is None:
        sys.exit(0)

    return {
        "api_key": general["api_key"],
        "year": YEAR,
        "event_key": event_key,
        "output_file": output["output_file"],
        "score_filter": {
            "enabled": score_enabled,
            "field": score_field,
            "min_value": score_min,
            "mode": score_mode,
        },
        "auto_climb_filter": {
            "enabled": auto_climb_enabled,
            "min_robots": auto_climb_min_robots,
            "mode": auto_climb_mode,
        },
        "endgame_climb_filter": {
            "enabled": endgame_climb_enabled,
            "min_robots": endgame_climb_min_robots,
            "mode": endgame_climb_mode,
        },
    }


# ──────────────────────────────────────────────
# TBA API helpers
# ──────────────────────────────────────────────
BASE_URL = "https://www.thebluealliance.com/api/v3"


def tba_get(endpoint, api_key):
    """Make an authenticated GET request to the TBA API. Returns JSON or None on error."""
    url = f"{BASE_URL}{endpoint}"
    headers = {"X-TBA-Auth-Key": api_key}
    try:
        resp = requests.get(url, headers=headers, timeout=30)
        if resp.status_code == 401:
            print("\nERROR: Invalid API key.")
            sys.exit(1)
        if resp.status_code != 200:
            return None
        return resp.json()
    except requests.RequestException:
        return None


def get_events(year, api_key):
    """Fetch all event keys for a given year."""
    data = tba_get(f"/events/{year}/keys", api_key)
    if data is None:
        print(f"\nERROR: Could not fetch events for {year}.")
        sys.exit(1)
    return data


def get_matches(event_key, api_key):
    """Fetch all matches for an event. Returns list of match dicts."""
    data = tba_get(f"/event/{event_key}/matches", api_key)
    return data if data is not None else []


# ──────────────────────────────────────────────
# Filtering logic
# ──────────────────────────────────────────────

def check_score(breakdown, field, min_value):
    """Check if an alliance's score_breakdown meets the minimum for the given field."""
    if breakdown is None:
        return False
    value = breakdown.get(field)
    if value is None:
        return False
    return value >= min_value


def count_climbers(breakdown, phase):
    """Count how many robots in an alliance climbed during a single phase (0-3)."""
    if breakdown is None:
        return 0

    prefix = "autoTowerRobot" if phase == "auto" else "endGameTowerRobot"
    count = 0
    for i in range(1, 4):
        if breakdown.get(f"{prefix}{i}", "None") != "None":
            count += 1
    return count


def check_climb(breakdown, phase, min_robots):
    """Check if enough robots in an alliance climbed during a single phase."""
    return count_climbers(breakdown, phase) >= min_robots


def alliance_condition_met(red_result, blue_result, mode):
    """Check if the alliance mode condition is satisfied."""
    if mode == "both":
        return red_result and blue_result
    else:  # "any"
        return red_result or blue_result


def filter_matches(matches, config):
    """Apply score, auto climb, and endgame climb filters to a list of matches."""
    score_cfg = config["score_filter"]
    auto_climb_cfg = config["auto_climb_filter"]
    endgame_climb_cfg = config["endgame_climb_filter"]
    passed = []

    for match in matches:
        breakdown = match.get("score_breakdown")
        # Skip matches with no score data (e.g. unplayed matches)
        if breakdown is None:
            continue

        red_bd = breakdown.get("red")
        blue_bd = breakdown.get("blue")

        # --- Score filter ---
        if score_cfg["enabled"]:
            red_score_ok = check_score(red_bd, score_cfg["field"], score_cfg["min_value"])
            blue_score_ok = check_score(blue_bd, score_cfg["field"], score_cfg["min_value"])
            if not alliance_condition_met(red_score_ok, blue_score_ok, score_cfg["mode"]):
                continue

        # --- Auto climb filter ---
        if auto_climb_cfg["enabled"]:
            red_auto_ok = check_climb(red_bd, "auto", auto_climb_cfg["min_robots"])
            blue_auto_ok = check_climb(blue_bd, "auto", auto_climb_cfg["min_robots"])
            if not alliance_condition_met(red_auto_ok, blue_auto_ok, auto_climb_cfg["mode"]):
                continue

        # --- Endgame climb filter ---
        if endgame_climb_cfg["enabled"]:
            red_end_ok = check_climb(red_bd, "endgame", endgame_climb_cfg["min_robots"])
            blue_end_ok = check_climb(blue_bd, "endgame", endgame_climb_cfg["min_robots"])
            if not alliance_condition_met(red_end_ok, blue_end_ok, endgame_climb_cfg["mode"]):
                continue

        passed.append(match)

    return passed


# ──────────────────────────────────────────────
# Data extraction & output
# ──────────────────────────────────────────────

def extract_match_data(match):
    """Pull relevant fields from a match dict into a flat dictionary for CSV output."""
    breakdown = match.get("score_breakdown") or {}
    red_bd = breakdown.get("red") or {}
    blue_bd = breakdown.get("blue") or {}
    alliances = match.get("alliances") or {}

    red_teams = ", ".join(alliances.get("red", {}).get("team_keys", []))
    blue_teams = ", ".join(alliances.get("blue", {}).get("team_keys", []))
    match_key = match.get("key", "")

    return {
        "match_key": match_key,
        "event_key": match.get("event_key", ""),
        "match_number": match.get("match_number", ""),
        "comp_level": match.get("comp_level", ""),
        "red_teams": red_teams,
        "blue_teams": blue_teams,
        "red_totalPoints": red_bd.get("totalPoints", ""),
        "blue_totalPoints": blue_bd.get("totalPoints", ""),
        "red_totalAutoPoints": red_bd.get("totalAutoPoints", ""),
        "blue_totalAutoPoints": blue_bd.get("totalAutoPoints", ""),
        "red_totalTeleopPoints": red_bd.get("totalTeleopPoints", ""),
        "blue_totalTeleopPoints": blue_bd.get("totalTeleopPoints", ""),
        "red_autoClimbers": count_climbers(red_bd, "auto"),
        "blue_autoClimbers": count_climbers(blue_bd, "auto"),
        "red_endgameClimbers": count_climbers(red_bd, "endgame"),
        "blue_endgameClimbers": count_climbers(blue_bd, "endgame"),
        "match_link": f"https://www.thebluealliance.com/match/{match_key}",
    }


CSV_COLUMNS = [
    "match_key", "event_key", "match_number", "comp_level",
    "red_teams", "blue_teams",
    "red_totalPoints", "blue_totalPoints",
    "red_totalAutoPoints", "blue_totalAutoPoints",
    "red_totalTeleopPoints", "blue_totalTeleopPoints",
    "red_autoClimbers", "blue_autoClimbers",
    "red_endgameClimbers", "blue_endgameClimbers",
    "match_link",
]


def save_to_csv(data, filename):
    """Write a list of row dicts to a CSV file."""
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(data)


def build_sheets_text(data):
    """Build tab-separated text (with header) ready to paste into Google Sheets."""
    lines = ["\t".join(CSV_COLUMNS)]
    for row in data:
        lines.append("\t".join(str(row.get(col, "")) for col in CSV_COLUMNS))
    return "\n".join(lines)


def copy_to_clipboard(text):
    """Copy text to the system clipboard using pbcopy (macOS)."""
    proc = subprocess.Popen(["pbcopy"], stdin=subprocess.PIPE)
    proc.communicate(text.encode("utf-8"))
    return proc.returncode == 0


# ──────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────

def main():
    config = prompt_config()

    year = config["year"]
    event_key = config["event_key"]
    api_key = config["api_key"]

    # Confirm settings before running
    print()
    print("=" * 50)
    print("  Running with these settings:")
    print("=" * 50)
    print(f"  Year:  {year}")
    print(f"  Event: {event_key or 'ALL events'}")
    if config["score_filter"]["enabled"]:
        sf = config["score_filter"]
        print(f"  Score: {sf['field']} >= {sf['min_value']} (mode: {sf['mode']})")
    else:
        print("  Score: disabled")
    if config["auto_climb_filter"]["enabled"]:
        ac = config["auto_climb_filter"]
        print(f"  Auto climb: min_robots={ac['min_robots']} (mode: {ac['mode']})")
    else:
        print("  Auto climb: disabled")
    if config["endgame_climb_filter"]["enabled"]:
        ec = config["endgame_climb_filter"]
        print(f"  Endgame climb: min_robots={ec['min_robots']} (mode: {ec['mode']})")
    else:
        print("  Endgame climb: disabled")
    print(f"  Output: {config['output_file']}")
    print("=" * 50)
    print()

    # Determine which events to query
    if event_key:
        event_keys = [event_key]
    else:
        sys.stdout.write("Fetching event list... ")
        sys.stdout.flush()
        event_keys = get_events(year, api_key)
        print(f"found {len(event_keys)} events.")

    all_results = []
    total = len(event_keys)
    done = 0
    matched = 0
    lock = threading.Lock()

    def fetch_and_filter(ek):
        """Fetch matches for one event and return filtered results."""
        matches = get_matches(ek, api_key)
        if not matches:
            return []
        filtered = filter_matches(matches, config)
        return [extract_match_data(m) for m in filtered]

    # Fetch matches from all events in parallel with a live counter
    print()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(fetch_and_filter, ek): ek for ek in event_keys}
        for future in as_completed(futures):
            try:
                results = future.result()
                with lock:
                    done += 1
                    all_results.extend(results)
                    matched += len(results)
                    # Overwrite the same line with updated counter
                    sys.stdout.write(
                        f"\r  Events processed: {done}/{total}  |  Matches found: {matched}"
                    )
                    sys.stdout.flush()
            except Exception:
                with lock:
                    done += 1
                    sys.stdout.write(
                        f"\r  Events processed: {done}/{total}  |  Matches found: {matched}"
                    )
                    sys.stdout.flush()

    # Move to a new line after the counter
    print()
    print()

    if all_results:
        # Sort by the highest score in either alliance, descending
        def _best_score(row):
            try:
                red = float(row.get("red_totalPoints", 0) or 0)
            except (ValueError, TypeError):
                red = 0
            try:
                blue = float(row.get("blue_totalPoints", 0) or 0)
            except (ValueError, TypeError):
                blue = 0
            return max(red, blue)

        all_results.sort(key=_best_score, reverse=True)
        save_to_csv(all_results, config["output_file"])
        print(f"Saved {len(all_results)} matches to {config['output_file']}")
        print()

        # Ask if the user wants to copy to clipboard
        copy_answer = inquirer.prompt([
            inquirer.List(
                "copy",
                message="Copy results to clipboard? (paste into Sheets with Cmd+V)",
                choices=["Yes", "No"],
                default="Yes",
            ),
        ])
        if copy_answer and copy_answer["copy"] == "Yes":
            sheets_text = build_sheets_text(all_results)
            if copy_to_clipboard(sheets_text):
                print("Copied to clipboard!")
            else:
                print("ERROR: Failed to copy to clipboard.")
    else:
        print("No matches matched the filters.")


if __name__ == "__main__":
    main()
