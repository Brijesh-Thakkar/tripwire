"""Time is whole milliseconds since the world began, which is midnight in India on day 0.

India has no daylight saving, so every day has 24 hours and the hour follows from the time alone.
"""

MINUTE = 60_000
HOUR = 60 * MINUTE
DAY = 24 * HOUR
