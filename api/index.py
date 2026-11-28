import os
import sys

# Ensure root workspace directory is in sys.path for Vercel serverless functions
root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

# Serverless filesystem (/var/task) is read-only; SQLite WAL must target /tmp if invoked directly
os.environ.setdefault("DATABASE_PATH", "/tmp/recovery_audit.db")

from backend.app.main import app
