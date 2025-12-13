import sqlite3
from datetime import datetime

def init_db(db_path="database/nfl.db"):
    """Initialize the NFL database with schema"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Teams table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS teams (
        team_id TEXT PRIMARY KEY,
        name TEXT,
        market TEXT,
        alias TEXT,
        conference TEXT,
        division TEXT
    )
    ''')
    
    # Players table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS players (
        player_id TEXT PRIMARY KEY,
        name TEXT,
        team_id TEXT,
        position TEXT,
        jersey TEXT,
        FOREIGN KEY (team_id) REFERENCES teams(team_id)
    )
    ''')
    
    # Games table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS games (
        game_id TEXT PRIMARY KEY,
        scheduled TIMESTAMP,
        status TEXT,
        week INTEGER,
        season_year INTEGER,
        home_team_id TEXT,
        away_team_id TEXT,
        home_score INTEGER,
        away_score INTEGER,
        FOREIGN KEY (home_team_id) REFERENCES teams(team_id),
        FOREIGN KEY (away_team_id) REFERENCES teams(team_id)
    )
    ''')
    
    # Player game stats table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS player_stats (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        game_id TEXT,
        player_id TEXT,
        team_id TEXT,
        -- Receiving stats
        receptions INTEGER DEFAULT 0,
        receiving_yards INTEGER DEFAULT 0,
        receiving_tds INTEGER DEFAULT 0,
        receiving_targets INTEGER DEFAULT 0,
        receiving_avg_yards REAL DEFAULT 0,
        receiving_longest INTEGER DEFAULT 0,
        receiving_longest_td INTEGER DEFAULT 0,
        receiving_air_yards INTEGER DEFAULT 0,
        receiving_yards_after_catch INTEGER DEFAULT 0,
        receiving_yards_after_contact INTEGER DEFAULT 0,
        receiving_first_downs INTEGER DEFAULT 0,
        receiving_broken_tackles INTEGER DEFAULT 0,
        receiving_dropped_passes INTEGER DEFAULT 0,
        receiving_catchable_passes INTEGER DEFAULT 0,
        receiving_redzone_targets INTEGER DEFAULT 0,
        -- Rushing stats
        rushes INTEGER DEFAULT 0,
        rushing_yards INTEGER DEFAULT 0,
        rushing_tds INTEGER DEFAULT 0,
        rushing_avg_yards REAL DEFAULT 0,
        rushing_longest INTEGER DEFAULT 0,
        rushing_longest_td INTEGER DEFAULT 0,
        rushing_first_downs INTEGER DEFAULT 0,
        rushing_broken_tackles INTEGER DEFAULT 0,
        rushing_yards_after_contact INTEGER DEFAULT 0,
        -- Passing stats
        passing_attempts INTEGER DEFAULT 0,
        passing_completions INTEGER DEFAULT 0,
        passing_yards INTEGER DEFAULT 0,
        passing_tds INTEGER DEFAULT 0,
        passing_interceptions INTEGER DEFAULT 0,
        passing_avg_yards REAL DEFAULT 0,
        passing_longest INTEGER DEFAULT 0,
        passing_longest_td INTEGER DEFAULT 0,
        passing_first_downs INTEGER DEFAULT 0,
        passing_sacks INTEGER DEFAULT 0,
        passing_sack_yards INTEGER DEFAULT 0,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (game_id) REFERENCES games(game_id),
        FOREIGN KEY (player_id) REFERENCES players(player_id),
        FOREIGN KEY (team_id) REFERENCES teams(team_id),
        UNIQUE(game_id, player_id)
    )
    ''')
    
    # Injuries table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS injuries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        player_id TEXT,
        team_id TEXT,
        week INTEGER,
        season_year INTEGER,
        season_type TEXT,
        status TEXT,  -- Injury status: Questionable, Doubtful, Out
        injury_type TEXT,  -- Primary injury type: Knee, Hamstring, etc.
        practice_status TEXT,  -- Practice participation status
        start_date TEXT,  -- Status date timestamp from API
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (player_id) REFERENCES players(player_id),
        FOREIGN KEY (team_id) REFERENCES teams(team_id),
        UNIQUE(player_id, week, season_year, season_type)
    )
    ''')

    # Depth charts table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS depth_charts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        player_id TEXT,
        team_id TEXT,
        week INTEGER,
        season_year INTEGER,
        season_type TEXT,
        position TEXT,  -- Position name: QB, RB, WR, etc.
        depth INTEGER,  -- Depth chart position: 1, 2, 3, etc.
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (player_id) REFERENCES players(player_id),
        FOREIGN KEY (team_id) REFERENCES teams(team_id),
        UNIQUE(player_id, week, season_year, season_type)
    )
    ''')

    # Defense stats table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS defense_stats (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        game_id TEXT,
        team_id TEXT,
        tackles INTEGER DEFAULT 0,
        assists INTEGER DEFAULT 0,
        combined INTEGER DEFAULT 0,
        sacks REAL DEFAULT 0,
        sack_yards REAL DEFAULT 0,
        interceptions INTEGER DEFAULT 0,
        passes_defended INTEGER DEFAULT 0,
        forced_fumbles INTEGER DEFAULT 0,
        fumble_recoveries INTEGER DEFAULT 0,
        qb_hits INTEGER DEFAULT 0,
        tloss REAL DEFAULT 0,
        tloss_yards REAL DEFAULT 0,
        safeties INTEGER DEFAULT 0,
        def_targets INTEGER DEFAULT 0,
        def_comps INTEGER DEFAULT 0,
        blitzes INTEGER DEFAULT 0,
        hurries INTEGER DEFAULT 0,
        knockdowns INTEGER DEFAULT 0,
        missed_tackles INTEGER DEFAULT 0,
        batted_passes INTEGER DEFAULT 0,
        three_and_outs_forced INTEGER DEFAULT 0,
        fourth_down_stops INTEGER DEFAULT 0,
        sp_blocks INTEGER DEFAULT 0,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (game_id) REFERENCES games(game_id),
        FOREIGN KEY (team_id) REFERENCES teams(team_id),
        UNIQUE(game_id, team_id)
    )
    ''')

    # Play-by-play table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS play_by_play (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        game_id TEXT NOT NULL,
        period INTEGER,
        period_type TEXT,
        sequence INTEGER,
        clock TEXT,
        team_id TEXT,
        play_type TEXT,
        description TEXT,
        scoring_play BOOLEAN DEFAULT 0,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (game_id) REFERENCES games(game_id),
        FOREIGN KEY (team_id) REFERENCES teams(team_id)
    )
    ''')

    cursor.execute('''
    CREATE TABLE IF NOT EXISTS fantasy_teams (
        team_id INTEGER PRIMARY KEY AUTOINCREMENT,
        team_name TEXT DEFAULT 'My Team',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # Fantasy roster table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS fantasy_roster (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        team_id INTEGER DEFAULT 1,
        player_id TEXT,
        week INTEGER,
        season_year INTEGER DEFAULT 2025,
        roster_slot TEXT,
        is_starting BOOLEAN DEFAULT 1,
        FOREIGN KEY (player_id) REFERENCES players(player_id),
        UNIQUE(team_id, week, season_year, roster_slot)
    )
    ''')

    # Create indexes for fast queries
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_player_stats_player ON player_stats(player_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_player_stats_game ON player_stats(game_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_games_scheduled ON games(scheduled)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_players_name ON players(name)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_injuries_player ON injuries(player_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_injuries_week ON injuries(week, season_year)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_depth_charts_player ON depth_charts(player_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_depth_charts_week ON depth_charts(week, season_year)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_fantasy_roster_week ON fantasy_roster(week, season_year)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_defense_stats_team ON defense_stats(team_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_defense_stats_game ON defense_stats(game_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_play_by_play_game ON play_by_play(game_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_play_by_play_description ON play_by_play(description)')
    
    conn.commit()
    conn.close()
    print(f"Database initialized at {db_path}")

if __name__ == "__main__":
    init_db()