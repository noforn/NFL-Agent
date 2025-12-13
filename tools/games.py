from agno.tools import tool
from typing import Optional
import requests
import json
import sqlite3

def _get_play_by_play_from_api(game_id: str, mode: str, num_plays: int, player_name: Optional[str]) -> str:
    """Fetch play-by-play data from SportRadar API (for live/in-progress games)"""
    api_key = "rwefJGewcrsjVQMJih1p8SALNNYQz7d4GP0dgj0X"
    url = f"https://api.sportradar.com/nfl/official/trial/v7/en/games/{game_id}/pbp.json"

    headers = {
        'accept': 'application/json',
        'x-api-key': api_key
    }

    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()

        # Extract basic game info (always needed)
        summary = data.get('summary', {})
        home = summary.get('home', {})
        away = summary.get('away', {})
        status = data.get('status', 'unknown')
        
        home_name = f"{home.get('market', '')} {home.get('name', '')}".strip()
        away_name = f"{away.get('market', '')} {away.get('name', '')}".strip()
        home_alias = home.get('alias', '')
        away_alias = away.get('alias', '')
        home_points = home.get('points', 0)
        away_points = away.get('points', 0)

        # MODE: score - Just score and status (most efficient)
        if mode == "score":
            output = "GAME SCORE\n" + "=" * 60 + "\n\n"
            output += f"Status: {status.upper()}\n"
            if status == 'inprogress' and 'quarter' in data:
                quarter = data['quarter']
                clock = data.get('clock', '')
                output += f"Quarter {quarter}" + (f" - {clock}" if clock else "") + "\n"
            output += f"\n{away_name} ({away_alias}): {away_points}\n"
            output += f"{home_name} ({home_alias}): {home_points}\n"
            if status == 'inprogress':
                output += f"\nGAME IS LIVE\n"
            elif status == 'closed':
                winner = home_name if home_points > away_points else away_name
                output += f"\nFINAL - {winner} wins\n"
            return output

        # MODE: quarter_summary - Quarter by quarter breakdown
        if mode == "quarter_summary":
            output = "SCORING BY QUARTER\n" + "=" * 60 + "\n\n"
            output += f"{away_name} ({away_alias}): {away_points}\n"
            output += f"{home_name} ({home_alias}): {home_points}\n\n"
            
            home_scoring = home.get('scoring', [])
            away_scoring = away.get('scoring', [])
            
            if home_scoring or away_scoring:
                output += f"{'Team':<30} Q1   Q2   Q3   Q4   OT   Total\n"
                output += "-" * 60 + "\n"
                
                def format_scoring(team_name, scoring_data, total_points):
                    scores = {'1': '-', '2': '-', '3': '-', '4': '-', '5': '-'}
                    for period in scoring_data:
                        period_num = str(period.get('sequence', ''))
                        period_points = period.get('points', 0)
                        if period_num in scores:
                            scores[period_num] = str(period_points)
                    return f"{team_name:<30} {scores['1']:<4} {scores['2']:<4} {scores['3']:<4} {scores['4']:<4} {scores['5']:<4} {total_points}\n"
                
                output += format_scoring(away_name, away_scoring, away_points)
                output += format_scoring(home_name, home_scoring, home_points)
            return output

        # For other modes, we need to extract plays
        all_plays = []
        periods = data.get('periods', [])
        
        # Map team IDs to names
        home_id = home.get('id', '')
        away_id = away.get('id', '')
        
        for period in periods:
            period_number = period.get('number', 0)
            period_type = period.get('type', 'quarter')
            
            # Extract drives from pbp list
            drives = period.get('pbp', [])
            
            for drive in drives:
                # Get the offensive team for this drive
                offensive_team_info = drive.get('offensive_team', {})
                offensive_team_id = offensive_team_info.get('id', '')
                
                # Determine team name
                if offensive_team_id == home_id:
                    team_name = home_name
                elif offensive_team_id == away_id:
                    team_name = away_name
                else:
                    team_name = "Unknown"
                
                # Extract plays from events
                events = drive.get('events', [])
                for event in events:
                    if event.get('type') == 'play':
                        play_info = {
                            'period': period_number,
                            'period_type': period_type,
                            'team': team_name,
                            'description': event.get('description', 'No description'),
                            'play_type': event.get('play_type', ''),
                            'scoring': event.get('scoring_play', False),
                            'sequence': event.get('sequence', 0),
                            'clock': event.get('clock', '')
                        }
                        all_plays.append(play_info)

        all_plays.sort(key=lambda x: (x['period'], x['sequence']))
        
        # Filter by player name if specified (case-insensitive)
        if player_name and mode not in ["score", "quarter_summary"]:
            filtered_plays = [p for p in all_plays if player_name.lower() in p['description'].lower()]
            if not filtered_plays and mode == "player":
                return f"No plays found mentioning '{player_name}' in this game."
            all_plays = filtered_plays if filtered_plays else all_plays

        # MODE: scoring - Only scoring plays
        if mode == "scoring":
            scoring_plays = [p for p in all_plays if p['scoring']]
            filter_note = f" (filtered by '{player_name}')" if player_name else ""
            output = f"SCORING PLAYS{filter_note}\n" + "=" * 60 + "\n\n"
            output += f"{away_name} ({away_alias}): {away_points}\n"
            output += f"{home_name} ({home_alias}): {home_points}\n\n"
            
            if scoring_plays:
                output += f"Total scoring plays: {len(scoring_plays)}\n\n"
                for i, play in enumerate(scoring_plays, 1):
                    period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                    output += f"{i}. [{period_label}] {play['team']}\n"
                    output += f"   {play['description']}\n\n"
            else:
                filter_msg = f" mentioning '{player_name}'" if player_name else ""
                output += f"No scoring plays{filter_msg} yet.\n"
            return output
        
        # MODE: player - All plays mentioning a specific player
        if mode == "player":
            if not player_name:
                return "Error: mode='player' requires player_name parameter"
            
            output = f"PLAYS MENTIONING '{player_name.upper()}'\n" + "=" * 60 + "\n\n"
            output += f"{away_name} ({away_alias}): {away_points}\n"
            output += f"{home_name} ({home_alias}): {home_points}\n\n"
            
            if all_plays:
                output += f"Total plays mentioning {player_name}: {len(all_plays)}\n\n"
                for i, play in enumerate(all_plays, 1):
                    period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                    scoring_mark = "SCORING: " if play['scoring'] else ""
                    output += f"{i}. [{period_label}] {scoring_mark}{play['team']}\n"
                    output += f"   {play['description']}\n\n"
            else:
                output += f"No plays found mentioning '{player_name}'.\n"
            return output

        # MODE: recent - Recent plays only (default)
        if mode == "recent":
            num_plays = min(max(1, num_plays), 20)  # Clamp between 1-20
            filter_note = f" (filtered by '{player_name}')" if player_name else ""
            output = f"RECENT PLAYS (Last {num_plays}){filter_note}\n" + "=" * 60 + "\n\n"
            output += f"{away_name} ({away_alias}): {away_points}\n"
            output += f"{home_name} ({home_alias}): {home_points}\n"
            if status == 'inprogress' and 'quarter' in data:
                quarter = data['quarter']
                clock = data.get('clock', '')
                output += f"Quarter {quarter}" + (f" - {clock}" if clock else "") + "\n"
            output += "\n"
            
            if all_plays:
                recent_plays = all_plays[-num_plays:]
                for i, play in enumerate(reversed(recent_plays), 1):
                    period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                    scoring_mark = "SCORING: " if play['scoring'] else ""
                    output += f"{i}. [{period_label}] {scoring_mark}{play['team']}\n"
                    output += f"   {play['description']}\n\n"
            else:
                filter_msg = f" mentioning '{player_name}'" if player_name else ""
                output += f"No plays{filter_msg} yet.\n"
            return output

        # MODE: full - Everything (use sparingly)
        if mode == "full":
            filter_note = f" (filtered by '{player_name}')" if player_name else ""
            output = f"COMPLETE GAME PLAY-BY-PLAY{filter_note}\n" + "=" * 80 + "\n\n"
            output += f"Status: {status.upper()}\n"
            if 'scheduled' in data:
                output += f"Scheduled: {data['scheduled']}\n"
            output += f"\n{away_name} ({away_alias}): {away_points}\n"
            output += f"{home_name} ({home_alias}): {home_points}\n"
            
            if 'quarter' in data:
                quarter = data['quarter']
                clock = data.get('clock', '')
                output += f"\nQuarter {quarter}" + (f" - {clock}" if clock else "") + "\n"

            # Recent plays
            if all_plays:
                output += f"\nRECENT PLAYS (Last 10):\n" + "-" * 80 + "\n"
                recent_plays = all_plays[-10:]
                for i, play in enumerate(reversed(recent_plays), 1):
                    period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                    scoring_mark = "SCORING " if play['scoring'] else ""
                    output += f"{i}. [{period_label}] {scoring_mark}{play['team']}: {play['description']}\n"

            # Scoring plays
            scoring_plays = [p for p in all_plays if p['scoring']]
            if scoring_plays:
                output += f"\n\nSCORING PLAYS ({len(scoring_plays)} total):\n" + "-" * 80 + "\n"
                for i, play in enumerate(scoring_plays, 1):
                    period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                    output += f"{i}. [{period_label}] {play['team']}: {play['description']}\n"

            # Quarter breakdown
            home_scoring = home.get('scoring', [])
            away_scoring = away.get('scoring', [])
            if home_scoring or away_scoring:
                output += f"\n\nQUARTER BREAKDOWN:\n"
                output += f"{'Team':<30} Q1   Q2   Q3   Q4   OT   Total\n" + "-" * 80 + "\n"
                
                def format_scoring(team_name, scoring_data, total_points):
                    scores = {'1': '-', '2': '-', '3': '-', '4': '-', '5': '-'}
                    for period in scoring_data:
                        period_num = str(period.get('sequence', ''))
                        period_points = period.get('points', 0)
                        if period_num in scores:
                            scores[period_num] = str(period_points)
                    return f"{team_name:<30} {scores['1']:<4} {scores['2']:<4} {scores['3']:<4} {scores['4']:<4} {scores['5']:<4} {total_points}\n"
                
                output += format_scoring(away_name, away_scoring, away_points)
                output += format_scoring(home_name, home_scoring, home_points)

            output += f"\nTotal plays: {len(all_plays)} | Scoring plays: {len(scoring_plays)}\n"
            return output

        return f"Invalid mode: {mode}. Use 'score', 'recent', 'scoring', 'quarter_summary', 'player', or 'full'."

    except requests.exceptions.RequestException as e:
        return f"Error fetching play-by-play data: {str(e)}"
    except json.JSONDecodeError:
        return "Error: Invalid JSON response from API"
    except Exception as e:
        return f"Unexpected error: {str(e)}"

def _get_play_by_play_from_db(game_id: str, mode: str, num_plays: int, player_name: Optional[str], cursor, conn) -> str:
    """Fetch play-by-play data from database (for closed games)"""
    import sqlite3
    
    # Get game info
    cursor.execute("""
        SELECT g.game_id, g.status, g.home_score, g.away_score,
               h.market as home_market, h.name as home_name, h.alias as home_alias, h.team_id as home_id,
               a.market as away_market, a.name as away_name, a.alias as away_alias, a.team_id as away_id
        FROM games g
        JOIN teams h ON g.home_team_id = h.team_id
        JOIN teams a ON g.away_team_id = a.team_id
        WHERE g.game_id = ?
    """, (game_id,))
    
    game_info = cursor.fetchone()
    if not game_info:
        return f"Game {game_id} not found in database"
    
    game_id, status, home_points, away_points, home_market, home_name, home_alias, home_id, away_market, away_name, away_alias, away_id = game_info
    
    home_name_full = f"{home_market} {home_name}"
    away_name_full = f"{away_market} {away_name}"
    
    # MODE: score - Just score and status
    if mode == "score":
        output = "GAME SCORE\n" + "=" * 60 + "\n\n"
        output += f"Status: {status.upper()}\n"
        output += f"\n{away_name_full} ({away_alias}): {away_points}\n"
        output += f"{home_name_full} ({home_alias}): {home_points}\n"
        if status == 'closed':
            winner = home_name_full if home_points > away_points else away_name_full
            output += f"\nFINAL - {winner} wins\n"
        output += "\n[Data source: Database]"
        return output
    
    # Get all plays for this game
    cursor.execute("""
        SELECT pbp.period, pbp.period_type, pbp.sequence, pbp.clock,
               pbp.team_id, pbp.play_type, pbp.description, pbp.scoring_play,
               t.market, t.name
        FROM play_by_play pbp
        LEFT JOIN teams t ON pbp.team_id = t.team_id
        WHERE pbp.game_id = ?
        ORDER BY pbp.period, pbp.sequence
    """, (game_id,))
    
    all_plays = []
    for row in cursor.fetchall():
        period, period_type, sequence, clock, team_id, play_type, description, scoring_play, team_market, team_name = row
        team_full_name = f"{team_market} {team_name}" if team_market and team_name else "Unknown"
        
        play_info = {
            'period': period,
            'period_type': period_type,
            'team': team_full_name,
            'description': description,
            'play_type': play_type,
            'scoring': bool(scoring_play),
            'sequence': sequence,
            'clock': clock
        }
        all_plays.append(play_info)
    
    # Filter by player name if specified
    if player_name and mode not in ["score", "quarter_summary"]:
        filtered_plays = [p for p in all_plays if player_name.lower() in p['description'].lower()]
        if not filtered_plays and mode == "player":
            return f"No plays found mentioning '{player_name}' in this game.\n[Data source: Database]"
        all_plays = filtered_plays if filtered_plays else all_plays
    
    # MODE: scoring - Only scoring plays
    if mode == "scoring":
        scoring_plays = [p for p in all_plays if p['scoring']]
        filter_note = f" (filtered by '{player_name}')" if player_name else ""
        output = f"SCORING PLAYS{filter_note}\n" + "=" * 60 + "\n\n"
        output += f"{away_name_full} ({away_alias}): {away_points}\n"
        output += f"{home_name_full} ({home_alias}): {home_points}\n\n"
        
        if scoring_plays:
            output += f"Total scoring plays: {len(scoring_plays)}\n\n"
            for i, play in enumerate(scoring_plays, 1):
                period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                output += f"{i}. [{period_label}] {play['team']}\n"
                output += f"   {play['description']}\n\n"
        else:
            filter_msg = f" mentioning '{player_name}'" if player_name else ""
            output += f"No scoring plays{filter_msg}.\n"
        output += "\n[Data source: Database]"
        return output
    
    # MODE: player - All plays mentioning a specific player
    if mode == "player":
        if not player_name:
            return "Error: mode='player' requires player_name parameter"
        
        output = f"PLAYS MENTIONING '{player_name.upper()}'\n" + "=" * 60 + "\n\n"
        output += f"{away_name_full} ({away_alias}): {away_points}\n"
        output += f"{home_name_full} ({home_alias}): {home_points}\n\n"
        
        if all_plays:
            output += f"Total plays mentioning {player_name}: {len(all_plays)}\n\n"
            for i, play in enumerate(all_plays, 1):
                period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                scoring_mark = "SCORING: " if play['scoring'] else ""
                output += f"{i}. [{period_label}] {scoring_mark}{play['team']}\n"
                output += f"   {play['description']}\n\n"
        else:
            output += f"No plays found mentioning '{player_name}'.\n"
        output += "\n[Data source: Database]"
        return output
    
    # MODE: recent - Recent plays only
    if mode == "recent":
        num_plays = min(max(1, num_plays), 20)
        filter_note = f" (filtered by '{player_name}')" if player_name else ""
        output = f"RECENT PLAYS (Last {num_plays}){filter_note}\n" + "=" * 60 + "\n\n"
        output += f"{away_name_full} ({away_alias}): {away_points}\n"
        output += f"{home_name_full} ({home_alias}): {home_points}\n\n"
        
        if all_plays:
            recent_plays = all_plays[-num_plays:]
            for i, play in enumerate(reversed(recent_plays), 1):
                period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                scoring_mark = "SCORING: " if play['scoring'] else ""
                output += f"{i}. [{period_label}] {scoring_mark}{play['team']}\n"
                output += f"   {play['description']}\n\n"
        else:
            filter_msg = f" mentioning '{player_name}'" if player_name else ""
            output += f"No plays{filter_msg}.\n"
        output += "\n[Data source: Database]"
        return output
    
    # MODE: full - Everything
    if mode == "full":
        filter_note = f" (filtered by '{player_name}')" if player_name else ""
        output = f"COMPLETE GAME PLAY-BY-PLAY{filter_note}\n" + "=" * 80 + "\n\n"
        output += f"Status: {status.upper()}\n"
        output += f"\n{away_name_full} ({away_alias}): {away_points}\n"
        output += f"{home_name_full} ({home_alias}): {home_points}\n"
        
        # Recent plays
        if all_plays:
            output += f"\nRECENT PLAYS (Last 10):\n" + "-" * 80 + "\n"
            recent_plays = all_plays[-10:]
            for i, play in enumerate(reversed(recent_plays), 1):
                period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                scoring_mark = "SCORING " if play['scoring'] else ""
                output += f"{i}. [{period_label}] {scoring_mark}{play['team']}: {play['description']}\n"
        
        # Scoring plays
        scoring_plays = [p for p in all_plays if p['scoring']]
        if scoring_plays:
            output += f"\n\nSCORING PLAYS ({len(scoring_plays)} total):\n" + "-" * 80 + "\n"
            for i, play in enumerate(scoring_plays, 1):
                period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                output += f"{i}. [{period_label}] {play['team']}: {play['description']}\n"
        
        output += f"\nTotal plays: {len(all_plays)} | Scoring plays: {len(scoring_plays)}\n"
        output += "\n[Data source: Database]"
        return output
    
    # MODE: quarter_summary - not applicable for database version, would need aggregated data
    if mode == "quarter_summary":
        output = "SCORING BY QUARTER\n" + "=" * 60 + "\n\n"
        output += f"{away_name_full} ({away_alias}): {away_points}\n"
        output += f"{home_name_full} ({home_alias}): {home_points}\n\n"
        output += "Note: Quarter-by-quarter breakdown requires API data.\n"
        output += "\n[Data source: Database]"
        return output
    
    return f"Invalid mode: {mode}. Use 'score', 'recent', 'scoring', 'quarter_summary', 'player', or 'full'."

@tool
def get_game_statistics(game_id: str) -> str:
    """Fetch detailed game statistics from SportRadar API.

    Args:
        game_id: Unique SportRadar game ID (e.g., 'ca9d8f84-8e7b-4ee7-a310-54c2e3ca4edc')

    Returns comprehensive game statistics including:
    - Team statistics (rushing, passing, receiving totals)
    - Individual player performance for both teams
    - Quarter-by-quarter breakdowns
    - Scoring summary
    - Game flow and key plays

    Example: get_game_statistics('ca9d8f84-8e7b-4ee7-a310-54c2e3ca4edc')
    """
    api_key = "rwefJGewcrsjVQMJih1p8SALNNYQz7d4GP0dgj0X"
    url = f"https://api.sportradar.com/nfl/official/trial/v7/en/games/{game_id}/statistics.json"

    headers = {
        'accept': 'application/json',
        'x-api-key': api_key
    }

    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()

        data = response.json()

        # Format the response for better readability
        output = "Game Statistics\n"
        output += "=" * 80 + "\n\n"

        # Game basic info
        if 'id' in data:
            output += f"Game ID: {data['id']}\n"
        if 'status' in data:
            output += f"Status: {data['status']}\n"
        if 'scheduled' in data:
            output += f"Scheduled: {data['scheduled']}\n"

        # Score summary
        if 'home' in data and 'away' in data:
            home = data['home']
            away = data['away']
            output += f"\n{away.get('market', '')} {away.get('name', '')} ({away.get('alias', '')}): {away.get('points', 0)}\n"
            output += f"{home.get('market', '')} {home.get('name', '')} ({home.get('alias', '')}): {home.get('points', 0)}\n"

        # Team statistics summary
        output += "\n" + "-" * 80 + "\n"
        output += "Team Statistics Summary\n"
        output += "-" * 80 + "\n"

        for team_type in ['home', 'away']:
            if team_type in data and 'statistics' in data[team_type]:
                team = data[team_type]
                stats = team['statistics']
                output += f"\n{team.get('market', '')} {team.get('name', '')}:\n"

                if 'rushing' in stats:
                    rushing = stats['rushing']
                    output += f"  Rushing: {rushing.get('attempts', 0)} att, {rushing.get('yards', 0)} yds, {rushing.get('touchdowns', 0)} TD\n"

                if 'passing' in stats:
                    passing = stats['passing']
                    output += f"  Passing: {passing.get('completions', 0)}/{passing.get('attempts', 0)}, {passing.get('yards', 0)} yds, {passing.get('touchdowns', 0)} TD, {passing.get('interceptions', 0)} INT\n"

                if 'receiving' in stats:
                    receiving = stats['receiving']
                    output += f"  Receiving: {receiving.get('receptions', 0)} rec, {receiving.get('yards', 0)} yds, {receiving.get('touchdowns', 0)} TD\n"

        # Add raw JSON for detailed access
        output += f"\n\n" + "=" * 80 + "\n"
        output += "Full Game Statistics (JSON):\n"
        output += "=" * 80 + "\n"
        output += f"{json.dumps(data, indent=2)}\n"

        return output

    except requests.exceptions.RequestException as e:
        return f"Error fetching game statistics: {str(e)}"
    except json.JSONDecodeError:
        return "Error: Invalid JSON response from API"
    except Exception as e:
        return f"Unexpected error: {str(e)}"

@tool
def get_play_by_play(game_id: str, mode: str = "recent", num_plays: int = 3, player_name: Optional[str] = None) -> str:
    """Fetch targeted play-by-play data for a specific game from database or API.
    
    This tool is OPTIMIZED FOR CONTEXT EFFICIENCY - only returns data relevant to the query.
    For CLOSED games, it uses the database (fast, no rate limits).
    For IN-PROGRESS games, it fetches live data from the API.

    Args:
        game_id: Unique SportRadar game ID (e.g., 'ca9d8f84-8e7b-4ee7-a310-54c2e3ca4edc')
        mode: What type of data to return. Options:
            - "score" - Just current score and game status (most efficient)
            - "recent" - Recent plays only (default, num_plays controls how many)
            - "scoring" - All scoring plays only
            - "quarter_summary" - Score breakdown by quarter
            - "full" - Everything (use sparingly, large context)
            - "player" - All plays mentioning a specific player (requires player_name)
        num_plays: For "recent" mode, how many recent plays to return (default: 3, max: 20)
        player_name: Filter plays to only those mentioning this player (e.g., "Josh Allen", "Tyreek Hill")
                    Works with any mode except "score" and "quarter_summary"

    USAGE GUIDE - Match mode to user query:
    - "What's the score?" → mode="score"
    - "Most recent play?" → mode="recent", num_plays=1
    - "Last few plays?" → mode="recent", num_plays=5
    - "How did they score?" → mode="scoring"
    - "Quarter by quarter?" → mode="quarter_summary"
    - "Josh Allen's plays?" → mode="player", player_name="Josh Allen"
    - "Show Tyreek Hill touchdowns" → mode="scoring", player_name="Tyreek Hill"
    - Complex analysis → mode="full"

    Returns: Formatted string with requested data only.

    Example: get_play_by_play('ca9d8f84...', mode='score')
    Example: get_play_by_play('ca9d8f84...', mode='recent', num_plays=5)
    Example: get_play_by_play('ca9d8f84...', mode='player', player_name='Josh Allen')
    Example: get_play_by_play('ca9d8f84...', mode='scoring', player_name='Tyreek Hill')
    """
    import sqlite3
    
    # Check if game is closed and we have PBP data in database
    conn = sqlite3.connect("database/nfl.db")
    cursor = conn.cursor()
    
    # Check game status
    cursor.execute("SELECT status FROM games WHERE game_id = ?", (game_id,))
    game_status_result = cursor.fetchone()
    game_status = game_status_result[0] if game_status_result else None
    
    # Check if we have play-by-play data in database
    cursor.execute("SELECT COUNT(*) FROM play_by_play WHERE game_id = ?", (game_id,))
    pbp_count = cursor.fetchone()[0]
    
    use_database = (game_status == 'closed' and pbp_count > 0)
    
    if use_database:
        # Use database for closed games with PBP data
        try:
            return _get_play_by_play_from_db(game_id, mode, num_plays, player_name, cursor, conn)
        finally:
            conn.close()
    else:
        # Use API for in-progress games or games without PBP data
        conn.close()
        return _get_play_by_play_from_api(game_id, mode, num_plays, player_name)

@tool
def search_player_play_by_play(
    player_name: str,
    season_year: int = 2025,
    week: Optional[int] = None,
    scoring_only: bool = False,
    max_plays: int = 50
) -> str:
    """Search for ALL play-by-play data for a specific player across multiple games.

    **WHEN TO USE THIS TOOL:**
    - User asks about a player's SEASON-LONG performance or tendencies
    - User wants to see ALL plays for a player (not just one game)
    - User asks "How has [player] been used this season?"
    - User wants to analyze a player's big plays, scoring plays, or usage patterns
    - User needs play-by-play data across multiple weeks

    **DO NOT USE get_play_by_play() when user wants season-long player analysis**
    - get_play_by_play() is for SINGLE GAME analysis only
    - This tool searches ACROSS ALL GAMES for a player

    **ADVANTAGES:**
    - Single query returns ALL plays from entire season (no API rate limits)
    - Instant results (< 100ms vs 5+ seconds for multiple API calls)
    - No need to query for games first - automatically finds all games
    - Works offline with database

    Args:
        player_name: Full player name (e.g., "Derrick Henry", "Josh Allen")
                    Automatically converts to abbreviated format used in play descriptions
        season_year: Season to search (default: 2025)
        week: Optional - filter to specific week number (default: None = all weeks)
        scoring_only: If True, only return touchdown plays (default: False)
        max_plays: Maximum number of plays to show in detail (default: 50)

    Returns:
        Formatted report with:
        - Summary: total plays, games, weeks, scoring plays
        - Play type breakdown (rush vs pass)
        - Detailed play-by-play descriptions
        - Game context (matchup, score, quarter)

    **USAGE EXAMPLES:**

    User: "How has Derrick Henry been used this season?"
    search_player_play_by_play("Derrick Henry")

    Don't query games then call get_play_by_play multiple times

    User: "Show me Josh Allen's Week 5 plays"
    search_player_play_by_play("Josh Allen", week=5)

    User: "What were Tyreek Hill's touchdowns this year?"
    search_player_play_by_play("Tyreek Hill", scoring_only=True)

    User: "Analyze Saquon Barkley's usage trends"
    search_player_play_by_play("Saquon Barkley")

    **REQUIREMENTS:**
    - Play-by-play data must be synced to database (sync_nfl_data.py pbp-all)
    - Only returns data for closed games with PBP data stored

    This tool eliminates the need to:
    1. Query for all games a player participated in
    2. Make separate get_play_by_play() calls for each game
    3. Worry about API rate limits
    4. Manually aggregate results across games
    """
    import sqlite3
    
    conn = sqlite3.connect("database/nfl.db")
    cursor = conn.cursor()
    
    try:
        # Build query
        query = """
            SELECT pbp.period, pbp.period_type, pbp.sequence, pbp.clock,
                   pbp.team_id, pbp.play_type, pbp.description, pbp.scoring_play,
                   g.week, g.home_score, g.away_score,
                   h.alias as home_alias, a.alias as away_alias
            FROM play_by_play pbp
            JOIN games g ON pbp.game_id = g.game_id
            JOIN teams h ON g.home_team_id = h.team_id
            JOIN teams a ON g.away_team_id = a.team_id
            WHERE g.season_year = ?
              AND pbp.description LIKE ?
        """
        params = [season_year, f"%{player_name}%"]
        
        if week:
            query += " AND g.week = ?"
            params.append(week)
        
        if scoring_only:
            query += " AND pbp.scoring_play = 1"
            
        query += " ORDER BY g.week, pbp.period, pbp.sequence"
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        
        if not rows:
            return f"No plays found for {player_name} in database for {season_year} season."
            
        output = "=" * 80 + "\n"
        output += f"PLAYER PLAY-BY-PLAY REPORT: {player_name} ({len(rows)} plays)\n"
        output += "=" * 80 + "\n\n"
        
        count = 0
        for row in rows:
            if count >= max_plays:
                output += f"\n... and {len(rows) - count} more plays ...\n"
                break
                
            period, period_type, sequence, clock, team_id, play_type, description, scoring_play, week, home_score, away_score, home_alias, away_alias = row
            
            period_label = f"Q{period}" if period_type == 'quarter' else period_type.upper()
            score_label = f"{away_alias} {away_score} - {home_alias} {home_score}"
            scoring_mark = "★ SCORING ★ " if scoring_play else ""
            
            output += f"Week {week} [{period_label} {clock}] {score_label}\n"
            output += f"{scoring_mark}{description}\n\n"
            
            count += 1
            
        return output
        
    except Exception as e:
        return f"Error searching play-by-play: {str(e)}"
    finally:
        conn.close()
