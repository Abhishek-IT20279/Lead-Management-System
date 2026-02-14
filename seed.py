import asyncio
import os
from datetime import datetime, timezone, timedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from app.db.session import Base
from app.models.models import State, LoanOfficer

# Use localhost if running outside docker, otherwise use the env var
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/lead_db")

async def seed_data():
    engine = create_async_engine(DATABASE_URL, echo=True)
    
    # Wait for DB to be ready
    retries = 5
    while retries > 0:
        try:
            async with engine.connect() as conn:
                await conn.execute(select(1))
                break
        except Exception as e:
            print(f"Waiting for database... ({retries} retries left)")
            await asyncio.sleep(2)
            retries -= 1
    
    if retries == 0:
        print("Could not connect to database.")
        return

    async_session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async with engine.begin() as conn:
        # Create tables if they don't exist
        await conn.run_sync(Base.metadata.create_all)

    async with async_session() as session:
        # 1. Add States
        state_codes = ["CA", "TX", "NY", "FL", "IL"]
        states = {}
        for code in state_codes:
            stmt = select(State).where(State.code == code)
            result = await session.execute(stmt)
            existing = result.scalar_one_or_none()
            if not existing:
                state = State(code=code)
                session.add(state)
                states[code] = state
            else:
                states[code] = existing
        
        await session.commit()
        for code in states:
            await session.refresh(states[code])

        # 2. Add Loan Officers
        lo_data = [
            {
                "name": "Alice Rodriguez",
                "states": ["CA", "TX"],
                "weight": 2.0,
                "limit": 10,
                "last_assigned": datetime.now(timezone.utc) - timedelta(hours=2)
            },
            {
                "name": "Bob Miller",
                "states": ["TX", "FL"],
                "weight": 1.0,
                "limit": 10,
                "last_assigned": datetime.now(timezone.utc) - timedelta(hours=1)
            },
            {
                "name": "Charlie Dean",
                "states": ["NY", "IL"],
                "weight": 1.0,
                "limit": 1, # Small limit for testing Phase 2
                "last_assigned": datetime.now(timezone.utc) - timedelta(minutes=30)
            },
            {
                "name": "Diana Prince",
                "states": ["CA", "FL", "NY"],
                "weight": 1.5,
                "limit": 10,
                "last_assigned": None
            }
        ]

        for data in lo_data:
            stmt = select(LoanOfficer).where(LoanOfficer.name == data["name"])
            result = await session.execute(stmt)
            if not result.scalar_one_or_none():
                lo = LoanOfficer(
                    name=data["name"],
                    manual_weight=data["weight"],
                    daily_limit=data["limit"],
                    last_assigned_at=data["last_assigned"]
                )
                # Link states
                for code in data["states"]:
                    lo.licensed_states.append(states[code])
                session.add(lo)
        
        await session.commit()
        print("✅ Database successfully seeded with States and Loan Officers!")

    await engine.dispose()

if __name__ == "__main__":
    asyncio.run(seed_data())
