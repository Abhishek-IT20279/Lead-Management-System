from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.schemas.schemas import (
    LeadCreate, LeadRead, 
    LoanOfficerRead, LoanOfficerCreate, LoanOfficerUpdate,
    StateRead, StateCreate, StateUpdate
)
from app.models.models import LoanOfficer, State, Lead
from app.services.assignment import AssignmentService
from typing import List
from sqlalchemy import select, delete
import structlog

logger = structlog.get_logger()
app = FastAPI(title="Lead Management System", version="1.0.0")

@app.post("/v1/leads", response_model=LeadRead, status_code=status.HTTP_201_CREATED)
async def create_lead(lead_in: LeadCreate, db: AsyncSession = Depends(get_db)):
    """Create and assign a lead."""
    lead = await AssignmentService.assign_lead(
        db, 
        customer_name=lead_in.customer_name,
        phone_number=lead_in.phone_number,
        state_code=lead_in.state_code
    )
    if lead == "DUPLICATE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A lead with this name and phone number already exists for this state."
        )
    if not lead:
        logger.error("lead_assignment_failed", lead_in=lead_in.model_dump())
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No eligible Loan Officer found for assignment."
        )
    
    # Map model to schema (including state_code)
    return LeadRead(
        id=lead.id,
        customer_name=lead.customer_name,
        phone_number=lead.phone_number,
        state_code=lead_in.state_code,
        assigned_to_lo_id=lead.assigned_to_lo_id,
        status=lead.status,
        created_at=lead.created_at
    )

@app.get("/v1/loan-officers", response_model=List[LoanOfficerRead])
async def list_loan_officers(db: AsyncSession = Depends(get_db)):
    """List all Loan Officers."""
    from sqlalchemy.orm import selectinload
    result = await db.execute(select(LoanOfficer).options(selectinload(LoanOfficer.licensed_states)))
    return result.scalars().all()

@app.post("/v1/loan-officers", response_model=LoanOfficerRead, status_code=status.HTTP_201_CREATED)
async def create_loan_officer(lo_in: LoanOfficerCreate, db: AsyncSession = Depends(get_db)):
    """Create a new Loan Officer."""
    from sqlalchemy.orm import selectinload
    lo = LoanOfficer(**lo_in.model_dump())
    db.add(lo)
    await db.commit()
    # Eagerly load relationships after commit
    stmt = select(LoanOfficer).where(LoanOfficer.id == lo.id).options(selectinload(LoanOfficer.licensed_states))
    result = await db.execute(stmt)
    return result.scalar_one()

@app.put("/v1/loan-officers/{lo_id}", response_model=LoanOfficerRead)
async def update_loan_officer(lo_id: int, lo_in: LoanOfficerUpdate, db: AsyncSession = Depends(get_db)):
    """Update a Loan Officer."""
    from sqlalchemy.orm import selectinload
    lo = await db.get(LoanOfficer, lo_id, options=[selectinload(LoanOfficer.licensed_states)])
    if not lo:
        raise HTTPException(status_code=404, detail="Loan Officer not found")
    
    update_data = lo_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(lo, field, value)
    
    await db.commit()
    await db.refresh(lo)
    return lo

@app.delete("/v1/loan-officers/{lo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_loan_officer(lo_id: int, db: AsyncSession = Depends(get_db)):
    """Delete a Loan Officer."""
    lo = await db.get(LoanOfficer, lo_id)
    if not lo:
        raise HTTPException(status_code=404, detail="Loan Officer not found")
    await db.delete(lo)
    await db.commit()
    return None

# --- State Endpoints ---

@app.get("/v1/states", response_model=List[StateRead])
async def list_states(db: AsyncSession = Depends(get_db)):
    """List all States."""
    result = await db.execute(select(State))
    return result.scalars().all()

@app.post("/v1/states", response_model=StateRead, status_code=status.HTTP_201_CREATED)
async def create_state(state_in: StateCreate, db: AsyncSession = Depends(get_db)):
    """Create a new State."""
    # Check if code already exists
    existing = await db.execute(select(State).where(State.code == state_in.code))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="State code already exists")
    
    state = State(**state_in.model_dump())
    db.add(state)
    await db.commit()
    await db.refresh(state)
    return state

@app.delete("/v1/states/{state_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_state(state_id: int, db: AsyncSession = Depends(get_db)):
    """Delete a State."""
    state = await db.get(State, state_id)
    if not state:
        raise HTTPException(status_code=404, detail="State not found")
    await db.delete(state)
    await db.commit()
    return None

# --- Linking Endpoints ---

@app.post("/v1/loan-officers/{lo_id}/states/{state_id}", response_model=LoanOfficerRead)
async def link_state_to_lo(lo_id: int, state_id: int, db: AsyncSession = Depends(get_db)):
    """Add a licensed state to a Loan Officer."""
    from sqlalchemy.orm import selectinload
    lo = await db.get(LoanOfficer, lo_id, options=[selectinload(LoanOfficer.licensed_states)])
    state = await db.get(State, state_id)
    
    if not lo: raise HTTPException(status_code=404, detail="Loan Officer not found")
    if not state: raise HTTPException(status_code=404, detail="State not found")
    
    if state not in lo.licensed_states:
        lo.licensed_states.append(state)
        await db.commit()
        await db.refresh(lo)
    
    return lo

@app.delete("/v1/loan-officers/{lo_id}/states/{state_id}", response_model=LoanOfficerRead)
async def unlink_state_from_lo(lo_id: int, state_id: int, db: AsyncSession = Depends(get_db)):
    """Remove a licensed state from a Loan Officer."""
    from sqlalchemy.orm import selectinload
    lo = await db.get(LoanOfficer, lo_id, options=[selectinload(LoanOfficer.licensed_states)])
    state = await db.get(State, state_id)
    
    if not lo: raise HTTPException(status_code=404, detail="Loan Officer not found")
    if not state: raise HTTPException(status_code=404, detail="State not found")
    
    if state in lo.licensed_states:
        lo.licensed_states.remove(state)
        await db.commit()
        await db.refresh(lo)
    
    return lo

@app.get("/v1/leads", response_model=List[LeadRead])
async def list_leads(db: AsyncSession = Depends(get_db)):
    """List all Leads."""
    from sqlalchemy import select
    from app.models.models import Lead, State
    # Join with State to get the code
    result = await db.execute(
        select(Lead, State.code)
        .join(State, Lead.state_id == State.id)
    )
    
    leads = []
    for row in result:
        lead, state_code = row
        leads.append(LeadRead(
            id=lead.id,
            customer_name=lead.customer_name,
            phone_number=lead.phone_number,
            state_code=state_code,
            assigned_to_lo_id=lead.assigned_to_lo_id,
            status=lead.status,
            created_at=lead.created_at
        ))
    return leads

@app.get("/")
async def health_check():
    return {"status": "ok", "service": "Lead Management System"}
