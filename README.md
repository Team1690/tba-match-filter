# TBA Match Filter

A Python script that queries [The Blue Alliance](https://www.thebluealliance.com/) API to find and filter FRC 2026 matches based on score thresholds and robot climb conditions. Results are saved to CSV.

## Setup

```bash
cd tba-filter
source venv/bin/activate
```

If the venv doesn't exist yet:

```bash
python3 -m venv venv
source venv/bin/activate
pip install requests
```

## Usage

```bash
source venv/bin/activate
python tba_match_filter.py
```

The script will walk you through each setting interactively:

```
==================================================
  TBA Match Filter — Configuration
==================================================

API key [placeholder]: YOUR_KEY

-- Event Scope --
Query ALL 2026 events? (y/n) [y]: n
Event key (e.g. 2026casj): 2026casj

-- Score Filter --
Enable score filter? (y/n) [y]: y
Score field (totalPoints/totalAutoPoints/totalTeleopPoints) [totalPoints]:
Minimum score [100]: 150
Alliance mode (any/both) [any]: any

-- Climb Filter --
Enable climb filter? (y/n) [y]: y
Climb phase (auto/endgame/both) [both]: both
Min robots that must climb per alliance (1-3) [1]: 2
Alliance mode (any/both) [any]: any

-- Output --
Output CSV filename [filtered_matches.csv]:
```

Press Enter on any prompt to accept the default (shown in brackets).

## CSV Output

Each row contains:

- `match_key`, `event_key`, `match_number`, `comp_level`
- `red_teams`, `blue_teams`
- `red_totalPoints`, `blue_totalPoints`
- `red_totalAutoPoints`, `blue_totalAutoPoints`
- `red_totalTeleopPoints`, `blue_totalTeleopPoints`
- `match_link` (direct link to the match on TBA)
