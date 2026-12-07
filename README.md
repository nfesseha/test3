# University Laboratory Equipment Booking System

A beginner-friendly backend for a university equipment booking system.

**Stack:** Python, uv, FastAPI, SQLAlchemy, Pydantic and SQLite. No Docker. The frontend is not included; it will be developed separately with NiceGUI.

## 1. What is included

- User roles: manager, laboratory technician, maintenance technician and student.
- First-run setup creates the first manager.
- Login with a bearer token and password changing.
- Manager creates and deactivates accounts.
- Manager manages laboratories, study programs, equipment categories, equipment types and equipment units.
- Students request equipment; laboratory technicians or managers approve/reject requests.
- Technicians issue and receive equipment.
- Fines are entered manually.
- Damage reports, repairs and approval.
- Restock requests can be proposed and decided by a manager. Advanced fulfillment is left for later.
- Audit log for important actions.
- CSV sample-data import.
- Interactive API documentation at `/docs`.

Equipment units and user accounts are not permanently deleted. Retired units and deactivated accounts remain in the database so old bookings and loans keep their history.

## 2. Project structure

```text
app/
  __init__.py
  database.py       SQLite connection and database session
  models.py         SQLAlchemy database tables
  schemas.py        Pydantic request validation
  security.py       Password hashing and access tokens
  dependencies.py   Login and role checks
  routers.py        HTTP endpoints and small business workflows
  main.py           FastAPI application
data/               CSV sample data
tests/              Automated tests
start.py            First-time manager setup
ingest.py           Imports the CSV data
pyproject.toml      Project dependencies for uv
```

The project keeps the number of layers small: database models, request schemas, authentication/permissions and HTTP routes are separate. The workflow logic is kept in the routes so a beginner can follow each request without jumping through many files.

## 3. Clone and install

Install Git and Python 3.11 or newer. Install uv using [the official uv installation guide](https://docs.astral.sh/uv/getting-started/installation/).

```bash
git clone https://github.com/nfesseha/test3.git
cd test3
uv sync
```

Optional: copy `.env.example` to `.env` and set a long random `SECRET_KEY`. The default development key is only for local learning.

## 4. First run

Run the setup script:

```bash
uv run python start.py
```

It creates the database tables and asks for the first manager's email, name, employee number and password. It will not create another first manager if one already exists.

Import the sample CSV data:

```bash
uv run python ingest.py
```

The import can be run again; existing sample records are skipped.

Start the API:

```bash
uv run uvicorn app.main:app --reload
```

Open:
- API documentation: http://127.0.0.1:8000/docs
- API root: http://127.0.0.1:8000/

Stop the server with Ctrl+C.

## 5. How the frontend connects

The frontend communicates with this backend using HTTP and JSON. It must **not** import SQLAlchemy models or open the SQLite database.

Typical flow:

1. NiceGUI sends email and password to `POST /auth/login`.
2. The backend returns an access token.
3. NiceGUI stores the token for the signed-in session.
4. For protected requests, NiceGUI sends `Authorization: Bearer TOKEN`.
5. The backend checks the token and user's role before performing the action.

Example NiceGUI-side Python request:

```python
import httpx

API = "http://127.0.0.1:8000"

async def login(email, password):
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{API}/auth/login",
            json={"email": email, "password": password},
        )
        response.raise_for_status()
        return response.json()["access_token"]

async def get_equipment(token):
    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"{API}/equipment-units",
            headers={"Authorization": f"Bearer {token}"},
        )
        response.raise_for_status()
        return response.json()
```

Install `httpx` in the frontend project if it is not already installed. NiceGUI can call the API from its Python server code, so browser CORS is not needed for that approach. If the browser calls the API directly, configure CORS for the exact frontend origin before deployment.

### Main API endpoints

All endpoints except login and the root require a bearer token.

| Method | Endpoint | Who can use it |
|---|---|---|
| POST | `/auth/login` | Everyone |
| GET | `/auth/me` | Signed-in users, including first-login password change |
| GET | `/profile` | Signed-in users after changing password |
| POST | `/auth/change-password` | Signed-in users |
| GET/POST | `/users` | Manager |
| PATCH | `/users/{id}` | Manager |
| PATCH | `/users/{id}/deactivate` | Manager |
| POST | `/users/{id}/reset-password` | Manager |
| GET/POST | `/categories` | Signed-in / Manager |
| PATCH | `/categories/{id}` | Manager |
| GET/POST | `/laboratories` | Signed-in / Manager |
| PATCH | `/laboratories/{id}` | Manager |
| GET/POST | `/study-programs` | Signed-in / Manager |
| PATCH | `/study-programs/{id}` | Manager |
| GET/POST | `/equipment-types` | Signed-in / Manager |
| PATCH | `/equipment-types/{id}` | Manager |
| PATCH | `/equipment-types/{id}/deactivate` | Manager |
| GET/POST | `/equipment-units` | Signed-in / Manager |
| PATCH | `/equipment-units/{id}` | Manager |
| PATCH | `/equipment-units/{id}/retire` | Manager |
| GET/POST | `/reservations` | Role-dependent |
| PATCH | `/reservations/{id}/decision?decision=approved` | Lab technician |
| DELETE | `/reservations/{id}` | Owner / Manager / Lab technician |
| GET | `/loans` | Student sees own; Manager / Lab technician see all |
| POST | `/loans/issue/{reservation_id}` | Manager / Lab technician |
| POST | `/loans/{id}/return` | Manager / Lab technician |
| GET/POST | `/fines` | Role-dependent |
| PATCH | `/fines/{id}/paid` | Manager / Lab technician |
| PATCH | `/fines/{id}/waive?reason=...` | Manager |
| GET/POST | `/repair-tickets` | Role-dependent |
| PATCH | `/repair-tickets/{id}/repaired` | Maintenance technician |
| PATCH | `/repair-tickets/{id}/approve` | Manager / Lab technician |
| PATCH | `/repair-tickets/{id}/propose-unrepairable` | Maintenance technician |
| PATCH | `/repair-tickets/{id}/confirm-unrepairable` | Manager / Lab technician |
| GET/POST | `/restock-requests` | Role-dependent |
| PATCH | `/restock-requests/{id}/decision?decision=approved` | Manager |
| GET | `/audit-logs` | Manager |

Use `/docs` to see exact request fields and try each endpoint. In Swagger, click **Authorize** and enter the token returned by login.

## 6. Test the complete workflow

Use the manager account first. Create the other accounts through `POST /users`.

### A. Login as manager

Call `POST /auth/login` with:

```json
{"email": "the-manager-email-you-created", "password": "your-password"}
```

Copy `access_token`, click **Authorize**, and authenticate.

### B. Prepare reference data and accounts

1. Call `GET /laboratories` and `GET /study-programs` to find the IDs imported from CSV.
2. Call `POST /users` to create a student, laboratory technician and maintenance technician.
3. For a student, use `role: "student"`, `study_program_id`, and `employee_or_matriculation_number`.
4. For a technician, use the matching role, `laboratory_id`, and `employee_or_matriculation_number`.

Example student:

```json
{
  "email": "student@example.com",
  "password": "StudentPass123",
  "role": "student",
  "first_name": "Alex",
  "last_name": "Student",
  "employee_or_matriculation_number": "S10001",
  "study_program_id": 1
}
```

After creating each account, log in with its initial password and call `POST /auth/change-password`:

```json
{"old_password": "StudentPass123", "new_password": "NewStudentPass456"}
```

Use the equivalent initial and new passwords for the technician accounts. Normal API endpoints are blocked until the password has been changed.

### C. Test a reservation and loan

1. Log in as the student and change the initial password as described above.
2. Call `GET /equipment-units` and choose a unit with status `available`.
3. Call `POST /reservations` with `unit_id`, `pickup_window_start`, `pickup_window_end` and `planned_return_at` as ISO date/time values. A student does not send `student_id`; the backend finds the student's profile.
4. The reservation should have status `pending`. The unit remains available.
5. Log in as a laboratory technician and change the initial password.
6. Approve using `PATCH /reservations/{id}/decision?decision=approved`. The unit becomes `reserved`.
7. Issue it using `POST /loans/issue/{reservation_id}`. The unit becomes `on_loan`.
8. Return it using `POST /loans/{loan_id}/return` with `{"return_condition":"good","notes":"Returned in good condition"}`. The unit becomes available.

To test rejection, create another request and use `decision=rejected`. A rejected request does not change availability.

### D. Test fines

As a manager or laboratory technician, call `POST /fines` with a loan ID, type (`late_return` or `damage`), amount and optional reason. Then test `GET /fines`, `PATCH /fines/{id}/paid`, and manager-only `PATCH /fines/{id}/waive?reason=...`.

Fines are deliberately manual; the backend does not calculate automatic late fees.

### E. Test damage and repair

1. Return a loan with `return_condition: "damaged"`, or report damage with `POST /repair-tickets`.
2. Log in as maintenance technician, change the initial password, and call `PATCH /repair-tickets/{id}/repaired`.
3. Log in as a laboratory technician or manager and call `PATCH /repair-tickets/{id}/approve`. Equipment becomes available again.
4. Alternatively, maintenance proposes it as unrepairable. A manager or laboratory technician confirms it, and the equipment is retired.

### F. Test restocking and audit log

A laboratory technician creates a request using `POST /restock-requests`. A manager can list requests and approve/reject them. Advanced fulfillment and automatic creation of equipment units are deferred. A manager can view `GET /audit-logs`.

## 7. Run tests

```bash
uv run pytest
```

## 8. Beginner notes

- `models.py`: database tables.
- `schemas.py`: validates JSON sent to the API.
- `routers.py`: HTTP endpoints and workflow rules.
- `dependencies.py`: login and role checks.
- `database.py`: SQLite connection and database sessions.
- `start.py`: creates the first manager; it is not the web server.
- `ingest.py`: imports CSV data; it does not create user accounts.
- SQLite database file: `booking.db` in the project directory.

This is a learning project. Before real deployment, replace the development secret, use HTTPS, improve password reset delivery, add migrations and review permission rules.
