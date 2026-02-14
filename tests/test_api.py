import pytest
from httpx import AsyncClient

@pytest.mark.asyncio
async def test_create_lead_api(client: AsyncClient, db_session):
    # Setup data
    from app.models.models import State, LoanOfficer
    ny = State(code="NY")
    db_session.add(ny)
    await db_session.commit()
    await db_session.refresh(ny)

    lo = LoanOfficer(name="NY Agent")
    lo.licensed_states.append(ny)
    db_session.add(lo)
    await db_session.commit()

    response = await client.post(
        "/v1/leads",
        json={
            "customer_name": "Test User",
            "phone_number": "555-0199",
            "state_code": "NY"
        }
    )
    assert response.status_code == 201
    data = response.json()
    assert data["customer_name"] == "Test User"
    assert data["state_code"] == "NY"
    assert data["assigned_to_lo_id"] == lo.id

@pytest.mark.asyncio
async def test_state_crud(client: AsyncClient):
    # Create
    resp = await client.post("/v1/states", json={"code": "CA"})
    assert resp.status_code == 201
    state_id = resp.json()["id"]

    # List
    resp = await client.get("/v1/states")
    assert any(s["code"] == "CA" for s in resp.json())

    # Duplicate
    resp = await client.post("/v1/states", json={"code": "CA"})
    assert resp.status_code == 409

    # Delete
    resp = await client.delete(f"/v1/states/{state_id}")
    assert resp.status_code == 204

@pytest.mark.asyncio
async def test_loan_officer_crud(client: AsyncClient):
    # Create
    lo_data = {"name": "Test LO", "daily_limit": 5, "manual_weight": 2.5}
    resp = await client.post("/v1/loan-officers", json=lo_data)
    assert resp.status_code == 201
    lo_id = resp.json()["id"]

    # Update
    resp = await client.put(f"/v1/loan-officers/{lo_id}", json={"name": "Updated Name"})
    assert resp.status_code == 200
    assert resp.json()["name"] == "Updated Name"

    # Validation Error (Negative limit)
    resp = await client.put(f"/v1/loan-officers/{lo_id}", json={"daily_limit": -1})
    assert resp.status_code == 422

    # Validation Error (Zero weight)
    resp = await client.put(f"/v1/loan-officers/{lo_id}", json={"manual_weight": 0})
    assert resp.status_code == 422

@pytest.mark.asyncio
async def test_lo_state_linking(client: AsyncClient):
    # Setup State and LO
    s_resp = await client.post("/v1/states", json={"code": "FL"})
    l_resp = await client.post("/v1/loan-officers", json={"name": "FL Specialist"})
    s_id = s_resp.json()["id"]
    l_id = l_resp.json()["id"]

    # Link
    resp = await client.post(f"/v1/loan-officers/{l_id}/states/{s_id}")
    assert resp.status_code == 200
    assert any(s["code"] == "FL" for s in resp.json()["licensed_states"])

    # Unlink
    resp = await client.delete(f"/v1/loan-officers/{l_id}/states/{s_id}")
    assert resp.status_code == 200
    assert not any(s["code"] == "FL" for s in resp.json()["licensed_states"])
