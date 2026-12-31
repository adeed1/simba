"""Reminders and routines for the AI brain."""
from datetime import datetime, timedelta
from simba.core import reminders
from . import tool

def set_reminder(minutes_from_now, text):
    return reminders.add(datetime.now() + timedelta(minutes=float(minutes_from_now)), text)

TOOLS = [
    tool("set_reminder", "Remind the user later. Work out the minutes from now (use time_now).",
         set_reminder, {"minutes_from_now": "number", "text": "what to remind"}),
    tool("list_reminders", "List saved reminders", reminders.show),
    tool("cancel_all_reminders", "Cancel every reminder", reminders.clear, risk="confirm"),
]
