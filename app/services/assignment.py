from datetime import datetime, date, timezone
from typing import Optional, List, Tuple
from sqlalchemy import select, and_, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.models import LoanOfficer, Lead, State, lo_licenses, LeadStatus
import structlog

logger = structlog.get_logger()


class AssignmentService:
    @staticmethod
    async def _get_licensed_officers_with_counts(
        db: AsyncSession, state_code: str, active_only: bool = True
    ) -> List[Tuple[LoanOfficer, int]]:
        """
        Fetch LOs licensed in a state with their daily lead counts.
        If active_only=True, only return active, non-fallback LOs.
        If active_only=False, return inactive LOs (excluding default fallback).
        """
        today_start = datetime.combine(date.today(), datetime.min.time(), tzinfo=timezone.utc)

        count_subquery = (
            select(Lead.assigned_to_lo_id, func.count(Lead.id).label("daily_count"))
            .where(Lead.created_at >= today_start)
            .group_by(Lead.assigned_to_lo_id)
            .subquery()
        )

        filters = [
            State.code == state_code,
            LoanOfficer.is_default_fallback == False,  # Never include fallback LO here
        ]
        if active_only:
            filters.append(LoanOfficer.is_active == True)
        else:
            filters.append(LoanOfficer.is_active == False)

        query = (
            select(LoanOfficer, func.coalesce(count_subquery.c.daily_count, 0))
            .outerjoin(count_subquery, LoanOfficer.id == count_subquery.c.assigned_to_lo_id)
            .join(lo_licenses)
            .join(State)
            .where(and_(*filters))
        )

        result = await db.execute(query)
        return list(result.all())

    @staticmethod
    async def _get_default_fallback_lo(db: AsyncSession) -> Optional[LoanOfficer]:
        """Get the default fallback LO."""
        query = select(LoanOfficer).where(LoanOfficer.is_default_fallback == True)
        result = await db.execute(query)
        return result.scalar_one_or_none()

    @staticmethod
    def _select_by_equalization(
        candidates: List[Tuple[LoanOfficer, int]], respect_limit: bool = True
    ) -> Optional[LoanOfficer]:
        """
        Phase 1: Equalization Round-Robin.
        Pick the LO with the lowest daily count first to equalize.
        Ties broken by last_assigned_at (oldest first, None = never assigned = highest priority).
        
        If respect_limit=True, only consider LOs under their daily_limit.
        If respect_limit=False (single inactive LO), skip limit check.
        """
        if respect_limit:
            under_limit = [(lo, count) for lo, count in candidates if count < lo.daily_limit]
        else:
            under_limit = candidates

        if not under_limit:
            return None

        min_dt = datetime(1970, 1, 1, tzinfo=timezone.utc)
        under_limit.sort(key=lambda x: (x[1], x[0].last_assigned_at or min_dt))
        return under_limit[0][0]

    @staticmethod
    def _select_by_deterministic_weight(
        candidates: List[Tuple[LoanOfficer, int]]
    ) -> Optional[LoanOfficer]:
        """
        Phase 2: Deterministic Weighted Distribution.
        Pick the LO with the lowest (current_count / weight) ratio.
        For Weight 2 vs Weight 1: produces A→A→B→A→A→B pattern.
        Ties broken by last_assigned_at (oldest first).
        """
        if not candidates:
            return None

        min_dt = datetime(1970, 1, 1, tzinfo=timezone.utc)
        # Calculate the ratio: count / weight. Lower ratio = should get next lead.
        candidates.sort(
            key=lambda x: (
                x[1] / x[0].manual_weight if x[0].manual_weight > 0 else float('inf'),
                x[0].last_assigned_at or min_dt
            )
        )
        return candidates[0][0]

    @classmethod
    async def _assign_from_pool(
        cls, candidates: List[Tuple[LoanOfficer, int]], state_code: str
    ) -> Optional[LoanOfficer]:
        """
        Try Phase 1 (equalization), then Phase 2 (deterministic weighted).
        For a single-LO pool, skip limit enforcement.
        """
        single_lo = len(candidates) == 1
        respect_limit = not single_lo  # Single LO = no limit

        # Phase 1: Equalization Round-Robin
        selected = cls._select_by_equalization(candidates, respect_limit=respect_limit)
        if selected:
            logger.info("phase_1_assignment", lo_name=selected.name, lo_id=selected.id,
                        state_code=state_code)
            return selected

        # Phase 2: Deterministic Weighted Fallback
        logger.info("phase_2_triggered", state_code=state_code)
        selected = cls._select_by_deterministic_weight(candidates)
        if selected:
            logger.info("phase_2_assignment", lo_name=selected.name, lo_id=selected.id,
                        state_code=state_code)
        return selected

    @classmethod
    async def assign_lead(
        cls, db: AsyncSession, customer_name: str, phone_number: str, state_code: str
    ) -> Optional[Lead]:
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

        # 3. Try ACTIVE LOs first
        active_los = await cls._get_licensed_officers_with_counts(db, state_code, active_only=True)
        selected_lo = None

        if active_los:
            selected_lo = await cls._assign_from_pool(active_los, state_code)

        # 4. If no active LOs could take it, try INACTIVE LOs
        if not selected_lo:
            inactive_los = await cls._get_licensed_officers_with_counts(db, state_code, active_only=False)
            if inactive_los:
                logger.info("inactive_fallback_triggered", state_code=state_code)
                selected_lo = await cls._assign_from_pool(inactive_los, state_code)

        # 5. If still no LO, try the default fallback LO
        if not selected_lo:
            fallback_lo = await cls._get_default_fallback_lo(db)
            if fallback_lo:
                logger.info("default_fallback_triggered", state_code=state_code,
                            lo_name=fallback_lo.name)
                selected_lo = fallback_lo
            else:
                logger.error("no_lo_available", state_code=state_code)
                return None

        # 6. Concurrency Control: Lock the LO record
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
        locked_lo.last_assigned_at = datetime.now(timezone.utc)

        db.add(new_lead)
        await db.commit()
        await db.refresh(new_lead)

        return new_lead
