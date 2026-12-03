"""
Owns: ticks and the calendar.

Converts ticks to day, month name and year (240 ticks per day, 6 days per
month, 12 months per year). Owns the fixed order of events at the start of a
day, the end of a day and the end of a month.

Never reads the wall clock. The caller decides how many ticks to advance.
"""
