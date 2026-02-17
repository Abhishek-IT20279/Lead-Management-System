import random
from datetime import datetime, date, timezone
from typing import Optional, List
from sqlalchemy import select, and_, func, outerjoin
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.models.models import LoanOfficer, Lead, State, lo_licenses, LeadStatus
import structlog

logger = structlog.get_logger()

class AssignmentService:
    @staticmethod
    async def get_eligible_loan_officers_with_counts(db: AsyncSession, state_code: str) -> List[tuple[LoanOfficer, int]]:
        """
        Filter LOs who are licensed in the state and active.
        Returns a list of tuples (LoanOfficer, daily_lead_count).
        Uses a single query to avoid N+1 issues.
        """
        today_start = datetime.combine(date.today(), datetime.min.time(), tzinfo=timezone.utc)
        
        # Subquery to get lead counts for today
        count_subquery = (
            select(Lead.assigned_to_lo_id, func.count(Lead.id).label("daily_count"))
            .where(Lead.created_at >= today_start)
            .group_by(Lead.assigned_to_lo_id)
            .subquery()
        )

        query = (
            select(LoanOfficer, func.coalesce(count_subquery.c.daily_count, 0))
            .outerjoin(count_subquery, LoanOfficer.id == count_subquery.c.assigned_to_lo_id)
            .join(lo_licenses)
            .join(State)
            .where(
                and_(
                    State.code == state_code,
                    LoanOfficer.is_active == True
                )
            )
        )
        
        result = await db.execute(query)
        return list(result.all())

    @classmethod
    async def assign_lead(cls, db: AsyncSession, customer_name: str, phone_number: str, state_code: str) -> Optional[Lead]:
        # 1. Get state
        state_query = select(State).where(State.code == state_code)
        state_result = await db.execute(state_query)
        state = state_result.scalar_one_or_none()
        if not state:
            logger.error("state_not_found", state_code=state_code)
            return None

        # 2. Duplicate Check
        duplicate_query = select(Lead).where(
            and_(
                Lead.customer_name == customer_name,
                Lead.phone_number == phone_number,
                Lead.state_id == state.id
            )
        )
        duplicate_result = await db.execute(duplicate_query)
        if duplicate_result.first():
            logger.warning("duplicate_lead_ignored", name=customer_name, phone=phone_number)
            return "DUPLICATE"

        # 3. Get all licensed & active LOs with their current daily counts
        eligible_los_data = await cls.get_eligible_loan_officers_with_counts(db, state_code)
        if not eligible_los_data:
            logger.warning("no_eligible_los", state_code=state_code)
            return None

        # 4. Phase 1: Round-Robin (Under Limit)
        candidates_under_limit = [
            (lo, count) for lo, count in eligible_los_data if count < lo.daily_limit
        ]

        selected_lo = None
        if candidates_under_limit:
            # Sort by last_assigned_at (Round Robin)
            # Use a very old datetime if last_assigned_at is None
            min_dt = datetime(1970, 1, 1, tzinfo=timezone.utc)
            candidates_under_limit.sort(key=lambda x: x[0].last_assigned_at or min_dt)
            selected_lo = candidates_under_limit[0][0]
            logger.info("phase_1_assignment", lo_name=selected_lo.name, lo_id=selected_lo.id)
        else:
            # 5. Phase 2: Weighted Fallback
            logger.info("phase_2_triggered", state_code=state_code)
            # Use all eligible LOs for Phase 2
            eligible_los = [data[0] for data in eligible_los_data]
            total_weight = sum(lo.manual_weight for lo in eligible_los)
            if total_weight > 0:
                selection = random.uniform(0, total_weight)
                current = 0
                for lo in eligible_los:
                    current += lo.manual_weight
                    if selection <= current:
                        selected_lo = lo
                        break
            
            if selected_lo:
                logger.info("phase_2_assignment", lo_name=selected_lo.name, lo_id=selected_lo.id)

        if not selected_lo:
            return None

        # 6. Concurrency Control: Lock the LO record and re-verify capacity if needed
        # We fetch the LO again with a lock
        lock_query = select(LoanOfficer).where(LoanOfficer.id == selected_lo.id).with_for_update()
        lock_result = await db.execute(lock_query)
        locked_lo = lock_result.scalar_one()

        # 7. Create Lead and Update LO
        new_lead = Lead(
            customer_name=customer_name,
            phone_number=phone_number,
            state_id=state.id,
            assigned_to_lo_id=locked_lo.id,
            status=LeadStatus.ASSIGNED,
            created_at=datetime.now(timezone.utc)
        )
        
        # Update LO last_assigned_at
        locked_lo.last_assigned_at = datetime.now(timezone.utc)
        
        db.add(new_lead)
        await db.commit()
        await db.refresh(new_lead)
        
        return new_lead
