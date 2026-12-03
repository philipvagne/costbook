from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AppInfo(Base):
    """A tiny key/value table. It only exists so M0 can prove migrations work."""

    __tablename__ = "app_info"

    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]
