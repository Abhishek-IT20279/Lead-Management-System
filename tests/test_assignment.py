import pytest
from app.models.models import State, LoanOfficer
from app.services.assignment import AssignmentService
from datetime import datetime

@pytest.mark.asyncio
async def test_round_robin_assignment(db_session):
    # Setup: 2 LOs in CA
    ca = State(code="CA")
    db_session.add(ca)
    await db_session.commit()
    await db_session.refresh(ca)

    lo1 = LoanOfficer(name="LO 1", daily_limit=10, manual_weight=1.0)
    lo2 = LoanOfficer(name="LO 2", daily_limit=10, manual_weight=1.0)
    lo1.licensed_states.append(ca)
    lo2.licensed_states.append(ca)
    db_session.add_all([lo1, lo2])
    await db_session.commit()

    # Assignment 1: Should pick LO 1 or LO 2 (both have None last_assigned_at)
    lead1 = await AssignmentService.assign_lead(db_session, "John", "123", "CA")
    assert lead1 is not None
    assert lead1.assigned_to_lo_id in [lo1.id, lo2.id]

    # Assignment 2: Should pick the OTHER one
    lead2 = await AssignmentService.assign_lead(db_session, "Jane", "456", "CA")
    assert lead2 is not None
    assert lead2.assigned_to_lo_id != lead1.assigned_to_lo_id

@pytest.mark.asyncio
async def test_daily_limit_reached(db_session):
    # Setup: 2 LOs in TX
    tx = State(code="TX")
    db_session.add(tx)
    await db_session.commit()
    await db_session.refresh(tx)

    # LO 1 has limit 1, weight 1
    lo1 = LoanOfficer(name="Limited LO", daily_limit=1, is_active=True, manual_weight=1.0)
    # LO 2 has limit 10, but weight 0 (so won't be picked in Phase 2)
    lo2 = LoanOfficer(name="Weightless LO", daily_limit=10, is_active=True, manual_weight=0.0)
    
    lo1.licensed_states.append(tx)
    lo2.licensed_states.append(tx)
    db_session.add_all([lo1, lo2])
    await db_session.commit()

    # 1st lead: Should go to LO 1 (Phase 1)
    lead1 = await AssignmentService.assign_lead(db_session, "L1", "1", "TX")
    assert lead1 is not None
    assert lead1.assigned_to_lo_id == lo1.id

    # 2nd lead: LO 1 hit limit. Phase 1 picks LO 2 (under limit).
    lead2 = await AssignmentService.assign_lead(db_session, "L2", "2", "TX")
    assert lead2 is not None
    assert lead2.assigned_to_lo_id == lo2.id

    # 3rd lead: BOTH LO 1 and LO 2 are considered (if LO 2's limit was also 1).
    # Let's set LO 2's limit to 1 as well.
    lo2.daily_limit = 1
    await db_session.commit()
    
    # Now both are at limit. Phase 2 should pick LO 1 because lo2 has weight 0.
    lead3 = await AssignmentService.assign_lead(db_session, "L3", "3", "TX")
    assert lead3 is not None
    assert lead3.assigned_to_lo_id == lo1.id # Phase 2 picks lo1 (weight 1.0 vs 0.0)
