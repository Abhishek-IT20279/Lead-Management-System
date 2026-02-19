from fastapi import FastAPI, Request, HTTPException
import pyodbc

app = FastAPI()

ODBC_CONN_STR = (
    "DRIVER={ODBC Driver 17 for SQL Server};"
    "SERVER=archmssql.archtelecom.net,1982;"
    "DATABASE=POWERBI_DB;"
    "UID=ArchDev;"
    "PWD=Phoenix112!;"
    "Encrypt=yes;"
    "TrustServerCertificate=yes;"
    "Connection Timeout=30;"
)


def get_connection():
    return pyodbc.connect(ODBC_CONN_STR)


CREATE_TABLE_SQL = """
IF NOT EXISTS (
    SELECT 1
    FROM sys.tables
    WHERE name = 'leads_webhook'
)
BEGIN
    CREATE TABLE dbo.leads_webhook (
        id NVARCHAR(100) NOT NULL PRIMARY KEY,
        name NVARCHAR(255),
        email NVARCHAR(255),
        phone NVARCHAR(50),
        state NVARCHAR(100),
        received_at DATETIME2 DEFAULT SYSDATETIME()
    );
END
"""


INSERT_SQL = """
INSERT INTO dbo.leads_webhook (id, name, email, phone, state)
SELECT ?, ?, ?, ?, ?
WHERE NOT EXISTS (
    SELECT 1 FROM dbo.leads_webhook WHERE id = ?
);
"""


@app.on_event("startup")
def create_table_on_startup():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(CREATE_TABLE_SQL)
        conn.commit()
    finally:
        conn.close()


@app.post("/webhook")
async def receive_webhook(request: Request):
    data = await request.json()
    print(data)

    required_fields = {"id", "name", "email", "phone", "state"}
    if not required_fields.issubset(data):
        raise HTTPException(status_code=400, detail="Missing required fields")

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            INSERT_SQL,
            (
                data["id"],
                data["name"],
                data["email"],
                data["phone"],
                data["state"],
                data["id"],  # for NOT EXISTS check
            ),
        )
        conn.commit()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

    return {"status": "success"}