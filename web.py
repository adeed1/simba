"""News for the AI brain."""
from simba.core import news
from . import tool

TOOLS = [tool("latest_news", "Current headlines with links. region: australia, world or both",
              news.headlines, {"region": "australia, world or both"})]
