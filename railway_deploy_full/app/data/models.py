"""SQLModel ORM definitions for accounts, proxies, groups and stats."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, Relationship, SQLModel


class TimestampMixin(SQLModel):
    created_at: datetime = Field(
        default_factory=datetime.utcnow, nullable=False, index=True
    )
    updated_at: datetime = Field(
        default_factory=datetime.utcnow, nullable=False, index=True
    )

    def touch(self) -> None:
        """Update the updated_at timestamp."""
        self.updated_at = datetime.utcnow()


class Proxy(TimestampMixin, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    scheme: str = Field(default="socks5")
    host: str
    port: int
    username: Optional[str] = None
    password: Optional[str] = None
    tags: Optional[str] = Field(default=None, index=True)
    enabled: bool = Field(default=True, index=True)
    last_latency_ms: Optional[int] = Field(default=None, index=True)
    failure_count: int = Field(default=0)
    last_checked_at: Optional[datetime] = Field(default=None)

    accounts: list["Account"] = Relationship(back_populates="proxy")


class Account(TimestampMixin, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    display_name: Optional[str] = Field(default=None, index=True)
    username: Optional[str] = Field(default=None, index=True)
    phone: Optional[str] = Field(default=None, index=True)
    session_path: str = Field(unique=True)
    status: str = Field(default="idle", index=True)
    status_message: Optional[str] = Field(default=None)
    status_checked_at: Optional[datetime] = Field(default=None)
    enabled: bool = Field(default=True, index=True)
    tags: Optional[str] = Field(default=None, index=True)
    last_connected_at: Optional[datetime] = Field(default=None)
    flood_wait_until: Optional[datetime] = Field(default=None)
    proxy_id: Optional[int] = Field(default=None, foreign_key="proxy.id")
    api_id: Optional[int] = Field(default=None, index=True)
    api_hash: Optional[str] = Field(default=None)

    proxy: Optional[Proxy] = Relationship(back_populates="accounts")
    groups: list["GroupAccountLink"] = Relationship(back_populates="account")


class Group(TimestampMixin, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    telegram_id: Optional[int] = Field(default=None, index=True, unique=True)
    title: Optional[str] = Field(default=None, index=True)
    invite_link: Optional[str] = Field(default=None, index=True)
    monitored: bool = Field(default=True, index=True)
    last_message_at: Optional[datetime] = Field(default=None)

    accounts: list["GroupAccountLink"] = Relationship(back_populates="group")
    message_stats: list["MessageStat"] = Relationship(back_populates="group")
    member_snapshots: list["MemberSnapshot"] = Relationship(back_populates="group")


class GroupAccountLink(SQLModel, table=True):
    account_id: Optional[int] = Field(
        default=None, foreign_key="account.id", primary_key=True
    )
    group_id: Optional[int] = Field(
        default=None, foreign_key="group.id", primary_key=True
    )
    join_status: str = Field(default="pending")
    last_synced_at: Optional[datetime] = Field(default=None)

    account: Optional[Account] = Relationship(back_populates="groups")
    group: Optional[Group] = Relationship(back_populates="accounts")


class MessageStat(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    group_id: int = Field(foreign_key="group.id", index=True)
    captured_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    message_count: int
    unique_users: int

    group: Optional[Group] = Relationship(back_populates="message_stats")


class MemberSnapshot(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    group_id: int = Field(foreign_key="group.id", index=True)
    user_id: int = Field(index=True)
    username: Optional[str] = Field(default=None, index=True)
    display_name: Optional[str] = Field(default=None)
    last_active_at: Optional[datetime] = Field(default=None, index=True)
    recorded_at: datetime = Field(default_factory=datetime.utcnow, index=True)

    group: Optional[Group] = Relationship(back_populates="member_snapshots")


class MessageActivity(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    group_id: int = Field(foreign_key="group.id", index=True)
    message_id: int = Field(index=True)
    sender_id: int = Field(index=True)
    username: Optional[str] = Field(default=None, index=True)
    display_name: Optional[str] = Field(default=None)
    text_excerpt: Optional[str] = Field(default=None)
    message_date: datetime = Field(default_factory=datetime.utcnow, index=True)
    captured_at: datetime = Field(default_factory=datetime.utcnow, index=True)

    group: Optional[Group] = Relationship()


class PhoneCheckTask(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(default="默认任务", index=True)
    total_numbers: int = Field(default=0)
    processed_numbers: int = Field(default=0)
    status: str = Field(default="pending", index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    completed_at: Optional[datetime] = Field(default=None, index=True)


class PhoneCheckEntry(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="phonechecktask.id", index=True)
    phone_number: str = Field(index=True)
    status: str = Field(default="pending", index=True)
    account_id: Optional[int] = Field(default=None, foreign_key="account.id")
    username: Optional[str] = Field(default=None)
    first_name: Optional[str] = Field(default=None)
    last_name: Optional[str] = Field(default=None)
    checked_at: Optional[datetime] = Field(default=None, index=True)
    error_message: Optional[str] = Field(default=None)

    task: Optional[PhoneCheckTask] = Relationship()
    account: Optional[Account] = Relationship()


class PhoneActivityTask(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(default="活跃检测任务", index=True)
    total_numbers: int = Field(default=0)
    processed_numbers: int = Field(default=0)
    status: str = Field(default="pending", index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    completed_at: Optional[datetime] = Field(default=None, index=True)

    entries: list["PhoneActivityEntry"] = Relationship(back_populates="task")


class PhoneActivityEntry(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="phoneactivitytask.id", index=True)
    phone_number: str = Field(index=True)
    status: str = Field(default="pending", index=True)
    account_id: Optional[int] = Field(default=None, foreign_key="account.id", index=True)
    user_id: Optional[int] = Field(default=None, index=True)
    username: Optional[str] = Field(default=None)
    first_name: Optional[str] = Field(default=None)
    last_name: Optional[str] = Field(default=None)
    last_seen: Optional[datetime] = Field(default=None, index=True)
    was_recently_online: bool = Field(default=False)
    checked_at: Optional[datetime] = Field(default=None, index=True)
    error_message: Optional[str] = Field(default=None)
    status_label: Optional[str] = Field(default=None)

    task: Optional[PhoneActivityTask] = Relationship(back_populates="entries")
    account: Optional[Account] = Relationship()


class GroupInviteTask(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(default="群邀请任务", index=True)
    target_group: Optional[str] = Field(default=None, description="Invite link or ID")
    total_users: int = Field(default=0)
    processed_users: int = Field(default=0)
    status: str = Field(default="pending", index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    completed_at: Optional[datetime] = Field(default=None, index=True)
    delay_min: int = Field(default=1)
    delay_max: int = Field(default=3)
    batch_size: int = Field(default=1)
    per_account_limit: int = Field(default=50)
    per_group_limit: int = Field(default=500)
    stop_on_risk: bool = Field(default=True)
    risk_on_flood: bool = Field(default=True)
    risk_on_rpc_error: bool = Field(default=True)

    entries: list["GroupInviteEntry"] = Relationship(back_populates="task")


class GroupInviteEntry(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="groupinvitetask.id", index=True)
    user_id: Optional[int] = Field(default=None, index=True)
    username: Optional[str] = Field(default=None, index=True)
    display_name: Optional[str] = Field(default=None)
    source_group: Optional[str] = Field(default=None)
    access_hash: Optional[int] = Field(default=None)
    status: str = Field(default="pending", index=True)
    account_id: Optional[int] = Field(default=None, foreign_key="account.id", index=True)
    invited_at: Optional[datetime] = Field(default=None, index=True)
    error_message: Optional[str] = Field(default=None)

    task: Optional[GroupInviteTask] = Relationship(back_populates="entries")
    account: Optional[Account] = Relationship()


class PhoneInviteTask(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(default="手机号邀请任务", index=True)
    target_group: Optional[str] = Field(default=None, description="Invite link or ID")
    total_numbers: int = Field(default=0)
    processed_numbers: int = Field(default=0)
    status: str = Field(default="pending", index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    completed_at: Optional[datetime] = Field(default=None, index=True)
    delay_min: int = Field(default=1)
    delay_max: int = Field(default=3)
    batch_size: int = Field(default=1)
    per_account_limit: int = Field(default=50)
    per_group_limit: int = Field(default=500)
    stop_on_risk: bool = Field(default=True)
    risk_on_flood: bool = Field(default=True)
    risk_on_rpc_error: bool = Field(default=True)

    entries: list["PhoneInviteEntry"] = Relationship(back_populates="task")


class PhoneInviteEntry(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="phoneinvitetask.id", index=True)
    phone_number: str = Field(index=True)
    user_id: Optional[int] = Field(default=None, index=True)
    access_hash: Optional[int] = Field(default=None)
    username: Optional[str] = Field(default=None, index=True)
    status: str = Field(default="pending", index=True)
    account_id: Optional[int] = Field(default=None, foreign_key="account.id", index=True)
    invited_at: Optional[datetime] = Field(default=None, index=True)
    error_message: Optional[str] = Field(default=None)

    task: Optional[PhoneInviteTask] = Relationship(back_populates="entries")
    account: Optional[Account] = Relationship()


class GroupCloneTask(TimestampMixin, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    source_group_id: Optional[int] = Field(default=None, foreign_key="group.id", index=True)
    target_group: str = Field(description="Target group invite link or username")
    status: str = Field(default="pending", index=True)
    skip_bots: bool = Field(default=True)
    skip_empty_usernames: bool = Field(default=False)
    recent_minutes: int = Field(default=120)
    total_users: int = Field(default=0)
    processed_users: int = Field(default=0)
    delay_min: int = Field(default=5)
    delay_max: int = Field(default=10)
    batch_size: int = Field(default=1)
    per_account_limit: int = Field(default=50)

    entries: list["GroupCloneEntry"] = Relationship(back_populates="task")


class GroupCloneEntry(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="groupclonetask.id", index=True)
    user_id: int = Field(index=True)
    access_hash: Optional[int] = Field(default=None)
    username: Optional[str] = Field(default=None, index=True)
    display_name: Optional[str] = Field(default=None)
    status: str = Field(default="pending", index=True)
    account_id: Optional[int] = Field(default=None, foreign_key="account.id", index=True)
    error_message: Optional[str] = Field(default=None)
    invited_at: Optional[datetime] = Field(default=None, index=True)

    task: Optional[GroupCloneTask] = Relationship(back_populates="entries")


class GroupJoinLog(TimestampMixin, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="account.id", index=True)
    target: str = Field(index=True)
    action: str = Field(default="join", index=True)
    status: str = Field(default="pending", index=True)
    message: Optional[str] = None
    group_name: Optional[str] = None

    account: Optional[Account] = Relationship()


class MarketingCampaign(TimestampMixin, table=True):
    """Marketing plan defined by strategy, message and account selection."""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(default="群营销计划", index=True)
    message_template: Optional[str] = Field(default=None)
    status: str = Field(default="draft", index=True)
    delay_min: int = Field(default=3, description="Minimum seconds between sends")
    delay_max: int = Field(default=8, description="Maximum seconds between sends")
    per_group_limit: int = Field(default=1, description="Sends per group")
    per_account_limit: int = Field(default=30, description="Per account ceiling")
    daily_window: str = Field(default="08:00-22:00")
    account_ids: Optional[str] = Field(default=None, description="CSV of account ids")

    targets: list["MarketingTarget"] = Relationship(back_populates="campaign")


class MarketingTarget(SQLModel, table=True):
    """A group entry awaiting marketing sends."""

    id: Optional[int] = Field(default=None, primary_key=True)
    campaign_id: int = Field(foreign_key="marketingcampaign.id", index=True)
    group_id: Optional[int] = Field(default=None, foreign_key="group.id", index=True)
    group_link: str = Field(index=True)
    title: Optional[str] = Field(default=None)
    status: str = Field(default="pending", index=True)
    attempts: int = Field(default=0)
    fail_count: int = Field(default=0)
    last_error: Optional[str] = Field(default=None)
    last_sent_at: Optional[datetime] = Field(default=None, index=True)
    next_send_at: Optional[datetime] = Field(default=None, index=True)
    account_ids: Optional[str] = Field(default=None, description="CSV of account ids allowed for this target")

    campaign: Optional[MarketingCampaign] = Relationship(back_populates="targets")


class ActiveUserTask(TimestampMixin, table=True):
    """Task configuration for active user monitoring."""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(default="活跃用户监控", index=True)
    group_links: str = Field(default="", description="换行分隔的群链接")
    account_ids: Optional[str] = Field(default=None, description="CSV of account ids")
    poll_interval: int = Field(default=10, description="轮询间隔秒数")
    poll_limit: int = Field(default=50, description="每次拉取条数")
    recent_minutes: int = Field(default=60, description="仅抓取最近多少分钟的消息")
    ignore_bots: bool = Field(default=True)
    ignore_empty_bio: bool = Field(default=True)
    username_dedup: bool = Field(default=False, description="是否按用户名去重")
    bio_request_delay: int = Field(default=0, description="GetFullUserRequest最小间隔秒，0关闭")
    max_concurrent_groups: int = Field(default=1, description="兼容旧字段，不再使用")
    flood_wait_padding: int = Field(default=3, description="FloodWait 额外等待秒数")
    status: str = Field(default="running", index=True)


class ActiveUserHit(TimestampMixin, table=True):
    """Captured active user with bio/links."""

    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="activeusertask.id", index=True)
    group_link: str = Field(index=True)
    account_id: Optional[int] = Field(default=None, index=True)
    user_id: Optional[int] = Field(default=None, index=True)
    username: Optional[str] = Field(default=None, index=True)
    display_name: Optional[str] = Field(default=None)
    bio: Optional[str] = Field(default=None)
    links: Optional[str] = Field(default=None, description="逗号分隔的链接列表")
    message_id: Optional[int] = Field(default=None, index=True)
    message_date: Optional[datetime] = Field(default=None, index=True)
    captured_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class ActiveUserProgress(SQLModel, table=True):
    """Track last seen message per active user task/group."""

    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="activeusertask.id", index=True)
    group_link: str = Field(index=True)
    last_message_id: int = Field(default=0)


class LinkAnalysisTask(TimestampMixin, table=True):
    """Task to analyze group/channel links."""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(default="群链接分析", index=True)
    links: str = Field(default="", description="换行分隔的链接")
    account_ids: Optional[str] = Field(default=None, description="CSV of account ids")
    per_request_delay: int = Field(default=5, description="每次请求间隔秒")
    flood_wait_padding: int = Field(default=3, description="FloodWait 额外等待秒数")
    status: str = Field(default="running", index=True)


class LinkAnalysisResult(TimestampMixin, table=True):
    """Result of analyzing a link."""

    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="linkanalysistask.id", index=True)
    link: str = Field(index=True)
    link_type: Optional[str] = Field(default=None, description="public/channel/invite/invalid")
    title: Optional[str] = Field(default=None)
    members: Optional[int] = Field(default=None)
    admins: Optional[int] = Field(default=None)
    kicked: Optional[int] = Field(default=None)
    banned: Optional[int] = Field(default=None)
    requires_approval: Optional[bool] = Field(default=None)
    can_send: Optional[bool] = Field(default=None)
    error: Optional[str] = Field(default=None)
    analyzed_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class KeywordMonitorTask(TimestampMixin, table=True):
    """Keyword monitor configuration."""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(default="关键词监控", index=True)
    keywords: str = Field(default="", description="换行/逗号分隔的关键词列表")
    group_links: str = Field(default="", description="换行分隔的群链接")
    account_ids: Optional[str] = Field(default=None, description="CSV of account ids")
    poll_interval: int = Field(default=5, description="轮询间隔秒")
    status: str = Field(default="running", index=True)
    poll_limit: int = Field(default=50, description="每次拉取消息上限")
    case_sensitive: bool = Field(default=False)
    whole_word: bool = Field(default=False)
    use_regex: bool = Field(default=False)
    ignore_bots: bool = Field(default=True)
    whitelist_users: Optional[str] = Field(default=None, description="逗号/换行分隔的用户名/ID白名单")
    blacklist_users: Optional[str] = Field(default=None, description="逗号/换行分隔的用户名/ID黑名单")
    max_concurrent_groups: int = Field(default=5, description="每轮处理的群数上限")
    flood_wait_padding: int = Field(default=3, description="FloodWait 额外等待秒数")
    username_dedup: bool = Field(default=False, description="用户名去重")


class KeywordMonitorHit(TimestampMixin, table=True):
    """Keyword hit record."""

    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="keywordmonitortask.id", index=True)
    group_link: str = Field(index=True)
    account_id: Optional[int] = Field(default=None, index=True)
    sender_id: Optional[int] = Field(default=None, index=True)
    sender_name: Optional[str] = Field(default=None)
    sender_username: Optional[str] = Field(default=None, index=True)
    matched_keywords: Optional[str] = Field(default=None)
    message_id: Optional[int] = Field(default=None, index=True)
    text_excerpt: Optional[str] = Field(default=None)
    hit_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class KeywordMonitorProgress(SQLModel, table=True):
    """Track last seen message per task/group."""

    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="keywordmonitortask.id", index=True)
    group_link: str = Field(index=True)
    last_message_id: int = Field(default=0)


class AccountScopeMonitorTask(TimestampMixin, table=True):
    """Monitor keywords across each account's own groups (message + bio)."""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(default="账号范围监控", index=True)
    keywords: str = Field(default="", description="换行/逗号分隔的关键词列表")
    account_ids: Optional[str] = Field(default=None, description="CSV of account ids")
    poll_interval: int = Field(default=10, description="轮询间隔秒")
    poll_limit: int = Field(default=50, description="每次拉取消息上限")
    recent_minutes: int = Field(default=60, description="拉取 bio 时的消息时间窗口")
    case_sensitive: bool = Field(default=False)
    whole_word: bool = Field(default=False)
    use_regex: bool = Field(default=False)
    ignore_bots: bool = Field(default=True)
    monitor_messages: bool = Field(default=True, description="是否监控消息文本")
    monitor_bio: bool = Field(default=True, description="是否监控用户简介/用户名")
    bio_request_delay: int = Field(default=0, description="同账号 bio 请求最小间隔秒")
    flood_wait_padding: int = Field(default=3, description="FloodWait 额外等待秒数")
    dialogs_refresh_minutes: int = Field(default=20, description="会话列表刷新间隔分钟")
    status: str = Field(default="running", index=True)


class AccountScopeMonitorHit(TimestampMixin, table=True):
    """Keyword hit for per-account scope monitoring."""

    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="accountscopemonitortask.id", index=True)
    account_id: int = Field(index=True)
    group_ref: str = Field(index=True, description="dialog id/username")
    group_name: Optional[str] = Field(default=None)
    sender_id: Optional[int] = Field(default=None, index=True)
    sender_name: Optional[str] = Field(default=None)
    sender_username: Optional[str] = Field(default=None, index=True)
    matched_keywords: Optional[str] = Field(default=None)
    hit_type: str = Field(default="msg", description="msg 或 bio")
    message_id: Optional[int] = Field(default=None, index=True)
    text_excerpt: Optional[str] = Field(default=None)
    hit_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class AccountScopeMonitorProgress(SQLModel, table=True):
    """Track last seen message per task/account/group."""

    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="accountscopemonitortask.id", index=True)
    account_id: int = Field(index=True)
    group_ref: str = Field(index=True)
    last_message_id: int = Field(default=0)


class ImportedGroup(SQLModel, table=True):
    """Imported group links for coverage management."""

    id: Optional[int] = Field(default=None, primary_key=True)
    link: str = Field(index=True, unique=True)
    title: Optional[str] = Field(default=None)
    group_type: Optional[str] = Field(default=None, description="public/private/unknown")
    imported_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    last_checked_at: Optional[datetime] = Field(default=None)
    note: Optional[str] = Field(default=None)


class AccountJoinedGroup(SQLModel, table=True):
    """Snapshot of account -> groups it has joined."""

    id: Optional[int] = Field(default=None, primary_key=True)
    account_id: int = Field(index=True)
    link: str = Field(index=True)
    title: Optional[str] = Field(default=None)
    captured_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class AccountGroupStat(SQLModel, table=True):
    """Aggregated stats per account for joined groups."""

    id: Optional[int] = Field(default=None, primary_key=True)
    account_id: int = Field(index=True, unique=True)
    joined_count: int = Field(default=0)
    last_scanned_at: Optional[datetime] = Field(default=None)


class ContactEntry(TimestampMixin, table=True):
    """Address book entry per account."""

    id: Optional[int] = Field(default=None, primary_key=True)
    account_id: int = Field(index=True)
    phone: Optional[str] = Field(default=None, index=True)
    username: Optional[str] = Field(default=None, index=True)
    display_name: Optional[str] = Field(default=None)
    note: Optional[str] = Field(default=None)
    source: Optional[str] = Field(default=None, description="import/manual/sync")


class MentionTask(TimestampMixin, table=True):
    """Task definition for mention capture."""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(default="提及抓取", index=True)
    channels: str = Field(default="", description="换行分隔的频道/群链接")
    account_ids: Optional[str] = Field(default=None, description="CSV of account ids")
    poll_interval: int = Field(default=10, description="轮询间隔秒")
    poll_limit: int = Field(default=50, description="每次拉取条数")
    ignore_bots: bool = Field(default=True)
    username_dedup: bool = Field(default=False, description="是否按用户名去重")
    keywords: str = Field(default="", description="可选，空则抓全量；换行/逗号分隔")
    max_channels_per_round: int = Field(default=20, description="每轮处理频道上限")
    daily_window: str = Field(default="00:00-24:00", description="时间窗，例 08:00-22:00；相同视为全天")
    status: str = Field(default="running", index=True)


class MentionHit(TimestampMixin, table=True):
    """Record of mentions found."""

    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="mentiontask.id", index=True)
    channel_link: str = Field(index=True)
    message_id: Optional[int] = Field(default=None, index=True)
    mentioned: Optional[str] = Field(default=None, index=True)
    mentioned_id: Optional[int] = Field(default=None, index=True)
    sender_name: Optional[str] = Field(default=None)
    sender_id: Optional[int] = Field(default=None, index=True)
    text_excerpt: Optional[str] = Field(default=None)
    matched_keywords: Optional[str] = Field(default=None, description="命中的关键词，逗号分隔")
    hit_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class MentionProgress(SQLModel, table=True):
    """Track last seen message per mention task/channel."""

    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="mentiontask.id", index=True)
    channel_link: str = Field(index=True)
    last_message_id: int = Field(default=0)
    backfill_offset_id: int = Field(default=0, description="用于历史回溯的偏移 ID")
    backfill_done: bool = Field(default=False, description="历史回溯是否完成")


# Usage Tracking Models
class UsageLog(SQLModel, table=True):
    """Log entry for user operations and system usage."""
    
    __tablename__ = "usage_logs"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(index=True)
    username: str = Field(max_length=100, index=True)
    operation_type: str = Field(max_length=100, index=True)  # e.g., 'group_join', 'message_fetch'
    operation_name: str = Field(max_length=200)  # human-readable operation name
    
    # Operation details
    target_count: int = Field(default=0)  # number of targets (groups, users, etc.)
    success_count: int = Field(default=0)  # successful operations
    error_count: int = Field(default=0)  # failed operations
    
    # Timing information
    start_time: datetime = Field(default_factory=datetime.utcnow, index=True)
    end_time: Optional[datetime] = Field(default=None)
    duration_seconds: Optional[float] = Field(default=None)  # calculated duration
    
    # Additional metadata
    operation_metadata: Optional[str] = Field(default=None)  # JSON string for operation-specific data
    error_message: Optional[str] = Field(default=None)  # error details if operation failed
    
    # Resource usage
    accounts_used: int = Field(default=0)
    proxies_used: int = Field(default=0)
    api_calls_made: int = Field(default=0)
    
    # Status tracking
    status: str = Field(default="running", max_length=50, index=True)  # running, completed, failed, cancelled
    
    def __repr__(self):
        return f"<UsageLog(user={self.username}, operation={self.operation_type}, status={self.status})>"
    
    def calculate_duration(self):
        """Calculate and set duration if end_time is available."""
        if self.end_time and self.start_time:
            self.duration_seconds = (self.end_time - self.start_time).total_seconds()
    
    def mark_completed(self, success_count: int = 0, error_count: int = 0, metadata: dict = None):
        """Mark the operation as completed."""
        self.end_time = datetime.utcnow()
        self.success_count = success_count
        self.error_count = error_count
        self.status = "failed" if error_count > 0 and success_count == 0 else "completed"
        if metadata:
            import json
            existing = json.loads(self.operation_metadata) if self.operation_metadata else {}
            self.operation_metadata = json.dumps({**existing, **metadata})
        self.calculate_duration()
    
    def mark_failed(self, error_message: str, metadata: dict = None):
        """Mark the operation as failed."""
        self.end_time = datetime.utcnow()
        self.status = "failed"
        self.error_message = error_message
        if metadata:
            import json
            existing = json.loads(self.operation_metadata) if self.operation_metadata else {}
            self.operation_metadata = json.dumps({**existing, **metadata})
        self.calculate_duration()


class UserQuota(SQLModel, table=True):
    """User usage quotas and limits."""
    
    __tablename__ = "user_quotas"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(unique=True, index=True)
    username: str = Field(max_length=100, index=True)
    
    # Daily limits
    daily_api_calls_limit: int = Field(default=1000)
    daily_api_calls_used: int = Field(default=0)
    
    # Operation limits
    daily_group_joins_limit: int = Field(default=50)
    daily_group_joins_used: int = Field(default=0)
    
    daily_invites_limit: int = Field(default=100)
    daily_invites_used: int = Field(default=0)
    
    daily_messages_limit: int = Field(default=200)
    daily_messages_used: int = Field(default=0)
    
    # Reset tracking
    last_reset_date: datetime = Field(default_factory=datetime.utcnow)
    
    # Overall limits
    total_operations_limit: Optional[int] = Field(default=None)  # null = unlimited
    total_operations_used: int = Field(default=0)
    
    def __repr__(self):
        return f"<UserQuota(user={self.username}, api_calls={self.daily_api_calls_used}/{self.daily_api_calls_limit})>"
    
    def reset_daily_limits(self):
        """Reset daily usage counters."""
        self.daily_api_calls_used = 0
        self.daily_group_joins_used = 0
        self.daily_invites_used = 0
        self.daily_messages_used = 0
        self.last_reset_date = datetime.utcnow()
    
    def check_quota(self, operation_type: str, count: int = 1) -> tuple[bool, str]:
        """Check if user has quota for the operation."""
        # Check daily API calls
        if self.daily_api_calls_used + count > self.daily_api_calls_limit:
            return False, f"Daily API calls limit exceeded: {self.daily_api_calls_used}/{self.daily_api_calls_limit}"
        
        # Check operation-specific limits
        if operation_type in ["group_join", "group_leave"]:
            if self.daily_group_joins_used + count > self.daily_group_joins_limit:
                return False, f"Daily group operations limit exceeded: {self.daily_group_joins_used}/{self.daily_group_joins_limit}"
        
        elif operation_type in ["group_invite", "phone_invite"]:
            if self.daily_invites_used + count > self.daily_invites_limit:
                return False, f"Daily invites limit exceeded: {self.daily_invites_used}/{self.daily_invites_limit}"
        
        elif operation_type in ["message_fetch", "message_send"]:
            if self.daily_messages_used + count > self.daily_messages_limit:
                return False, f"Daily messages limit exceeded: {self.daily_messages_used}/{self.daily_messages_limit}"
        
        # Check total operations limit
        if self.total_operations_limit and self.total_operations_used + count > self.total_operations_limit:
            return False, f"Total operations limit exceeded: {self.total_operations_used}/{self.total_operations_limit}"
        
        return True, "Quota available"
    
    def consume_quota(self, operation_type: str, count: int = 1):
        """Consume quota for an operation."""
        self.daily_api_calls_used += count
        self.total_operations_used += count
        
        if operation_type in ["group_join", "group_leave"]:
            self.daily_group_joins_used += count
        elif operation_type in ["group_invite", "phone_invite"]:
            self.daily_invites_used += count
        elif operation_type in ["message_fetch", "message_send"]:
            self.daily_messages_used += count
