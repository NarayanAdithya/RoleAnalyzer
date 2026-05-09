# CLAUDE.md

## Project Overview

Role Tracker is a Python CLI tool that measures how an engineer's role has evolved over time. It combines two data sources:

1. **Git commit history** — commit counts and lines changed per quarter across multiple local repos
2. **Jira time logs** — CSV exports of time tracking data, categorised by the user into role buckets

The output is a JSON file containing both the quarterly commit trend and the role percentage split, used to generate a LinkedIn post and visual.

## Architecture

Single-file Python script (`role_tracker.py`) with two subcommands:

- `setup` — scans Git repos, reads Jira CSVs, generates a categorisation worksheet
- `analyze` — runs Git analysis, reads categorised worksheet, outputs combined results

No external dependencies. Uses only Python stdlib: `argparse`, `csv`, `json`, `os`, `subprocess`, `sys`, `collections`, `datetime`.

## Key Design Decisions

### Git Branch Resolution
Branches are resolved in order: local → `origin/<branch>` → `remotes/origin/<branch>`. A `git fetch origin` runs during setup to ensure remote-only branches are available. Skip with `--no-fetch`.

### Encoding
All subprocess calls use `encoding="utf-8"` and `errors="replace"` to handle non-ASCII characters in commit metadata on Windows (`cp1252` default causes crashes otherwise).

### Author Matching
Git's `--author` flag does substring matching. Multiple `--author` flags are OR-matched. The tool passes both name and email for each declared identity to maximise matches across repos with inconsistent Git configs.

### Time Log Categorisation
This is the one manual step. The tool generates a worksheet CSV sorted by total hours descending. The user labels each ticket with one of: `dev`, `security`, `ai`, `leadership`. Split categories (`security/leadership`) divide hours evenly. Uncategorised tickets are excluded from percentage calculations.

### Percentage Rounding
Final percentages are rounded to the nearest 5% for use in the LinkedIn post. Raw percentages are also available in the output.

## File Structure

```
role_tracker.py          # The tool (single file, ~500 lines)
repos.csv                # User input: repo paths and branches
authors.csv              # User input: Git author identities
tracker_config.json      # Generated: saved config after setup
worksheet.csv            # Generated: ticket list for categorisation
role_analysis.json       # Generated: final combined output
role-evolution.html      # Visual: before/after chart for LinkedIn
linkedin-post.md         # Content: final post text
README.md                # Documentation
CLAUDE.md                # This file
SPEC.md                  # Full project specification
```

## How to Run

```bash
# Setup
python role_tracker.py setup --repos repos.csv --authors authors.csv --timelog ./jira-exports

# User manually fills in worksheet.csv categories

# Analyze
python role_tracker.py analyze --worksheet worksheet.csv
```

## Common Issues

### Windows path handling
Repo paths with drive letters (e.g., `C:\repos\project:main`) are parsed using `rsplit(":", 1)` to avoid splitting on the drive letter colon.

### Branch not found
If a branch exists on the remote but `git rev-parse --verify` fails, the `git fetch origin` step during setup should fix this. If it still fails, check that the branch name is correct with `git branch -a`.

### Encoding errors on Windows
The `cp1252` encoding crash is handled by forcing `encoding="utf-8"` and `errors="replace"` on all subprocess calls. If you see `�` characters in author names, it means replacement happened but the analysis still completed correctly.

### Jira CSV column names
The tool handles common variations: `Time Spent (h)`, `Time Spent (hours)`, `Hours`, `Time Spent` for the hours column; `Issue Type` and `IssueType`; `Date Started`, `Date`, `Work Date`. Headers are matched case-insensitively. If your Jira instance uses different column names, update the header matching in `read_jira_csvs()`.

## Categories

The four role categories are hardcoded in `VALID_CATEGORIES` and `CATEGORY_LABELS`:

| Key | Label | Description |
|---|---|---|
| `dev` | Development | Core product development, coding, bug fixes |
| `security` | Security & Process | BCP, security questionnaires, governance, compliance |
| `ai` | AI Enablement | AI adoption frameworks, governance, POCs |
| `leadership` | Leadership & Mentoring | Mentoring, induction, cross-team initiatives, meetings |

To add or rename categories, update both `VALID_CATEGORIES` (the set) and `CATEGORY_LABELS` (the display name dict). The analyze command iterates over `CATEGORY_LABELS` keys for display order.

## Extending

### Adding new data sources
The `cmd_analyze` function runs Git and time log analysis sequentially and merges results into one output dict. A new data source would follow the same pattern: parse in setup, include in analyze, merge into output.

### Changing the visual
`role-evolution.html` reads from a hardcoded `DATA` object at the top. Update the percentages there after running analysis. The visual is designed for 1080x1080px screenshots (LinkedIn image post format).

### Adjusting time granularity
Git data is grouped by quarter using `get_quarter()`. To change to monthly, modify this function and `generate_quarter_range()`.

## Testing

No test suite currently. To verify the tool works:

1. Run setup with at least one valid repo and one valid Jira CSV
2. Check that `tracker_config.json` and `worksheet.csv` are generated
3. Add a category to at least one row in `worksheet.csv`
4. Run analyze and verify `role_analysis.json` contains both `git` and `time_split` sections
