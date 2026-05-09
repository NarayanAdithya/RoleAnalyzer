# Role Tracker

A CLI tool that measures how your role has evolved over time by combining Git commit history with Jira time logs.

Built to answer a question a junior engineer asked me: *"Do you even code anymore?"*

Turns out the answer was more interesting than I expected.

## The Story

Three years ago, 100% of my job was writing code. Today, development is 25% of what I do. The rest is security governance, leadership, mentoring, and AI enablement. I didn't plan any of it — I just kept saying yes to the next problem.

I wanted to prove this with data, not vibes. So I built this tool to pull my Git commit history and combine it with my Jira time logs to get the actual breakdown.

The result:

| Category | Percentage |
|---|---|
| Development | 25% |
| Security & Process | 25% |
| Leadership & Mentoring | 40% |
| AI Enablement & Governance | 5% |

This tool lets you do the same analysis for your own career.

## What It Does

**Git Analysis** — scans your local repos, counts commits and lines changed per quarter, shows year-over-year trends. Supports multiple author identities (e.g., separate GitHub and GitLab accounts).

**Jira Time Log Analysis** — reads your Jira time tracking CSV exports, extracts unique tickets, generates a worksheet for you to categorise, then calculates the percentage split across role categories.

**Combined Output** — a single JSON file with both the commit trend and the role split, ready to feed into a visualisation or LinkedIn post.

## Requirements

- Python 3.8+
- Git installed and in PATH
- No external Python dependencies (stdlib only)

## Quick Start

### 1. Prepare your input files

**repos.csv** — your Git repositories and branches:
```csv
path,branch
~/code/project-alpha,main
~/code/project-beta,develop
~/code/project-gamma,
```
Leave the branch column empty to auto-detect.

**authors.csv** — your Git author identities:
```csv
name,email
Your Name,you@work.com
YourUsername,you@personal.com
```
Run `git log --format="%an <%ae>" -5` in any repo if you're unsure what name/email your commits use.

### 2. Setup

```bash
python role_tracker.py setup --repos repos.csv --authors authors.csv --timelog ./jira-exports
```

This will:
- Fetch latest refs from each repo (`git fetch origin`)
- Validate all repo paths and branch names
- Verify your author identities against commit history
- Read all CSV files from your Jira export folder
- Generate `worksheet.csv` with unique tickets sorted by hours

Use `--no-fetch` to skip fetching if your repos are already up to date.

### 3. Categorise

Open `worksheet.csv` and fill in the `category` column for each ticket:

| Category | Use for |
|---|---|
| `dev` | Core development, code, bug fixes, code reviews |
| `security` | BCP, security questionnaires, governance, compliance |
| `ai` | AI enablement, governance, adoption frameworks |
| `leadership` | Mentoring, induction, cross-team initiatives, meetings |

For tickets that span two categories, use a slash: `security/leadership` — hours will be split evenly.

Leave the category empty for tickets you want excluded (holidays, admin, etc.).

### 4. Analyze

```bash
python role_tracker.py analyze --worksheet worksheet.csv
```

This outputs:
- Quarterly commit breakdown with year-over-year trends
- Time-based role split with percentages
- Rounded percentages suitable for sharing
- Everything saved to `role_analysis.json`

### Optional flags

```bash
# Filter Git analysis by date range
python role_tracker.py analyze --from 2023-01-01 --to 2026-04-01

# Export Git data as CSV instead of JSON
python role_tracker.py analyze --format csv
```

## Files

| File | Description |
|---|---|
| `role_tracker.py` | The tool |
| `repos.csv` | Your repo paths and branches (you create this) |
| `authors.csv` | Your Git identities (you create this) |
| `tracker_config.json` | Generated config after setup |
| `worksheet.csv` | Generated ticket list for categorisation |
| `role_analysis.json` | Final output with Git + time data |

## How It Works

### Git Analysis

The tool runs `git log` with `--numstat` on each repo to extract commit counts and lines added/deleted per file. It groups results by quarter (YYYY-QN) and aggregates across all repos. Multiple `--author` flags allow it to match commits from any of your declared identities.

Branch resolution tries three refs in order: the branch name as-is, `origin/<branch>`, then `remotes/origin/<branch>`. This handles repos where the branch exists on the remote but hasn't been checked out locally.

### Time Log Analysis

Jira CSV exports are read and deduplicated by ticket key. Hours are summed across all CSV files (useful when exports are split by month). The worksheet includes a `months_active` column showing which months each ticket appears in, and a `pct_of_total` column to help you prioritise categorisation.

The calculate step reads your category labels, handles split categories, excludes uncategorised tickets, and computes both raw percentages and a version rounded to the nearest 5%.

## Limitations

- Git analysis only covers development activity — it can't categorise commits by type
- Time log analysis requires manual categorisation of tickets
- The tool reads local repos only — it doesn't clone or interact with GitHub/GitLab APIs
- Jira CSV format may vary across instances — the tool handles common column name variations but may need adjustment for your setup

## License

MIT

## Author

Adithya Narayan
- Portfolio: https://narayanadithya.github.io/NarayanAdithya/
- LinkedIn: https://www.linkedin.com/in/adithya-narayan-3747081a3/
