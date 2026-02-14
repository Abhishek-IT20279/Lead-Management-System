# 🎯 Lead Management System

A high-performance, production-ready REST API built with **FastAPI** and **PostgreSQL** for intelligent lead distribution. This system ensures fair distribution among Loan Officers (LOs) while respecting licensing constraints, daily limits, and business priorities.

---

## ✨ Key Features

-   **⚖️ Intelligent Lead Assignment**: Two-phase distribution logic (Round-Robin → Weighted Fallback).
-   **📜 State-Based Licensing**: Ensures leads are only assigned to officers licensed in the customer's state.
-   **🚫 Duplicate Prevention**: Automatically blocks duplicate leads (Same Name + Phone + State) with `409 Conflict`.
-   **📈 Capacity Management**: Configurable `daily_limit` per officer to prevent burnout.
-   **🔥 Performance Weighted Fallback**: Business-driven distribution once daily individual limits are reached.
-   **🛠️ Full CRUD Management**: Complete APIs for managing Loan Officers, States, and Assignments.
-   **🐳 Developer First**: Fully Dockerized with PostgeSQL health checks and hot-reload.

---

## 🏗 System Architecture

The core of the system is a **Two-Phase Assignment Algorithm**:

```mermaid
graph TD
    A[New Lead Request] --> B{Phase 1: Round Robin}
    B -- Eligible Officers Under Limit --> C[Assign to least-recently-processed LO]
    B -- All Eligible Officers Full --> D{Phase 2: Weighted Fallback}
    D -- Weighted Probabilistic Draw --> E[Assign to LO based on Manual Weight]
    C --> F[(PostgreSQL)]
    E --> F
    F --> G[JSON Response]
```

---

## � Quick Start

### 1. Run with Docker (Recommended)
```bash
docker-compose up --build
```
The API will be live at `http://localhost:8000`.

### 2. Populate Sample Data
Run the included seed script to quickly test the system:
```bash
# From your host machine
python seed.py
```

---

## 📡 API Reference

### 👤 Loan Officers
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/v1/loan-officers` | List all LOs and their licensing |
| `POST` | `/v1/loan-officers` | Create a new Loan Officer |
| `PUT` | `/v1/loan-officers/{id}` | Update limits, weights, or status |
| `DELETE` | `/v1/loan-officers/{id}` | Remove a Loan Officer |

### � Leads & Assignment
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/v1/leads` | Create and assign a new lead |
| `GET` | `/v1/leads` | View all leads and their assigned officers |

### 🌍 States & Licensing
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/v1/states` | Create a new State (e.g., "NY") |
| `POST` | `/v1/loan-officers/{lo_id}/states/{state_id}` | Link LO to a licensed state |

---

## 🧪 Testing & Validation

The project maintains high reliability through a comprehensive test suite:

-   **Unit Tests**: Isolated logic tests for the assignment algorithm.
-   **Integration Tests**: Full API lifecycle tests with an in-memory database.

```bash
# Run all tests
export PYTHONPATH=.
pytest -v
```

---

## 🛠 Tech Stack

-   **Backend**: FastAPI (Python 3.11+)
-   **Database**: PostgreSQL
-   **ORM**: SQLAlchemy 2.0 (Async)
-   **Validation**: Pydantic v2
-   **Logging**: Structlog
-   **Testing**: Pytest + Asyncio

---

> [!TIP]
> **Hot-Reload**: The Docker environment is set up with `--reload`. Any code changes you make in `app/` will be reflected instantly!
