import pytest
import pytest_asyncio
from app.models.models import State, LoanOfficer, Lead, LeadStatus
from app.services.assignment import AssignmentService
from datetime import datetime, timezone


# ─── Test 1: Equalization Round-Robin ───
@pytest.mark.asyncio
async def test_equalization_round_robin(db_session):
    """LO with fewer leads gets priority until counts equalize."""
    ca = State(code="CA")
    db_session.add(ca)
    await db_session.commit()
    await db_session.refresh(ca)

    lo_a = LoanOfficer(name="LO A", daily_limit=10, manual_weight=1.0)
    lo_b = LoanOfficer(name="LO B", daily_limit=10, manual_weight=1.0)
    lo_a.licensed_states.append(ca)
    lo_b.licensed_states.append(ca)
    db_session.add_all([lo_a, lo_b])
    await db_session.commit()

    # Give LO B 3 existing leads, LO A has 0
    for i in range(3):
        lead = Lead(
            customer_name=f"Existing {i}", phone_number=f"pre-{i}",
            state_id=ca.id, assigned_to_lo_id=lo_b.id,
            status=LeadStatus.ASSIGNED, created_at=datetime.now(timezone.utc)
        )
        db_session.add(lead)
    await db_session.commit()

    # Next 3 leads should ALL go to LO A to equalize (A:0→3, B:3)
    assigned_to_a = 0
    for i in range(3):
        lead = await AssignmentService.assign_lead(db_session, f"New {i}", f"new-{i}", "CA")
        assert lead is not None
        if lead.assigned_to_lo_id == lo_a.id:
            assigned_to_a += 1

    assert assigned_to_a == 3, "All 3 leads should go to LO A to equalize counts"


# ─── Test 2: Equalization Then Alternating ───
@pytest.mark.asyncio
async def test_equalization_then_alternating(db_session):
    """After equalization, leads alternate evenly."""
    tx = State(code="TX")
    db_session.add(tx)
    await db_session.commit()
    await db_session.refresh(tx)

    lo_a = LoanOfficer(name="LO A", daily_limit=10, manual_weight=1.0)
    lo_b = LoanOfficer(name="LO B", daily_limit=10, manual_weight=1.0)
    lo_a.licensed_states.append(tx)
    lo_b.licensed_states.append(tx)
    db_session.add_all([lo_a, lo_b])
    await db_session.commit()

    # Both start at 0, so they should alternate
    assignments = []
    for i in range(4):
        lead = await AssignmentService.assign_lead(db_session, f"Alt {i}", f"alt-{i}", "TX")
        assert lead is not None
        assignments.append(lead.assigned_to_lo_id)

    # Each LO should get exactly 2
    assert assignments.count(lo_a.id) == 2
    assert assignments.count(lo_b.id) == 2


# ─── Test 3: Deterministic Weighted Distribution ───
@pytest.mark.asyncio
async def test_deterministic_weighted_distribution(db_session):
    """Weight 3 LO gets 3x leads vs weight 1 LO (deterministic pattern)."""
    fl = State(code="FL")
    db_session.add(fl)
    await db_session.commit()
    await db_session.refresh(fl)

    # Both LOs at daily_limit=1 to force Phase 2
    lo_heavy = LoanOfficer(name="Heavy", daily_limit=1, manual_weight=3.0)
    lo_light = LoanOfficer(name="Light", daily_limit=1, manual_weight=1.0)
    lo_heavy.licensed_states.append(fl)
    lo_light.licensed_states.append(fl)
    db_session.add_all([lo_heavy, lo_light])
    await db_session.commit()

    # Give each 1 lead to fill Phase 1
    lead_h = Lead(
        customer_name="Pre H", phone_number="pre-h",
        state_id=fl.id, assigned_to_lo_id=lo_heavy.id,
        status=LeadStatus.ASSIGNED, created_at=datetime.now(timezone.utc)
    )
    lead_l = Lead(
        customer_name="Pre L", phone_number="pre-l",
        state_id=fl.id, assigned_to_lo_id=lo_light.id,
        status=LeadStatus.ASSIGNED, created_at=datetime.now(timezone.utc)
    )
    db_session.add_all([lead_h, lead_l])
    await db_session.commit()

    # Now both are at limit. Phase 2 kicks in.
    # With weight 3 vs 1, over 4 leads: Heavy should get 3, Light should get 1
    assignments = []
    for i in range(4):
        lead = await AssignmentService.assign_lead(db_session, f"W {i}", f"w-{i}", "FL")
        assert lead is not None
        assignments.append(lead.assigned_to_lo_id)

    heavy_count = assignments.count(lo_heavy.id)
    light_count = assignments.count(lo_light.id)
    assert heavy_count == 3, f"Heavy (weight 3) should get 3 leads, got {heavy_count}"
    assert light_count == 1, f"Light (weight 1) should get 1 lead, got {light_count}"


# ─── Test 4: Inactive LO Fallback ───
@pytest.mark.asyncio
async def test_inactive_lo_fallback(db_session):
    """If all LOs for a state are inactive, leads still get assigned to them."""
    ny = State(code="NY")
    db_session.add(ny)
    await db_session.commit()
    await db_session.refresh(ny)

    lo_inactive = LoanOfficer(name="Inactive LO", daily_limit=10, is_active=False, manual_weight=1.0)
    lo_inactive.licensed_states.append(ny)
    db_session.add(lo_inactive)
    await db_session.commit()

    lead = await AssignmentService.assign_lead(db_session, "NY Customer", "555-ny", "NY")
    assert lead is not None
    assert lead.assigned_to_lo_id == lo_inactive.id


# ─── Test 5: Single Inactive LO Has No Limit ───
@pytest.mark.asyncio
async def test_single_inactive_lo_no_limit(db_session):
    """A single inactive LO should have no daily limit."""
    va = State(code="VA")
    db_session.add(va)
    await db_session.commit()
    await db_session.refresh(va)

    lo = LoanOfficer(name="Solo Inactive", daily_limit=1, is_active=False, manual_weight=1.0)
    lo.licensed_states.append(va)
    db_session.add(lo)
    await db_session.commit()

    # Assign 3 leads even though daily_limit is 1
    for i in range(3):
        lead = await AssignmentService.assign_lead(db_session, f"VA Lead {i}", f"va-{i}", "VA")
        assert lead is not None
        assert lead.assigned_to_lo_id == lo.id


# ─── Test 6: Default Fallback LO ───
@pytest.mark.asyncio
async def test_default_fallback_lo(db_session):
    """Unlicensed state routes to default fallback LO."""
    # Create a state with NO licensed LOs
    wv = State(code="WV")
    db_session.add(wv)
    await db_session.commit()

    # Create a default fallback LO (not licensed for WV)
    fallback = LoanOfficer(
        name="Fallback LO", daily_limit=100, is_active=True,
        manual_weight=1.0, is_default_fallback=True
    )
    db_session.add(fallback)
    await db_session.commit()

    lead = await AssignmentService.assign_lead(db_session, "WV Customer", "555-wv", "WV")
    assert lead is not None
    assert lead.assigned_to_lo_id == fallback.id


# ─── Test 7: Default Fallback NOT Used When Active LOs Exist ───
@pytest.mark.asyncio
async def test_default_fallback_not_used_when_active_exists(db_session):
    """Default LO is skipped when active LOs are available."""
    co = State(code="CO")
    db_session.add(co)
    await db_session.commit()
    await db_session.refresh(co)

    active_lo = LoanOfficer(name="Active LO", daily_limit=10, is_active=True, manual_weight=1.0)
    active_lo.licensed_states.append(co)
    db_session.add(active_lo)

    fallback = LoanOfficer(
        name="Fallback", daily_limit=100, is_active=True,
        manual_weight=1.0, is_default_fallback=True
    )
    db_session.add(fallback)
    await db_session.commit()

    lead = await AssignmentService.assign_lead(db_session, "CO Customer", "555-co", "CO")
    assert lead is not None
    assert lead.assigned_to_lo_id == active_lo.id  # NOT the fallback


# ─── Test 8: Duplicate Prevention ───
@pytest.mark.asyncio
async def test_duplicate_prevention(db_session):
    """Same lead (name+phone+state) is blocked."""
    az = State(code="AZ")
    db_session.add(az)
    await db_session.commit()
    await db_session.refresh(az)

    lo = LoanOfficer(name="AZ LO", daily_limit=10, manual_weight=1.0)
    lo.licensed_states.append(az)
    db_session.add(lo)
    await db_session.commit()

    lead1 = await AssignmentService.assign_lead(db_session, "Dup Test", "555-dup", "AZ")
    assert lead1 is not None

    lead2 = await AssignmentService.assign_lead(db_session, "Dup Test", "555-dup", "AZ")
    assert lead2 == "DUPLICATE"
