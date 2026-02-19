from sqlalchemy import String, Integer, DateTime, ForeignKey, Boolean, Float, Table, Column, text, Enum
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
import enum
from typing import List, Optional
from app.db.session import Base

class LeadStatus(str, enum.Enum):
    PENDING = "pending"
    ASSIGNED = "assigned"
    CONTACTED = "contacted"
    CONVERTED = "converted"
    CLOSED = "closed"

# Many-to-Many association table for LO and States
lo_licenses = Table(
    "lo_licenses",
    Base.metadata,
    Column("loan_officer_id", ForeignKey("loan_officers.id"), primary_key=True),
    Column("state_id", ForeignKey("states.id"), primary_key=True),
)

class State(Base):
    __tablename__ = "states"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(2), unique=True, index=True)

class LoanOfficer(Base):
    __tablename__ = "loan_officers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    daily_limit: Mapped[int] = mapped_column(default=10)
    last_assigned_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    manual_weight: Mapped[float] = mapped_column(Float, default=1.0)
    is_default_fallback: Mapped[bool] = mapped_column(Boolean, default=False)

    # Relationships
    licensed_states: Mapped[List[State]] = relationship(secondary=lo_licenses)
    assigned_leads: Mapped[List["Lead"]] = relationship(back_populates="assigned_to")

class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_name: Mapped[str] = mapped_column(String(100))
    phone_number: Mapped[str] = mapped_column(String(20), index=True)
    state_id: Mapped[int] = mapped_column(ForeignKey("states.id"), index=True)
    assigned_to_lo_id: Mapped[Optional[int]] = mapped_column(ForeignKey("loan_officers.id"), nullable=True, index=True)
    status: Mapped[LeadStatus] = mapped_column(
        Enum(LeadStatus, values_callable=lambda obj: [e.value for e in obj]), 
        default=LeadStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), 
        server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
        index=True
    )

    # Relationships
    state: Mapped[State] = relationship()
    assigned_to: Mapped[Optional[LoanOfficer]] = relationship(back_populates="assigned_leads")
