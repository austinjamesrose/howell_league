"""
Hand-entered AFC/NFC Offensive Players of the Week and Month, rostered QBs only.

These were entered before the award sync existed. The sync (see
app/services/awards.py) reads newer winners from NFL.com on its own, so new
weeks don't need adding here. Names must match the season's roster.
"""

# season -> list of (week, QB name, conference)
PLAYERS_OF_WEEK = {
    2025: [
        (1, "Josh Allen", "AFC"),
        (11, "Josh Allen", "AFC"),
        (14, "Josh Allen", "AFC"),
        (4, "Patrick Mahomes", "AFC"),
        (6, "Patrick Mahomes", "AFC"),
        (5, "C.J. Stroud", "AFC"),
        (9, "Lamar Jackson", "AFC"),
        (13, "Drake Maye", "AFC"),
        (15, "Trevor Lawrence", "AFC"),
        (16, "Joe Burrow", "AFC"),
        (1, "J.J. McCarthy", "NFC"),
        (2, "Jared Goff", "NFC"),
        (3, "Caleb Williams", "NFC"),
        (8, "Jordan Love", "NFC"),
        (13, "Jordan Love", "NFC"),
        (11, "Bryce Young", "NFC"),
        (16, "Brock Purdy", "NFC"),
        (18, "Matthew Stafford", "NFC"),
    ],
    # From nfl.com's weekly announcements and Wikipedia's 2026 NFL season page.
    2026: [
        (2, "Josh Allen", "AFC"),
        (2, "Brock Purdy", "NFC"),
        (4, "Drake Maye", "AFC"),
        (6, "C.J. Stroud", "AFC"),
        (6, "Caleb Williams", "NFC"),
        (7, "Joe Burrow", "AFC"),
        (7, "Michael Penix Jr.", "NFC"),
        (9, "C.J. Stroud", "AFC"),
        (9, "Jordan Love", "NFC"),
        (10, "Joe Burrow", "AFC"),
        (11, "Brock Purdy", "NFC"),
        (13, "Shedeur Sanders", "AFC"),
    ],
}

# season -> list of (month, QB name, conference)
PLAYERS_OF_MONTH = {
    2025: [
        ("December", "Trevor Lawrence", "AFC"),
        ("November", "Matthew Stafford", "NFC"),
        ("December", "Matthew Stafford", "NFC"),
    ],
    2026: [
        ("September", "Brock Purdy", "NFC"),
        ("October", "Drake Maye", "AFC"),
        ("November", "Joe Burrow", "AFC"),
    ],
}
