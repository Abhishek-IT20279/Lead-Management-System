import random
from datetime import datetime, date, timezone
from typing import Optional, List
from sqlalchemy import select, and_, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.models.models import LoanOfficer, Lead, State, lo_licenses
import structlog

logger = structlog.get_logger()

class AssignmentService:
    @staticmethod
    async def get_eligible_loan_officers(db: AsyncSession, state_code: str) -> List[LoanOfficer]:
        """
        Filter LOs who are:
        1. Licensed in the state
        2. Active (is_active=True)
        """
        query = (
            select(LoanOfficer)
            .join(lo_licenses)
            .join(State)
            .where(
                and_(
                    State.code == state_code,
                    LoanOfficer.is_active == True
                )
            )
            .options(selectinload(LoanOfficer.assigned_leads))
        )
        result = await db.execute(query)
        return list(result.scalars().all())

    @staticmethod
    async def get_daily_count(db: AsyncSession, lo_id: int) -> int:
        """Count leads assigned to an LO today."""
        today_start = datetime.combine(date.today(), datetime.min.time(), tzinfo=timezone.utc)
        query = select(func.count(Lead.id)).where(
            and_(
                Lead.assigned_to_lo_id == lo_id,
                Lead.created_at >= today_start
            )
        )
        result = await db.execute(query)
        return result.scalar() or 0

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

        # 3. Get all licensed & active LOs
        eligible_los = await cls.get_eligible_loan_officers(db, state_code)
        if not eligible_los:
            logger.warning("no_eligible_los", state_code=state_code)
            return None

        # 3. Phase 1: Round-Robin (Under Limit)
        candidates_under_limit = []
        for lo in eligible_los:
            count = await cls.get_daily_count(db, lo.id)
            if count < lo.daily_limit:
                candidates_under_limit.append(lo)

        selected_lo = None
        if candidates_under_limit:
            # Sort by last_assigned_at (Round Robin)
            # Use a very old datetime if last_assigned_at is None
            min_dt = datetime(1970, 1, 1, tzinfo=timezone.utc)
            candidates_under_limit.sort(key=lambda x: x.last_assigned_at or min_dt)
            selected_lo = candidates_under_limit[0]
            logger.info("phase_1_assignment", lo_name=selected_lo.name, lo_id=selected_lo.id)
        else:
            # 4. Phase 2: Weighted Fallback
            logger.info("phase_2_triggered", state_code=state_code)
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

        # 5. Create Lead and Update LO
        new_lead = Lead(
            customer_name=customer_name,
            phone_number=phone_number,
            state_id=state.id,
            assigned_to_lo_id=selected_lo.id,
            status="assigned",
            created_at=datetime.now(timezone.utc)
        )
        
        # Update LO last_assigned_at
        selected_lo.last_assigned_at = datetime.now(timezone.utc)
        
        db.add(new_lead)
        await db.commit()
        await db.refresh(new_lead)
        
        return new_lead
