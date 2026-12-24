"""The real binary in a pseudo-terminal: keys, mouse, sizes, a base that comes and goes, exits.

    live.py <relay-scope-tui> <copy of relay.db>
"""
import hashlib, os, shutil, signal, sqlite3, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(__file__))
from term import Term

BIN, BASE = sys.argv[1:3]


def copy(folder):
    path = f"{folder}/relay.db"
    a, b = sqlite3.connect(BASE), sqlite3.connect(path)
    a.backup(b)
    b.execute("PRAGMA journal_mode = WAL")
    a.close()
    return path, b


def say(db, subject):
    db.execute("INSERT INTO events (created_at, channel, board, from_addr, kind, subject, body, blocking) "
               "SELECT max(created_at) + 1, 'board:1', 1, 'orch:1/x', 'notice', ?, 'тело', 0 FROM events", (subject,))
    db.commit()


def keys_and_mouse(folder):
    path, db = copy(folder)
    db.execute("UPDATE participants SET state = 'joined' WHERE addr IN (SELECT addr FROM participants WHERE epic IS NOT NULL LIMIT 12)")
    say(db, "первое слово")
    t = Term([BIN], env={"RELAY_DB": path}).run(.6)
    for what in ("SITUATION ROOM", "■ LIVE", " MESH ", " LOG ", "INCIDENTS", "первое слово"):
        t.find(what)
    t.send(b"\r")
    t.find("← MESH")
    t.click(*t.find("← MESH"))
    t.find("Enter дерево")
    x, y = t.find("первое слово")
    t.click(x, y)
    t.find("│ тело")
    t.send(b"\x1b")
    assert "│ тело" not in t.text(), "Esc did not fold the event"
    t.send(b"\x1b[B")
    t.find("Home: к новым")
    t.send(b"\x1b[H")
    assert "Home: к новым" not in t.text()
    t.send(b"\x1b[<65;5;5M")
    t.find("Home: к новым")
    t.resize(80, 30)
    t.run(.4)
    t.find("■ LIVE")
    t.find(" MESH ")
    t.send(b"q", 0)
    assert t.ended() == 0 and t.restored()


def tree_grows_to_the_end(folder):
    """Labels come right after the growth, not with the next tick of the clock."""
    path, db = copy(folder)
    # Agents that left have no topics: the tree is over after one step of 300 ms.
    db.execute("UPDATE participants SET state = 'left'")
    db.execute("INSERT INTO participants (addr, role, board, epic, state, last_seen) VALUES ('orch:1/рост', 'orch', 1, 'рост', 'joined', 0)")
    db.execute("INSERT INTO participants (addr, role, board, epic, state, last_seen) VALUES ('agent:1/ветка', 'agent', 1, 'рост', 'left', 0)")
    db.commit()
    t = Term([BIN], env={"RELAY_DB": path}).run(.5)
    # Several times: once the clock may tick just in time.
    for i in range(5):
        t.send(b"\r", .45)
        t.find("ветка")
        t.find("◉ orch/рост")
        t.send(b"\x1b", .17 + i * .1)
    t.send(b"q", 0)
    assert t.ended() == 0


def changes(folder):
    """Every commit is seen, a checkpoint does not hide one, an idle base is not read."""
    path, db = copy(folder)
    t = Term([BIN], env={"RELAY_DB": path}).run(.5)
    for i in range(3):
        say(db, f"слово-{i}")
        t.run(.75).find(f"слово-{i}")
        db.execute("PRAGMA wal_checkpoint(RESTART)")
        db.commit()
    # Two commits around a poll within one tick of the file clock.
    for i in range(40):
        say(db, f"часто-{i}")
        t.run(.013)
    t.run(.75).find("часто-39")
    t.send(b"\x03", 0)
    assert t.ended() == 0 and t.restored()


def comes_and_goes(folder):
    path, db = copy(folder)
    db.close()
    os.rename(path, path + ".away")
    t = Term([BIN], env={"RELAY_DB": path}).run(.5)
    t.find("NO SIGNAL")
    t.find("■ LOST")
    os.rename(path + ".away", path)
    t.run(.8).find("■ LIVE")
    os.rename(path, path + ".away")
    t.run(.8).find("NO SIGNAL")
    # Another file under the same name.
    path2, db = copy(folder)
    say(db, "новая база")
    t.run(.8).find("новая база")
    os.kill(t.pid, signal.SIGTERM)
    assert t.ended() is not None and t.restored()


def only_watches(folder):
    """Without a daemon: the bytes of the base stay, nothing is locked."""
    path, db = copy(folder)
    db.close()
    before = hashlib.sha256(open(path, "rb").read()).digest()
    t = Term([BIN], env={"RELAY_DB": path}).run(.6)
    t.find("■ LIVE")
    w = sqlite3.connect(path, timeout=0)
    w.execute("BEGIN IMMEDIATE")
    t.run(.6).find("■ LIVE")
    w.rollback()
    w.close()
    t.send(b"q", 0)
    assert t.ended() == 0
    assert hashlib.sha256(open(path, "rb").read()).digest() == before, "the base has changed"


def refusals(folder):
    for env, why in (({"RELAY_SCOPE_ANSWER_AFTER": "0"}, "нужны секунды больше нуля"), ({}, "нужен терминал")):
        r = subprocess.run([BIN], env={**os.environ, "RELAY_DB": "/nowhere", **env}, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        assert r.returncode == 1 and why in r.stderr and not r.stdout, r


def one(check):
    folder = tempfile.mkdtemp(prefix="scope-")
    try:
        check(folder)
        return check.__name__, None
    except BaseException as e:
        return check.__name__, f"{type(e).__name__}: {e}"
    finally:
        shutil.rmtree(folder)


if __name__ == "__main__":
    failed = 0
    # One after another: `fork` in threads is not safe.
    for check in (keys_and_mouse, tree_grows_to_the_end, changes, comes_and_goes, only_watches, refusals):
        name, why = one(check)
        failed += why is not None
        print("ok  " if why is None else "FAIL", name, why or "")
    sys.exit(bool(failed))
