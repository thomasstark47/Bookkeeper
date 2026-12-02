"""Test settings: never touch your real database or bot."""
import os
import sys
from pathlib import Path

os.environ["BOT_TOKEN"] = "123:test"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["TIMEZONE"] = "Asia/Bangkok"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
