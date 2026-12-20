"""The AI analyst (#180, PRD E6): statistics first, in Python; then a narrative a model writes
from those statistics only, checked number by number; a report a night and a week a weekend.

Read only: it reads the bot's journal, the books and the studies' JSON summaries, and writes
only its own reports (`<reports root>/reports/analyst/`). It never imports the bot's loop, the
order client or anything that can place an order (`tests/test_analyst.py` checks it).
"""
