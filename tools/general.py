from agno.tools import tool
import sqlite3

@tool
def get_all_teams() -> str:
    """Fetch all NFL teams with their IDs, names, and aliases.
    
    Returns a reference table of all 32 NFL teams with:
    - team_id: Unique SportRadar team ID
    - market: City/region (e.g., "Baltimore")
    - name: Team name (e.g., "Ravens")
    - alias: 3-letter abbreviation (e.g., "BAL")
    - conference: AFC or NFC
    - division: North, South, East, or West
    
    **CRITICAL - TEAM ID REFERENCE**:
    Call this ONCE at the start of any session to cache all team information.
    Use this data to verify team_ids and properly format team names throughout your analysis.
    
    Example usage:
    1. Call get_all_teams() once at start
    2. Store the mapping: team_id -> {market, name, alias}
    3. Use this cached data to resolve team names in play-by-play, stats, etc.
    4. Format consistently as: "{market} {name} ({alias})" e.g., "Baltimore Ravens (BAL)"
    
    Returns formatted table of all teams.
    """
    import sqlite3
    
    conn = sqlite3.connect("database/nfl.db")
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT team_id, market, name, alias, conference, division
            FROM teams
            ORDER BY conference, division, market
        """)
        
        results = cursor.fetchall()
        
        if not results:
            return "No teams found in database"
        
        output = "=" * 80 + "\n"
        output += "NFL TEAMS REFERENCE (32 teams)\n"
        output += "=" * 80 + "\n\n"
        output += f"{'ID':<36} {'Team':<30} {'Alias':<6} {'Conference':<4} {'Division':<6}\n"
        output += "-" * 80 + "\n"
        
        for team_id, market, name, alias, conference, division in results:
            team_name = f"{market} {name}"
            output += f"{team_id:<36} {team_name:<30} {alias:<6} {conference:<4} {division:<6}\n"
        
        output += "\n" + "=" * 80 + "\n"
        output += "CACHE THIS DATA - Use these team_ids to resolve team names throughout analysis\n"
        output += "Format: {market} {name} ({alias})\n"
        output += "=" * 80 + "\n"
        
        return output
        
    except Exception as e:
        return f"Error: {str(e)}"
    finally:
        conn.close()
