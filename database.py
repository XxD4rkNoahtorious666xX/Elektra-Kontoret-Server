"""SQLite med samme skjema som tidligere EKS. Alle forbindelser lukkes."""
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from eks_config import DATA_ROOT

DATA_DIR=DATA_ROOT/"Server"
_LOCK=threading.RLock()


@contextmanager
def connect_database(Database):
    # Klienter kan ikke velge en vilkårlig filsti.
    DATA_DIR.mkdir(parents=True,exist_ok=True)
    conn=sqlite3.connect(DATA_DIR / Path(Database).name,timeout=5)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS kort (
        id INTEGER PRIMARY KEY, KortID TEXT, KortNavn TEXT, Sang TEXT,
        Start BOOL, volum REAL, Stopp_spotify BOOL, Scene TEXT, Broadcast TEXT DEFAULT '')""")
    if "Broadcast" not in {row[1] for row in conn.execute("PRAGMA table_info(kort)")}:
        conn.execute("ALTER TABLE kort ADD COLUMN Broadcast TEXT DEFAULT ''")


def Make_a_table(Database):
    with _LOCK, connect_database(Database) as conn:
        _schema(conn)


def Hent_tabell(Database):
    with _LOCK, connect_database(Database) as conn:
        _schema(conn)
        return conn.execute("SELECT id,KortID,KortNavn,Sang,Start,volum,Stopp_spotify,Scene,Broadcast FROM kort ORDER BY id").fetchall()


def hent_sang_fra_kortid(Database,kortID):
    with _LOCK, connect_database(Database) as conn:
        _schema(conn)
        return conn.execute("SELECT Sang,Start,volum,Stopp_spotify,Scene,Broadcast FROM kort WHERE KortID=? ORDER BY id LIMIT 1",(kortID,)).fetchone()


def Sjekk_KortID_database(Database,KortID):
    with _LOCK, connect_database(Database) as conn:
        _schema(conn)
        row=conn.execute("SELECT id FROM kort WHERE KortID=? ORDER BY id LIMIT 1",(KortID,)).fetchone()
        return bool(row),row[0] if row else None


def Sjekk_KortNavn_database(Database,KortNavn):
    with _LOCK, connect_database(Database) as conn:
        _schema(conn)
        row=conn.execute("SELECT id FROM kort WHERE KortNavn=? COLLATE NOCASE ORDER BY id LIMIT 1",(KortNavn,)).fetchone()
        return bool(row),row[0] if row else None


def save_card(Database,KortID,KortNavn,Sang,Start,volum,stopp_spotify,Scene,Broadcast="", *, mode=None):
    name=str(KortNavn).strip()
    if mode is None:name=name.lower()
    if not str(KortID).strip() or not name: raise ValueError("Kort-ID og navn kreves")
    with _LOCK, connect_database(Database) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row=conn.execute("SELECT id FROM kort WHERE KortID=? ORDER BY id LIMIT 1",(KortID,)).fetchone()
        if mode=="create" and row:raise ValueError("Kort-ID er allerede registrert. Velg kortet og trykk Rediger.")
        if mode=="edit" and not row:raise ValueError("Kortet finnes ikke lenger. Oppdater kortlisten.")
        conflict=conn.execute("SELECT id FROM kort WHERE KortNavn=? COLLATE NOCASE AND KortID<>? LIMIT 1",(name,KortID)).fetchone()
        if conflict:
            if mode:raise ValueError("Et annet kort har allerede dette navnet.")
            return "Dette navnet er allerede tatt, kort ikke lagret"
        values=(KortID,name,Sang,int(bool(Start)),float(volum),int(bool(stopp_spotify)),Scene or "",Broadcast or "")
        if row:
            conn.execute("UPDATE kort SET KortID=?,KortNavn=?,Sang=?,Start=?,volum=?,Stopp_spotify=?,Scene=?,Broadcast=? WHERE id=?",(*values,row[0]))
            return "Kort-ID finnes allerede, verdier oppdatert"
        conn.execute("INSERT INTO kort(KortID,KortNavn,Sang,Start,volum,Stopp_spotify,Scene,Broadcast) VALUES(?,?,?,?,?,?,?,?)",values)
        return f"Kortet: [{KortID}, {name}] ble lagt til i databasen"


def delete_card(Database,KortID,KortNavn):
    with _LOCK, connect_database(Database) as conn:
        _schema(conn)
        if KortID:
            cur=conn.execute("DELETE FROM kort WHERE KortID=?",(KortID,))
            if cur.rowcount: return f"Slettet kort med ID: {KortID}"
        if KortNavn:
            cur=conn.execute("DELETE FROM kort WHERE KortNavn=? COLLATE NOCASE",(KortNavn,))
            if cur.rowcount: return f"Slettet kort med Navn: {KortNavn}"
        return "Kortet finnes ikke i databasen"
