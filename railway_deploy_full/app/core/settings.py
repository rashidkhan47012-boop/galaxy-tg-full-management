"""Settings for Railway deployment."""
import os
from pathlib import Path

# 数据库路径配置
if os.environ.get('DATABASE_URL'):
    # Railway PostgreSQL
    database_path = None
else:
    # 本地SQLite
    database_path = Path(__file__).parent.parent.parent / "tg_monitor.db"
