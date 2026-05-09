#!/usr/bin/env python3
"""
Role Tracker
=============
Measure how your role has evolved over time by combining Git commit
history with Jira time logs.

Usage:
    # Step 1: Setup — scan Git repos and extract Jira time logs
    python role_tracker.py setup --repos repos.csv --authors authors.csv --timelog ./jira-exports

    # Step 2: Open worksheet.csv and fill in the 'category' column for each ticket
    #   Categories: dev, security, ai, leadership
    #   For split tickets: "security/leadership"

    # Step 3: Analyze — combine Git data with categorised time logs
    python role_tracker.py analyze --worksheet worksheet.csv

    # Optional flags:
    python role_tracker.py setup --repos repos.csv --authors authors.csv --timelog ./jira-exports --no-fetch
    python role_tracker.py analyze --worksheet worksheet.csv --from 2023-01-01 --to 2026-04-01 --format csv

Input file formats:

    repos.csv:
        path,branch
        ~/code/project-alpha,main
        ~/code/project-beta,develop

    authors.csv:
        name,email
        Adithya N,adithya@work.com
        AdithyaNarayan,adithya@personal.com

    Jira CSV exports (auto-discovered from --timelog folder):
        Project,Issue Type,Key,Summary,Priority,Date Started,Display Name,Time Spent (h),Work Description

Author: Adithya Narayan
"""

import argparse
import csv
import json
import os
import subprocess
import sys
from collections import defaultdict
from datetime import datetime

CONFIG_FILE = "tracker_config.json"
WORKSHEET_FILE = "worksheet.csv"
OUTPUT_FILE = "role_analysis.json"

VALID_CATEGORIES = {"dev", "security", "ai", "leadership"}
CATEGORY_LABELS = {
    "dev": "Development",
    "security": "Security & Process",
    "ai": "AI Enablement",
    "leadership": "Leadership & Mentoring",
}


# ===========================================================================
# Git helpers
# ===========================================================================

def run_git(repo_path, args):
    """Run a git command in the given repo and return stdout."""
    try:
        result = subprocess.run(
            ["git", "-C", repo_path] + args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if result.returncode != 0:
            print(f"  ⚠ Git error in {repo_path}: {result.stderr.strip()}")
            return None
        return result.stdout
    except FileNotFoundError:
        print("Error: git is not installed or not in PATH.")
        sys.exit(1)
    except subprocess.TimeoutExpired:
        print(f"  ⚠ Git command timed out in {repo_path}")
        return None


def _resolve_branch(repo_path, branch):
    """Check if a branch ref exists. Tries local, origin/, remotes/origin/."""
    candidates = [branch]
    if not branch.startswith("origin/") and not branch.startswith("remotes/origin/"):
        candidates.append(f"origin/{branch}")
        candidates.append(f"remotes/origin/{branch}")

    for candidate in candidates:
        result = subprocess.run(
            ["git", "-C", repo_path, "rev-parse", "--verify", "--quiet", candidate],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        if result.returncode == 0:
            return candidate
    return None


# ===========================================================================
# Repo parsing
# ===========================================================================

def resolve_repo(repo_path, branch, skip_fetch=False):
    """Validate a repo path, fetch origin, and resolve its branch."""
    repo_path = os.path.expanduser(repo_path.strip())
    repo_path = os.path.abspath(repo_path)

    if not os.path.isdir(os.path.join(repo_path, ".git")):
        print(f"  ⚠ Skipping {repo_path} — not a Git repository")
        return None

    if not skip_fetch:
        repo_name = os.path.basename(repo_path)
        print(f"  Fetching origin for {repo_name}...")
        fetch_result = run_git(repo_path, ["fetch", "origin", "--quiet"])
        if fetch_result is None:
            print(f"  ⚠ Fetch failed for {repo_path} — proceeding with local refs only")

    if not branch or branch.strip() == "":
        output = run_git(repo_path, ["symbolic-ref", "refs/remotes/origin/HEAD"])
        if output:
            branch = output.strip().split("/")[-1]
        else:
            branch = "main"
        print(f"  Auto-detected branch '{branch}' for {repo_path}")
    else:
        branch = branch.strip()

    resolved_branch = _resolve_branch(repo_path, branch)
    if resolved_branch is None:
        print(f"  ⚠ Skipping {repo_path} — branch '{branch}' not found locally or on origin")
        return None

    if resolved_branch != branch:
        print(f"  Resolved branch '{branch}' → '{resolved_branch}' for {repo_path}")

    return {"path": repo_path, "branch": resolved_branch}


def parse_repos_from_csv(csv_path, skip_fetch=False):
    """Parse repos from a CSV file with columns: path, branch."""
    repos = []
    csv_path = os.path.expanduser(csv_path)

    if not os.path.exists(csv_path):
        print(f"Error: repos CSV not found: {csv_path}")
        sys.exit(1)

    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or "path" not in [h.strip().lower() for h in reader.fieldnames]:
            print(f"Error: repos CSV must have a 'path' column header.")
            sys.exit(1)

        header_map = {h.strip().lower(): h for h in reader.fieldnames}

        for row_num, row in enumerate(reader, start=2):
            path_key = header_map.get("path", "path")
            branch_key = header_map.get("branch", "branch")
            repo_path = row.get(path_key, "").strip()
            branch = row.get(branch_key, "").strip() if branch_key in row else None

            if not repo_path:
                continue

            result = resolve_repo(repo_path, branch, skip_fetch=skip_fetch)
            if result:
                repos.append(result)

    return repos


# ===========================================================================
# Author parsing
# ===========================================================================

def parse_authors_from_csv(csv_path):
    """Parse authors from a CSV file with columns: name, email."""
    authors = []
    csv_path = os.path.expanduser(csv_path)

    if not os.path.exists(csv_path):
        print(f"Error: authors CSV not found: {csv_path}")
        sys.exit(1)

    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            print(f"Error: authors CSV is empty or has no headers.")
            sys.exit(1)

        header_map = {h.strip().lower(): h for h in reader.fieldnames}
        missing = {"name", "email"} - set(header_map.keys())
        if missing:
            print(f"Error: authors CSV missing required columns: {missing}")
            sys.exit(1)

        for row_num, row in enumerate(reader, start=2):
            name = row.get(header_map["name"], "").strip()
            email = row.get(header_map["email"], "").strip()
            if name and email:
                authors.append({"name": name, "email": email})

    return authors


def discover_authors(repos):
    """Scan all repos and return unique author identities."""
    authors = set()
    for repo in repos:
        output = run_git(repo["path"], ["log", repo["branch"], "--format=%an|||%ae", "--no-merges"])
        if output:
            for line in output.strip().split("\n"):
                if "|||" in line:
                    name, email = line.split("|||", 1)
                    authors.add((name.strip(), email.strip()))
    return sorted(authors, key=lambda x: x[0].lower())


def interactive_author_selection(authors):
    """Let user pick which author identities are theirs."""
    print("\n" + "=" * 60)
    print("DISCOVERED AUTHOR IDENTITIES")
    print("=" * 60 + "\n")

    for i, (name, email) in enumerate(authors, 1):
        print(f"  [{i:3d}] {name} <{email}>")

    print(f"\n  [  0] Done selecting\n")

    selected = []
    while True:
        try:
            choice = input("  Select author # → ").strip()
            if choice == "0":
                break
            idx = int(choice) - 1
            if 0 <= idx < len(authors):
                author = authors[idx]
                if author not in selected:
                    selected.append(author)
                    print(f"  ✓ Added: {author[0]} <{author[1]}>")
                else:
                    print(f"  Already selected.")
            else:
                print(f"  Invalid number. Enter 1-{len(authors)} or 0 to finish.")
        except ValueError:
            print("  Please enter a number.")
        except (EOFError, KeyboardInterrupt):
            print("\n  Aborted.")
            sys.exit(1)

    return [{"name": name, "email": email} for name, email in selected]


# ===========================================================================
# Jira time log parsing
# ===========================================================================

def read_jira_csvs(csv_paths):
    """Read multiple Jira CSV exports and aggregate hours per ticket."""
    tickets = defaultdict(lambda: {
        "summary": "", "project": "", "issue_type": "",
        "total_hours": 0.0, "months_active": set(),
    })

    for csv_path in csv_paths:
        csv_path = os.path.expanduser(csv_path.strip())
        if not os.path.exists(csv_path):
            print(f"  ⚠ File not found: {csv_path}")
            continue

        print(f"  Reading {os.path.basename(csv_path)}...")

        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                continue

            header_map = {h.strip().lower(): h for h in reader.fieldnames}

            # Find columns
            key_col = header_map.get("key")
            summary_col = header_map.get("summary")
            project_col = header_map.get("project")
            type_col = header_map.get("issue type", header_map.get("issuetype"))
            date_col = header_map.get("date started", header_map.get("date", header_map.get("work date")))

            hours_col = None
            for norm, orig in header_map.items():
                if norm in ("time spent (h)", "time spent (hours)", "hours", "time spent"):
                    hours_col = orig
                    break

            if not key_col or not hours_col:
                print(f"  ⚠ Could not find 'Key' and time columns in {csv_path}")
                continue

            for row in reader:
                key = row.get(key_col, "").strip()
                if not key:
                    continue

                try:
                    hours = float(row.get(hours_col, "0").strip())
                except ValueError:
                    hours = 0.0

                tickets[key]["total_hours"] += hours

                if summary_col and not tickets[key]["summary"]:
                    tickets[key]["summary"] = row.get(summary_col, "").strip()
                if project_col and not tickets[key]["project"]:
                    tickets[key]["project"] = row.get(project_col, "").strip()
                if type_col and not tickets[key]["issue_type"]:
                    tickets[key]["issue_type"] = row.get(type_col, "").strip()

                if date_col:
                    date_str = row.get(date_col, "").strip()
                    if date_str and len(date_str) >= 7:
                        tickets[key]["months_active"].add(date_str[:7])

    return tickets


# ===========================================================================
# Git analysis
# ===========================================================================

def get_quarter(date_str):
    """Convert YYYY-MM-DD to YYYY-QN format."""
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    quarter = (dt.month - 1) // 3 + 1
    return f"{dt.year}-Q{quarter}"


def generate_quarter_range(start, end):
    """Generate all quarters between start and end."""
    quarters = []
    year, q = int(start[:4]), int(start[-1])
    end_year, end_q = int(end[:4]), int(end[-1])
    while (year, q) <= (end_year, end_q):
        quarters.append(f"{year}-Q{q}")
        q += 1
        if q > 4:
            q = 1
            year += 1
    return quarters


def analyze_git(repos, author_emails, author_names, date_from=None, date_to=None):
    """Analyze all repos and return quarterly commit/line stats."""
    combined = defaultdict(lambda: {"commits": 0, "lines_added": 0, "lines_deleted": 0})

    for repo in repos:
        repo_name = os.path.basename(repo["path"])
        print(f"  Scanning {repo_name} [{repo['branch']}]...")

        author_args = []
        for email in author_emails:
            author_args.extend(["--author", email])
        for name in author_names:
            author_args.extend(["--author", name])

        date_args = []
        if date_from:
            date_args.extend(["--since", date_from])
        if date_to:
            date_args.extend(["--until", date_to])

        output = run_git(
            repo["path"],
            ["log", repo["branch"], "--no-merges",
             "--format=COMMIT|%H|%ad", "--date=short", "--numstat"]
            + author_args + date_args,
        )

        if not output:
            continue

        current_date = None
        for line in output.strip().split("\n"):
            line = line.strip()
            if not line:
                continue
            if line.startswith("COMMIT|"):
                parts = line.split("|")
                current_date = parts[2] if len(parts) >= 3 else None
                if current_date:
                    q = get_quarter(current_date)
                    combined[q]["commits"] += 1
            elif current_date and "\t" in line:
                parts = line.split("\t")
                if len(parts) >= 3 and parts[0] != "-":
                    q = get_quarter(current_date)
                    combined[q]["lines_added"] += int(parts[0])
                    combined[q]["lines_deleted"] += int(parts[1])

    return combined


# ===========================================================================
# Time log analysis
# ===========================================================================

def analyze_time_logs(worksheet_path):
    """Read categorised worksheet and calculate the time split."""
    category_hours = defaultdict(float)
    uncategorised = []
    total_hours = 0.0

    with open(worksheet_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header_map = {h.strip().lower(): h for h in reader.fieldnames}

        key_col = header_map.get("key", "key")
        hours_col = header_map.get("total_hours", "total_hours")
        cat_col = header_map.get("category", "category")
        summary_col = header_map.get("summary", "summary")

        for row_num, row in enumerate(reader, start=2):
            key = row.get(key_col, "").strip()
            try:
                hours = float(row.get(hours_col, "0").strip())
            except ValueError:
                hours = 0.0

            total_hours += hours
            category = row.get(cat_col, "").strip().lower()

            if not category:
                uncategorised.append((key, row.get(summary_col, ""), hours))
                continue

            cats = [c.strip() for c in category.split("/")]
            split_hours = hours / len(cats)

            for cat in cats:
                if cat not in VALID_CATEGORIES:
                    print(f"  ⚠ Row {row_num} ({key}): unknown category '{cat}'")
                    continue
                category_hours[cat] += split_hours

    return category_hours, uncategorised, total_hours


# ===========================================================================
# Setup command
# ===========================================================================

def cmd_setup(args):
    """Setup: scan Git repos, extract Jira tickets, save config + worksheet."""
    skip_fetch = getattr(args, "no_fetch", False)

    # --- Repos ---
    if not args.repos:
        print("Error: provide repos CSV via --repos.")
        sys.exit(1)

    print(f"\n🔍 Loading repositories from {args.repos}...\n")
    repos = parse_repos_from_csv(args.repos, skip_fetch=skip_fetch)

    if not repos:
        print("No valid repositories found.")
        sys.exit(1)

    print(f"\n  Found {len(repos)} valid repo(s)")

    # --- Authors ---
    if args.authors:
        print(f"\n👤 Loading author identities from {args.authors}...\n")
        author_list = parse_authors_from_csv(args.authors)
        if not author_list:
            print("No valid authors found.")
            sys.exit(1)
        print(f"  Loaded {len(author_list)} author identity(ies)")

        # Verify
        all_discovered = discover_authors(repos)
        declared = {(a["name"], a["email"]) for a in author_list}
        matched = declared & set(all_discovered)
        unmatched = declared - set(all_discovered)
        if matched:
            print(f"  ✓ {len(matched)} found in commit history")
        for name, email in unmatched:
            print(f"  ⚠ No commits found for: {name} <{email}>")
    else:
        print("\n👤 Discovering author identities...\n")
        all_discovered = discover_authors(repos)
        if not all_discovered:
            print("No commits found.")
            sys.exit(1)
        author_list = interactive_author_selection(all_discovered)
        if not author_list:
            print("No authors selected.")
            sys.exit(1)

    # --- Jira time logs ---
    timelog_data = None
    if args.timelog:
        timelog_folder = os.path.expanduser(args.timelog)
        if not os.path.isdir(timelog_folder):
            print(f"\n⚠ Time log folder not found: {timelog_folder}")
        else:
            csv_files = sorted([
                os.path.join(timelog_folder, f)
                for f in os.listdir(timelog_folder)
                if f.lower().endswith(".csv")
            ])

            if csv_files:
                print(f"\n📋 Reading {len(csv_files)} Jira CSV file(s)...\n")
                tickets = read_jira_csvs(csv_files)

                if tickets:
                    sorted_tickets = sorted(
                        tickets.items(),
                        key=lambda x: x[1]["total_hours"],
                        reverse=True,
                    )
                    total_hours = sum(t["total_hours"] for _, t in sorted_tickets)
                    all_months = set()
                    for _, data in sorted_tickets:
                        all_months.update(data["months_active"])
                    date_range = f"{min(all_months)} → {max(all_months)}" if all_months else "unknown"

                    # Write worksheet
                    with open(WORKSHEET_FILE, "w", newline="", encoding="utf-8") as f:
                        writer = csv.writer(f)
                        writer.writerow(["key", "summary", "project", "issue_type",
                                         "total_hours", "pct_of_total", "months_active", "category"])
                        for key, data in sorted_tickets:
                            pct = (data["total_hours"] / total_hours * 100) if total_hours > 0 else 0
                            months = ", ".join(sorted(data["months_active"]))
                            writer.writerow([
                                key, data["summary"], data["project"], data["issue_type"],
                                round(data["total_hours"], 1), f"{pct:.1f}%", months, "",
                            ])

                    print(f"\n✅ Worksheet saved to {WORKSHEET_FILE}")
                    print(f"   {len(sorted_tickets)} unique tickets, {total_hours:.1f} total hours")
                    print(f"   Period: {date_range}")

                    # Print preview
                    print(f"\n  {'Key':<16} {'Hours':>7} {'%':>6}  Summary")
                    print(f"  {'─' * 16} {'─' * 7} {'─' * 6}  {'─' * 35}")
                    for key, data in sorted_tickets:
                        pct = (data["total_hours"] / total_hours * 100) if total_hours > 0 else 0
                        summary = data["summary"][:35] + "..." if len(data["summary"]) > 35 else data["summary"]
                        print(f"  {key:<16} {data['total_hours']:>7.1f} {pct:>5.1f}%  {summary}")

                    timelog_data = {"ticket_count": len(sorted_tickets), "total_hours": total_hours}
            else:
                print(f"\n⚠ No CSV files found in {timelog_folder}")

    # --- Save config ---
    config = {
        "repos": repos,
        "authors": author_list,
        "timelog_folder": args.timelog if args.timelog else None,
        "created_at": datetime.now().isoformat(),
    }

    with open(CONFIG_FILE, "w") as f:
        json.dump(config, f, indent=2)

    print(f"\n✅ Config saved to {CONFIG_FILE}")
    print(f"   {len(repos)} repo(s), {len(author_list)} author identity(ies)")

    if timelog_data:
        print(f"\nNext steps:")
        print(f"  1. Open {WORKSHEET_FILE} and fill in the 'category' column")
        print(f"     Categories: dev, security, ai, leadership")
        print(f"     For split tickets: security/leadership")
        print(f"  2. Run: python role_tracker.py analyze --worksheet {WORKSHEET_FILE}")
    else:
        print(f"\nNext step: python role_tracker.py analyze")


# ===========================================================================
# Analyze command
# ===========================================================================

def cmd_analyze(args):
    """Analyze: combine Git data with categorised time logs."""
    if not os.path.exists(CONFIG_FILE):
        print(f"Error: {CONFIG_FILE} not found. Run setup first.")
        sys.exit(1)

    with open(CONFIG_FILE) as f:
        config = json.load(f)

    repos = config["repos"]
    authors = config["authors"]
    author_emails = [a["email"] for a in authors]
    author_names = [a["name"] for a in authors]

    # ── Git analysis ──
    print(f"\n📊 Analyzing {len(repos)} repo(s) for {len(authors)} author identity(ies)...\n")

    combined = analyze_git(repos, author_emails, author_names, args.date_from, args.date_to)

    git_results = []
    if combined:
        all_quarters = sorted(combined.keys())
        full_range = generate_quarter_range(all_quarters[0], all_quarters[-1])

        for q in full_range:
            stats = combined.get(q, {"commits": 0, "lines_added": 0, "lines_deleted": 0})
            total_lines = stats["lines_added"] + stats["lines_deleted"]
            git_results.append({
                "quarter": q,
                "commits": stats["commits"],
                "lines_added": stats["lines_added"],
                "lines_deleted": stats["lines_deleted"],
                "lines_changed": total_lines,
                "lines_net": stats["lines_added"] - stats["lines_deleted"],
            })

    # Print Git summary
    if git_results:
        print("\n  " + "=" * 60)
        print("  GIT COMMIT HISTORY")
        print("  " + "=" * 60)

        total_commits = sum(r["commits"] for r in git_results)
        total_lines = sum(r["lines_changed"] for r in git_results)
        print(f"\n  Period:         {git_results[0]['quarter']} → {git_results[-1]['quarter']}")
        print(f"  Total commits:  {total_commits:,}")
        print(f"  Total lines Δ:  {total_lines:,}")

        print(f"\n  {'Quarter':<10} {'Commits':>8} {'Added':>10} {'Deleted':>10} {'Changed':>10}")
        print(f"  {'─' * 10} {'─' * 8} {'─' * 10} {'─' * 10} {'─' * 10}")
        for r in git_results:
            print(f"  {r['quarter']:<10} {r['commits']:>8,} {r['lines_added']:>10,} "
                  f"{r['lines_deleted']:>10,} {r['lines_changed']:>10,}")

        # Year-over-year
        yearly = defaultdict(lambda: {"commits": 0, "lines_changed": 0})
        for r in git_results:
            year = r["quarter"][:4]
            yearly[year]["commits"] += r["commits"]
            yearly[year]["lines_changed"] += r["lines_changed"]

        if len(yearly) > 1:
            print(f"\n  Year-over-year:\n")
            print(f"  {'Year':<8} {'Commits':>8} {'Lines Δ':>10} {'vs Prev':>10}")
            print(f"  {'─' * 8} {'─' * 8} {'─' * 10} {'─' * 10}")
            prev_commits = None
            for year in sorted(yearly.keys()):
                y = yearly[year]
                if prev_commits and prev_commits > 0:
                    change = ((y["commits"] - prev_commits) / prev_commits) * 100
                    change_str = f"{change:+.0f}%"
                else:
                    change_str = "—"
                print(f"  {year:<8} {y['commits']:>8,} {y['lines_changed']:>10,} {change_str:>10}")
                prev_commits = y["commits"]

    # ── Time log analysis ──
    time_split = None
    worksheet = args.worksheet or WORKSHEET_FILE

    if os.path.exists(worksheet):
        print(f"\n\n  " + "=" * 60)
        print("  TIME LOG ANALYSIS")
        print("  " + "=" * 60)

        category_hours, uncategorised, total_hours = analyze_time_logs(worksheet)

        if uncategorised:
            uncategorised_hours = sum(h for _, _, h in uncategorised)
            print(f"\n  ⚠ {len(uncategorised)} uncategorised ticket(s) ({uncategorised_hours:.1f}h excluded)")

        categorised_total = sum(category_hours.values())

        if categorised_total > 0:
            time_split = {}
            print(f"\n  Based on {categorised_total:.1f} categorised hours:\n")

            for cat in ["dev", "security", "ai", "leadership"]:
                hours = category_hours.get(cat, 0)
                pct = (hours / categorised_total * 100) if categorised_total > 0 else 0
                bar = "█" * int(pct / 2)
                print(f"  {CATEGORY_LABELS[cat]:<25} {hours:>7.1f}h  {pct:>5.1f}%  {bar}")
                time_split[cat] = {"hours": round(hours, 1), "percentage": round(pct, 1)}

            print(f"\n  {'Total':<25} {categorised_total:>7.1f}h  100.0%")
    else:
        print(f"\n  No worksheet found at {worksheet} — skipping time log analysis.")
        print(f"  To include time data, run setup with --timelog and categorise the worksheet.")

    # ── Combined output ──
    output = {
        "generated_at": datetime.now().isoformat(),
        "git": {
            "repos_analyzed": len(repos),
            "author_identities": authors,
            "quarters": git_results,
            "summary": {
                "total_commits": sum(r["commits"] for r in git_results),
                "total_lines_changed": sum(r["lines_changed"] for r in git_results),
                "first_quarter": git_results[0]["quarter"] if git_results else None,
                "last_quarter": git_results[-1]["quarter"] if git_results else None,
            },
        } if git_results else None,
        "time_split": {
            "total_categorised_hours": round(sum(v["hours"] for v in time_split.values()), 1),
            "split": time_split,
            "rounded_for_post": {
                cat: f"{round(data['percentage'] / 5) * 5}%"
                for cat, data in time_split.items()
            },
        } if time_split else None,
    }

    # Save
    output_file = OUTPUT_FILE
    if args.format == "csv":
        output_file = OUTPUT_FILE.replace(".json", "_git.csv")
        if git_results:
            with open(output_file, "w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=[
                    "quarter", "commits", "lines_added", "lines_deleted", "lines_changed", "lines_net",
                ])
                writer.writeheader()
                writer.writerows(git_results)
    else:
        with open(output_file, "w") as f:
            json.dump(output, f, indent=2)

    print(f"\n\n✅ Results saved to {output_file}")

    # ── Final summary ──
    if time_split:
        print("\n  " + "=" * 60)
        print("  FINAL ROLE SPLIT (rounded for LinkedIn)")
        print("  " + "=" * 60 + "\n")
        for cat in ["dev", "security", "ai", "leadership"]:
            label = CATEGORY_LABELS[cat]
            rounded = output["time_split"]["rounded_for_post"][cat]
            print(f"  {label:<25} {rounded}")

    print()


# ===========================================================================
# CLI
# ===========================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Role Tracker — measure how your role has evolved using Git + Jira data.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Setup with Git repos, authors, and Jira time logs
  python role_tracker.py setup --repos repos.csv --authors authors.csv --timelog ./jira-exports

  # Setup without fetching (faster, uses local refs only)
  python role_tracker.py setup --repos repos.csv --authors authors.csv --timelog ./jira-exports --no-fetch

  # Analyze after categorising the worksheet
  python role_tracker.py analyze --worksheet worksheet.csv

  # Analyze with date range filter (Git only)
  python role_tracker.py analyze --from 2023-01-01 --to 2026-04-01

  # Export Git data as CSV
  python role_tracker.py analyze --format csv
        """,
    )

    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # Setup
    setup_parser = subparsers.add_parser("setup", help="Scan Git repos and extract Jira time logs")
    setup_parser.add_argument("--repos", metavar="REPOS_CSV", help="CSV with repo paths and branches")
    setup_parser.add_argument("--authors", metavar="AUTHORS_CSV", help="CSV with author identities")
    setup_parser.add_argument("--timelog", metavar="FOLDER", help="Folder containing Jira CSV exports")
    setup_parser.add_argument("--no-fetch", dest="no_fetch", action="store_true", default=False,
                              help="Skip git fetch origin")

    # Analyze
    analyze_parser = subparsers.add_parser("analyze", help="Run combined Git + time log analysis")
    analyze_parser.add_argument("--worksheet", metavar="CSV_FILE", default=WORKSHEET_FILE,
                                help=f"Categorised worksheet (default: {WORKSHEET_FILE})")
    analyze_parser.add_argument("--from", dest="date_from", metavar="YYYY-MM-DD", help="Start date (Git)")
    analyze_parser.add_argument("--to", dest="date_to", metavar="YYYY-MM-DD", help="End date (Git)")
    analyze_parser.add_argument("--format", choices=["json", "csv"], default="json", help="Output format")

    args = parser.parse_args()

    if args.command == "setup":
        cmd_setup(args)
    elif args.command == "analyze":
        cmd_analyze(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()