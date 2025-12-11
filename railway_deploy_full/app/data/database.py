"""Database engine helpers and session factory."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlmodel import Session, SQLModel, create_engine

from app.core import settings

_engine = None


def _ensure_db_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def get_engine():
    global _engine
    if _engine is None:
        import os
        database_url = os.environ.get('DATABASE_URL')
        
        if database_url:
            # Railway PostgreSQL数据库
            url = database_url
            _engine = create_engine(url, echo=False)
        else:
            # 本地SQLite数据库
            db_path = settings.database_path
            _ensure_db_dir(db_path)
            url = f"sqlite:///{db_path}"
            _engine = create_engine(url, echo=False, connect_args={"check_same_thread": False})
    return _engine


@contextmanager
def get_session() -> Iterator[Session]:
    engine = get_engine()
    with Session(engine, expire_on_commit=False) as session:
        yield session


# Alias for auth module compatibility
get_db_session = get_session


def init_db() -> None:
    """Create tables if they do not exist."""
    # Import all models to ensure they're registered with SQLAlchemy
    from app.data.auth_models import User
    from app.data import models  # This imports all models through repository imports
    
    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    _ensure_account_columns(engine)
    _ensure_invite_task_columns(engine)
    _ensure_clone_task_columns(engine)
    _ensure_proxy_columns(engine)
    _ensure_phone_activity_columns(engine)
    _ensure_active_user_columns(engine)
    _ensure_link_analysis_columns(engine)
    _ensure_keyword_columns(engine)
    _ensure_indexes(engine)
    _ensure_contact_indexes(engine)
    _ensure_auth_tables(engine)
    _ensure_usage_tracking_tables(engine)


def _ensure_account_columns(engine) -> None:
    with engine.begin() as conn:
        columns = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(account)").fetchall()
        }
        if "enabled" not in columns:
            conn.exec_driver_sql(
                "ALTER TABLE account ADD COLUMN enabled BOOLEAN NOT NULL DEFAULT 1"
            )
        if "tags" not in columns:
            conn.exec_driver_sql("ALTER TABLE account ADD COLUMN tags TEXT")
        if "api_id" not in columns:
            conn.exec_driver_sql("ALTER TABLE account ADD COLUMN api_id INTEGER")
        if "api_hash" not in columns:
            conn.exec_driver_sql("ALTER TABLE account ADD COLUMN api_hash TEXT")
        if "status_message" not in columns:
            conn.exec_driver_sql("ALTER TABLE account ADD COLUMN status_message TEXT")
        if "status_checked_at" not in columns:
            conn.exec_driver_sql(
                "ALTER TABLE account ADD COLUMN status_checked_at TEXT"
            )
        if "username" not in columns:
            conn.exec_driver_sql("ALTER TABLE account ADD COLUMN username TEXT")


def _ensure_invite_task_columns(engine) -> None:
    with engine.begin() as conn:
        task_columns = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(groupinvitetask)").fetchall()
        }
        def add_column(name: str, ddl: str) -> None:
            if name not in task_columns:
                conn.exec_driver_sql(f"ALTER TABLE groupinvitetask ADD COLUMN {ddl}")

        add_column("delay_min", "delay_min INTEGER NOT NULL DEFAULT 1")
        add_column("delay_max", "delay_max INTEGER NOT NULL DEFAULT 3")
        add_column("batch_size", "batch_size INTEGER NOT NULL DEFAULT 1")
        add_column("per_account_limit", "per_account_limit INTEGER NOT NULL DEFAULT 50")
        add_column("per_group_limit", "per_group_limit INTEGER NOT NULL DEFAULT 500")
        add_column("stop_on_risk", "stop_on_risk BOOLEAN NOT NULL DEFAULT 1")
        add_column("risk_on_flood", "risk_on_flood BOOLEAN NOT NULL DEFAULT 1")
        add_column("risk_on_rpc_error", "risk_on_rpc_error BOOLEAN NOT NULL DEFAULT 1")

        entry_columns = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(groupinviteentry)").fetchall()
        }
        if "directory_id" not in entry_columns:
            conn.exec_driver_sql(
                "ALTER TABLE groupinviteentry ADD COLUMN directory_id INTEGER"
            )

def _ensure_proxy_columns(engine) -> None:
    with engine.begin() as conn:
        proxy_columns = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(proxy)").fetchall()
        }
        def add_column(name: str, ddl: str) -> None:
            if name not in proxy_columns:
                conn.exec_driver_sql(f"ALTER TABLE proxy ADD COLUMN {ddl}")

        add_column("tags", "tags TEXT")
        add_column("created_at", "created_at TEXT")
        add_column("updated_at", "updated_at TEXT")


def _ensure_clone_task_columns(engine) -> None:
    with engine.begin() as conn:
        columns = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(groupclonetask)").fetchall()
        }
        if "skip_empty_usernames" not in columns:
            conn.exec_driver_sql(
                "ALTER TABLE groupclonetask ADD COLUMN skip_empty_usernames BOOLEAN NOT NULL DEFAULT 0"
            )


def _ensure_phone_activity_columns(engine) -> None:
    with engine.begin() as conn:
        entry_columns = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(phoneactivityentry)").fetchall()
        }
        if "status_label" not in entry_columns:
            conn.exec_driver_sql(
                "ALTER TABLE phoneactivityentry ADD COLUMN status_label TEXT"
            )
        if "user_id" not in entry_columns:
            conn.exec_driver_sql(
                "ALTER TABLE phoneactivityentry ADD COLUMN user_id INTEGER"
            )


def _ensure_active_user_columns(engine) -> None:
    with engine.begin() as conn:
        task_cols = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(activeusertask)").fetchall()
        }
        if task_cols and "ignore_empty_bio" not in task_cols:
            conn.exec_driver_sql(
                "ALTER TABLE activeusertask ADD COLUMN ignore_empty_bio BOOLEAN NOT NULL DEFAULT 1"
            )
        if task_cols and "username_dedup" not in task_cols:
            conn.exec_driver_sql(
                "ALTER TABLE activeusertask ADD COLUMN username_dedup BOOLEAN NOT NULL DEFAULT 0"
            )
        if task_cols and "bio_request_delay" not in task_cols:
            conn.exec_driver_sql(
                "ALTER TABLE activeusertask ADD COLUMN bio_request_delay INTEGER NOT NULL DEFAULT 0"
            )

def _ensure_link_analysis_columns(engine) -> None:
    with engine.begin() as conn:
        task_cols = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(linkanalysistask)").fetchall()
        }
        result_cols = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(linkanalysisresult)").fetchall()
        }
        # no extra columns yet; guard for future changes
        if task_cols:
            pass
        if result_cols:
            pass


def _ensure_keyword_columns(engine) -> None:
    with engine.begin() as conn:
        task_cols = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(keywordmonitortask)").fetchall()
        }
        def add_task_col(name: str, ddl: str) -> None:
            if name not in task_cols:
                conn.exec_driver_sql(f"ALTER TABLE keywordmonitortask ADD COLUMN {ddl}")

        if task_cols:
            add_task_col("poll_limit", "poll_limit INTEGER NOT NULL DEFAULT 50")
            add_task_col("case_sensitive", "case_sensitive BOOLEAN NOT NULL DEFAULT 0")
            add_task_col("whole_word", "whole_word BOOLEAN NOT NULL DEFAULT 0")
            add_task_col("use_regex", "use_regex BOOLEAN NOT NULL DEFAULT 0")
            add_task_col("ignore_bots", "ignore_bots BOOLEAN NOT NULL DEFAULT 1")
            add_task_col("whitelist_users", "whitelist_users TEXT")
            add_task_col("blacklist_users", "blacklist_users TEXT")
            add_task_col("max_concurrent_groups", "max_concurrent_groups INTEGER NOT NULL DEFAULT 5")
            add_task_col("flood_wait_padding", "flood_wait_padding INTEGER NOT NULL DEFAULT 3")
            add_task_col("username_dedup", "username_dedup BOOLEAN NOT NULL DEFAULT 0")

        hit_cols = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(keywordmonitorhit)").fetchall()
        }
        if hit_cols and "sender_username" not in hit_cols:
            conn.exec_driver_sql(
                "ALTER TABLE keywordmonitorhit ADD COLUMN sender_username TEXT"
            )

        mention_task_cols = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(mentiontask)").fetchall()
        }
        def add_mt(name: str, ddl: str) -> None:
            if mention_task_cols and name not in mention_task_cols:
                conn.exec_driver_sql(f"ALTER TABLE mentiontask ADD COLUMN {ddl}")
        if mention_task_cols:
            add_mt("poll_interval", "poll_interval INTEGER NOT NULL DEFAULT 10")
            add_mt("poll_limit", "poll_limit INTEGER NOT NULL DEFAULT 50")
            add_mt("ignore_bots", "ignore_bots BOOLEAN NOT NULL DEFAULT 1")
            add_mt("account_ids", "account_ids TEXT")
            add_mt("channels", "channels TEXT")
            add_mt("status", "status TEXT")

    with engine.begin() as conn:
        mt_cols = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(marketingtarget)").fetchall()
        }
        if mt_cols and "account_ids" not in mt_cols:
            conn.exec_driver_sql(
                "ALTER TABLE marketingtarget ADD COLUMN account_ids TEXT"
            )


def _ensure_indexes(engine) -> None:
    """Create common indexes for faster queries on hit tables."""
    statements = [
        "CREATE INDEX IF NOT EXISTS idx_keywordmonitorhit_task ON keywordmonitorhit (task_id)",
        "CREATE INDEX IF NOT EXISTS idx_accountscopehit_task ON accountscopemonitorhit (task_id)",
        "CREATE INDEX IF NOT EXISTS idx_accountscopehit_account ON accountscopemonitorhit (account_id)",
        "CREATE INDEX IF NOT EXISTS idx_accountscopehit_groupref ON accountscopemonitorhit (group_ref)",
        "CREATE INDEX IF NOT EXISTS idx_accountscopehit_task_account ON accountscopemonitorhit (task_id, account_id)",
        "CREATE INDEX IF NOT EXISTS idx_activeuserhit_task ON activeuserhit (task_id)",
        "CREATE INDEX IF NOT EXISTS idx_activeuserhit_username ON activeuserhit (username)",
        "CREATE INDEX IF NOT EXISTS idx_mentionhit_task ON mentionhit (task_id)",
        "CREATE INDEX IF NOT EXISTS idx_mentionhit_channel ON mentionhit (channel_link)",
    ]
    with engine.begin() as conn:
        for stmt in statements:
            conn.exec_driver_sql(stmt)


def _ensure_contact_indexes(engine) -> None:
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS idx_contact_account ON contactentry (account_id)"
        )
        conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS idx_contact_phone ON contactentry (account_id, phone)"
        )
        conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS idx_contact_username ON contactentry (account_id, username)"
        )


def _ensure_auth_tables(engine) -> None:
    """Ensure authentication-related tables and indexes exist."""
    with engine.begin() as conn:
        # Import auth models to ensure tables are created
        from app.data.auth_models import User, UserSession, UsageRecord, PermissionRule, LicenseToken
        
        # Create indexes for better performance
        auth_indexes = [
            "CREATE INDEX IF NOT EXISTS idx_user_username ON users (username)",
            "CREATE INDEX IF NOT EXISTS idx_user_email ON users (email)",
            "CREATE INDEX IF NOT EXISTS idx_user_license ON users (license_key)",
            "CREATE INDEX IF NOT EXISTS idx_session_token ON user_sessions (session_token)",
            "CREATE INDEX IF NOT EXISTS idx_session_user ON user_sessions (user_id)",
            "CREATE INDEX IF NOT EXISTS idx_session_active ON user_sessions (is_active)",
            "CREATE INDEX IF NOT EXISTS idx_usage_user ON usage_records (user_id)",
            "CREATE INDEX IF NOT EXISTS idx_usage_date ON usage_records (date)",
            "CREATE INDEX IF NOT EXISTS idx_permission_role ON permission_rules (role)",
            "CREATE INDEX IF NOT EXISTS idx_permission_feature ON permission_rules (feature_name)",
            "CREATE INDEX IF NOT EXISTS idx_license_user ON license_tokens (user_id)",
            "CREATE INDEX IF NOT EXISTS idx_license_token ON license_tokens (token)",
            "CREATE INDEX IF NOT EXISTS idx_license_valid ON license_tokens (is_valid)",
        ]
        
        for index_sql in auth_indexes:
            try:
                conn.exec_driver_sql(index_sql)
            except Exception:
                # Index might already exist or table doesn't exist yet
                pass


def _ensure_usage_tracking_tables(engine) -> None:
    """Ensure usage tracking tables exist."""
    with engine.begin() as conn:
        # Check if usage_logs table exists
        result = conn.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='usage_logs'"
        ).fetchone()
        
        if not result:
            # Create usage_logs table manually
            conn.exec_driver_sql("""
                CREATE TABLE usage_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    username VARCHAR(100) NOT NULL,
                    operation_type VARCHAR(100) NOT NULL,
                    operation_name VARCHAR(200) NOT NULL,
                    target_count INTEGER DEFAULT 0,
                    success_count INTEGER DEFAULT 0,
                    error_count INTEGER DEFAULT 0,
                    start_time TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    end_time TIMESTAMP,
                    duration_seconds REAL,
                    operation_metadata TEXT,
                    error_message TEXT,
                    accounts_used INTEGER DEFAULT 0,
                    proxies_used INTEGER DEFAULT 0,
                    api_calls_made INTEGER DEFAULT 0,
                    status VARCHAR(50) DEFAULT 'running',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
        
        # Check if user_quotas table exists
        result = conn.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='user_quotas'"
        ).fetchone()
        
        if not result:
            # Create user_quotas table manually
            conn.exec_driver_sql("""
                CREATE TABLE user_quotas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER UNIQUE NOT NULL,
                    username VARCHAR(100) NOT NULL,
                    daily_api_calls_limit INTEGER DEFAULT 1000,
                    daily_api_calls_used INTEGER DEFAULT 0,
                    daily_group_joins_limit INTEGER DEFAULT 50,
                    daily_group_joins_used INTEGER DEFAULT 0,
                    daily_invites_limit INTEGER DEFAULT 100,
                    daily_invites_used INTEGER DEFAULT 0,
                    daily_messages_limit INTEGER DEFAULT 200,
                    daily_messages_used INTEGER DEFAULT 0,
                    last_reset_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    total_operations_limit INTEGER,
                    total_operations_used INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
        
        # Ensure indexes exist
        try:
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_usage_logs_user_id ON usage_logs (user_id)")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_usage_logs_username ON usage_logs (username)")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_usage_logs_operation_type ON usage_logs (operation_type)")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_usage_logs_start_time ON usage_logs (start_time)")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_usage_logs_status ON usage_logs (status)")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_user_quotas_user_id ON user_quotas (user_id)")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_user_quotas_username ON user_quotas (username)")
        except Exception:
            pass  # Indexes might already exist
