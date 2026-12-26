from datetime import datetime, timezone
from zoneinfo import ZoneInfo


class Clock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def business_date(self):
        return self.now().astimezone(ZoneInfo("Asia/Kolkata")).date()


class FixedClock(Clock):
    def __init__(self, instant: datetime):
        self.instant = instant

    def now(self) -> datetime:
        return self.instant
