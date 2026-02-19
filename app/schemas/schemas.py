from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List
from datetime import datetime
from app.models.models import LeadStatus

class StateBase(BaseModel):
    code: str = Field(..., min_length=2, max_length=2)

class StateCreate(StateBase):
    pass

class StateRead(StateBase):
    model_config = ConfigDict(from_attributes=True)
    id: int

class StateUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=2, max_length=2)

class LoanOfficerBase(BaseModel):
    name: str
    daily_limit: int = Field(default=10, ge=0)
    is_active: bool = True
    manual_weight: float = Field(default=1.0, gt=0)
    is_default_fallback: bool = False

class LoanOfficerCreate(LoanOfficerBase):
    pass

class LoanOfficerUpdate(BaseModel):
    name: Optional[str] = None
    daily_limit: Optional[int] = Field(None, ge=0)
    is_active: Optional[bool] = None
    manual_weight: Optional[float] = Field(None, gt=0)
    is_default_fallback: Optional[bool] = None

class LoanOfficerRead(LoanOfficerBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    last_assigned_at: Optional[datetime]
    licensed_states: List[StateRead] = []

class LeadBase(BaseModel):
    customer_name: str
    phone_number: str
    state_code: str # We'll look up state_id by code

class LeadCreate(LeadBase):
    pass

class LeadRead(LeadBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    assigned_to_lo_id: Optional[int]
    status: LeadStatus
    created_at: datetime
