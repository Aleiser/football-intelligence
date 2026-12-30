"""Normalize changing FotMob response shapes without inventing missing values."""
from __future__ import annotations
from typing import Any

def _dig(obj: Any, path: tuple[str, ...], default=None):
    cur = obj
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur

def extract_fixtures(payload: dict) -> list[dict]:
    """Flatten common FotMob date-fixture response shapes."""
    roots = []
    if isinstance(payload, list):
        roots = payload
    elif isinstance(payload, dict):
        for key in ("matches", "fixtures", "leagues"):
            value = payload.get(key)
            if isinstance(value, list):
                roots = value
                break
            if isinstance(value, dict):
                for nested_key in ("allMatches", "matches", "fixtures"):
                    nested = value.get(nested_key)
                    if isinstance(nested, list):
                        roots = nested
                        break
                if roots:
                    break

    flattened = []
    for group in roots:
        if not isinstance(group, dict):
            continue
        group_matches = group.get("matches")
        if isinstance(group_matches, list):
            league_name = group.get("name") or group.get("leagueName")
            for match in group_matches:
                if isinstance(match, dict):
                    flattened.append((match, league_name))
        else:
            flattened.append((group, None))

    rows = []
    for m, group_league in flattened:
        home = m.get("home", {}) or {}
        away = m.get("away", {}) or {}
        status = m.get("status", {}) or {}
        if not isinstance(status, dict):
            status = {}
        reason = status.get("reason", {})
        if not isinstance(reason, dict):
            reason = {}
        score = status.get("score", {})
        if not isinstance(score, dict):
            score = {}
        home_team = home.get("name") or m.get("home_team") or m.get("homeTeam")
        away_team = away.get("name") or m.get("away_team") or m.get("awayTeam")
        home_score = score.get("home", home.get("score"))
        away_score = score.get("away", away.get("score"))
        if home_score is None:
            home_score = m.get("home_score")
        if away_score is None:
            away_score = m.get("away_score")
        rows.append({
            "match_id": m.get("id") or m.get("matchId") or m.get("match_id"),
            "league": _dig(m, ("tournament", "name")) or group_league or _dig(m, ("league", "name")),
            "home_team": home_team,
            "away_team": away_team,
            "status": reason.get("short") or status.get("utcTime") or m.get("status") or m.get("time"),
            "finished": status.get("finished", m.get("finished", m.get("statusId") == 6)),
            "home_score": home_score,
            "away_score": away_score,
        })
    return rows

def extract_xg(detail: dict) -> dict:
    """Best-effort scan of statistics labels; returns None when xG isn't present."""
    stats = _dig(detail, ("content", "stats"), {}) or {}
    found = {"home_xg": None, "away_xg": None}
    def walk(node):
        if isinstance(node, dict):
            title = str(node.get("title", node.get("key", ""))).strip().lower()
            if title in {"expected goals", "xg"} or "expected goals" in title or "(xg)" in title:
                vals = node.get("stats") or node.get("values") or []
                if isinstance(vals, list) and len(vals) >= 2:
                    found["home_xg"] = _to_float(vals[0])
                    found["away_xg"] = _to_float(vals[1])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(stats)
    return found


def extract_match_statistics(detail: dict) -> dict[str, Any]:
    """Return source statistics by label, preserving unknown/missing values as null.

    FotMob's nested stat layout varies by competition. This intentionally keeps the
    raw home/away values and labels instead of guessing units or filling gaps.
    """
    stats = _dig(detail, ("content", "stats"), {}) or {}
    results: dict[str, Any] = {}
    def walk(node):
        if isinstance(node, dict):
            title = node.get("title") or node.get("key")
            values = node.get("stats") or node.get("values")
            if title and isinstance(values, list) and len(values) >= 2:
                results[str(title)] = {"home": values[0], "away": values[1]}
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(stats)
    return results


def extract_last_five(detail: dict) -> dict[str, list[dict[str, Any]]]:
    """Extract ESPN's last-five score history for both teams."""
    result: dict[str, list[dict[str, Any]]] = {}
    for block in detail.get("lastFiveGames") or []:
        if not isinstance(block, dict):
            continue
        team = block.get("team") or {}
        team_name = team.get("displayName") or team.get("name")
        team_id = str(team.get("id") or "")
        if not team_name:
            continue
        games: list[dict[str, Any]] = []
        for event in block.get("events") or []:
            if not isinstance(event, dict):
                continue
            home_id = str(event.get("homeTeamId") or "")
            away_id = str(event.get("awayTeamId") or "")
            try:
                home_goals = int(str(event.get("homeTeamScore", "")).strip())
                away_goals = int(str(event.get("awayTeamScore", "")).strip())
            except (TypeError, ValueError):
                continue
            if team_id == home_id:
                goals_for, goals_against = home_goals, away_goals
            elif team_id == away_id:
                goals_for, goals_against = away_goals, home_goals
            else:
                continue
            games.append({
                "date": str(event.get("gameDate") or ""),
                "opponent": (event.get("opponent") or {}).get("displayName"),
                "goals_for": goals_for,
                "goals_against": goals_against,
                "result": event.get("gameResult"),
            })
        games.sort(key=lambda game: game["date"], reverse=True)
        result[team_name] = games[:5]
    return result

def _to_float(value):
    try:
        if isinstance(value, dict):
            value = value.get("value")
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
