import uvicorn
import webbrowser
import threading
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import mysql.connector
import os
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="Query Wars")
app.mount("/static", StaticFiles(directory="static"), name="static")

DB = dict(
    database=os.getenv("DB_NAME", "vedal_chat"),
    user=os.getenv("DB_USER", "root"),
    password=os.getenv("DB_PASSWORD", ""),
    host=os.getenv("DB_HOST", "localhost"),
    port=int(os.getenv("DB_PORT", "3306")),
)

ALLOWED_TABLES = ["chat_messages"]

# ─────────────────────────────────────────
# PAGE ROUTES
# ─────────────────────────────────────────

@app.get("/")
def home(): return FileResponse("static/index.html")

@app.get("/game")
def game(): return FileResponse("static/game.html")

@app.get("/sandbox")
def sandbox(): return FileResponse("static/sandbox.html")

@app.get("/explorer")
def explorer(): return FileResponse("static/explorer.html")


# ─────────────────────────────────────────
# API ROUTES
# ─────────────────────────────────────────

class QueryRequest(BaseModel):
    sql: str

class ExploreRequest(BaseModel):
    table: str
    columns: list[str] = ["*"]
    where_col: str = ""
    where_val: str = ""
    order_col: str = ""
    order_dir: str = "ASC"
    limit: int = 100
    aggregate: str = ""      # "", "COUNT", "SUM", "AVG"
    aggregate_col: str = ""
    group_by: str = ""


def get_conn():
    return mysql.connector.connect(**DB)


def run_query(sql: str, params=None) -> tuple[list, list]:
    """Run a query and return (columns, rows)."""
    conn = get_conn()
    cur  = conn.cursor()
    cur.execute(sql, params or [])
    cols = [d[0] for d in cur.description] if cur.description else []
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return cols, rows


@app.post("/api/run")
def api_run(req: QueryRequest):
    """
    SQL Sandbox — run any SELECT query.
    Blocks anything that modifies data.
    """
    sql = req.sql.strip()
    upper = sql.upper()

    # Safety: only allow SELECT
    forbidden = ["INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE"]
    for word in forbidden:
        if word in upper:
            return {"error": f"'{word}' is not allowed. Read-only queries only."}

    try:
        cols, rows = run_query(sql)
        return {
            "columns": cols,
            "rows": [list(r) for r in rows],
            "count": len(rows)
        }
    except Exception as e:
        return {"error": str(e)}


@app.post("/api/explore")
def api_explore(req: ExploreRequest):
    """
    Data Explorer — build a query from UI selections.
    Returns both the results AND the SQL that was generated.
    """
    if req.table not in ALLOWED_TABLES:
        return {"error": "Table not allowed."}

    # ── Build SELECT clause ───────────────
    if req.aggregate and req.aggregate_col:
        agg = f"{req.aggregate}({req.aggregate_col}) as {req.aggregate.lower()}_{req.aggregate_col}"
        if req.group_by:
            select = f"{req.group_by}, {agg}"
        else:
            select = agg
    else:
        select = ", ".join(req.columns) if req.columns else "*"

    # ── Build full SQL ────────────────────
    sql = f"SELECT {select}\nFROM {req.table}"

    if req.where_col and req.where_val:
        sql += f"\nWHERE {req.where_col} = '{req.where_val}'"

    if req.group_by:
        sql += f"\nGROUP BY {req.group_by}"

    if req.order_col:
        # Only allow ordering by columns that exist in the output
        valid_order_cols = []
        if req.group_by:
            valid_order_cols.append(req.group_by)
        if req.aggregate and req.aggregate_col:
            valid_order_cols.append(f"{req.aggregate.lower()}_{req.aggregate_col}")
        if not req.group_by and not req.aggregate:
            valid_order_cols = [c for c in req.columns]
        
        if req.order_col in valid_order_cols or not valid_order_cols:
            sql += f"\nORDER BY {req.order_col} {req.order_dir}"
            
    sql += f"\nLIMIT {req.limit}"

    try:
        cols, rows = run_query(sql)
        return {
            "sql": sql,
            "columns": cols,
            "rows": [list(r) for r in rows],
            "count": len(rows)
        }
    except Exception as e:
        return {"error": str(e), "sql": sql}


@app.get("/api/schema")
def api_schema():
    """Return table schema + sample rows for the explorer."""
    conn = get_conn()
    cur  = conn.cursor()

    result = {}
    for table in ALLOWED_TABLES:
        cur.execute(f"DESCRIBE {table}")
        columns = [{"name": r[0], "type": r[1]} for r in cur.fetchall()]
        cur.execute(f"SELECT * FROM {table} LIMIT 5")
        sample = [list(r) for r in cur.fetchall()]
        result[table] = {"columns": columns, "sample": sample}

    cur.close()
    conn.close()
    return result


@app.post("/api/check")
def api_check(req: QueryRequest):
    """
    Game endpoint — run a player's query and return results.
    Used by the block game to check answers.
    """
    return api_run(req)


@app.get("/api/columns")
def api_columns():
    conn = get_conn()
    cur  = conn.cursor()
    cur.execute("DESCRIBE chat_messages")
    cols = [r[0] for r in cur.fetchall()]
    cur.close()
    conn.close()
    return {"table": "chat_messages", "columns": cols}


# ─────────────────────────────────────────
# STARTUP
# ─────────────────────────────────────────

if __name__ == "__main__":
    def open_browser():
        import time; time.sleep(1.2)
        webbrowser.open("http://localhost:8003")
    threading.Thread(target=open_browser, daemon=True).start()
    uvicorn.run("main:app", host="0.0.0.0", port=8003, reload=False)