"""Both versions play the same scripts; every cell of every frame must be equal.

    frames.py <rust binary with a dump mode> <blood dump> <copy of relay.db> [seeds]

The database must be a copy: the script adds events to second copies of it.
"""
import concurrent.futures as cf, itertools, os, random, shutil, sqlite3, subprocess, sys, tempfile

RUST, BLOOD, BASE = sys.argv[1:4]
SEEDS = int(sys.argv[4]) if len(sys.argv) > 4 else 4
ODD = ["обычная тема", "две\nстроки", "вкладка\tи \x1b[31mцвет", "漢字 и 🙂 рядом", "é составной, 👩‍💻 семья",
       "оченьдлинноесловобезпробеловкотороенепомещается" * 3, ""]


def variant(folder, name, seed):
    """A copy with a second state: new events, absence, holds, leaving. Returns both paths."""
    rnd = random.Random(seed)
    first, second = f"{folder}/{name}-1.db", f"{folder}/{name}-2.db"
    src = sqlite3.connect(BASE)
    for path in (first, second):
        dst = sqlite3.connect(path)
        src.backup(dst)
        dst.close()
    db = sqlite3.connect(second)
    db.execute("PRAGMA ignore_check_constraints = ON")
    top, last = db.execute("SELECT max(id), max(created_at) FROM events").fetchone()
    boards = [b for b, in db.execute("SELECT id FROM boards")]
    people = [a for a, in db.execute("SELECT addr FROM participants")]
    for addr in rnd.sample(people, min(len(people), 25)):
        db.execute("UPDATE participants SET state = 'joined', absent_since = ? WHERE addr = ?",
                   (rnd.choice([None, None, last - 5000]), addr))
    live = [(a, e, b) for a, e, b in db.execute("SELECT addr, epic, board FROM participants WHERE state = 'joined'")]
    for i in range(24):
        frm, epic, board = rnd.choice(live)
        to = rnd.sample([a for a, _, _ in live if a != frm], rnd.choice([1, 1, 1, 2, 3]))
        named = rnd.random() < .7
        kind = rnd.choice(["question", "assessment", "report", "answer", "decision", "notice"])
        reply = db.execute("SELECT id FROM events WHERE kind = 'question' ORDER BY random() LIMIT 1").fetchone()
        db.execute("INSERT INTO events (id, created_at, channel, board, epic, from_addr, to_addr, kind, subject, body, ref, reply_to, blocking)"
                   " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (top + 1 + i, last + i * 1000, f"epic:{board}/{epic}", board, epic, frm, ", ".join(to) if named else None, kind,
                    rnd.choice(ODD), "\n\n".join(rnd.sample(ODD, 3)), rnd.choice([None, "docs/план.md"]),
                    reply[0] if reply and kind == "answer" else None, kind == "question" and rnd.random() < .5))
        for addr in to:
            state = rnd.choice(["new", "new", "done"])
            db.execute("INSERT INTO deliveries (event_id, recipient, state, closed_at) VALUES (?,?,?,?)",
                       (top + 1 + i, addr, state, last if state == "done" else None))
    # Taken items, some of them put off with `hold`: one taken and not held per address at most.
    for addr in people[::3]:
        db.execute("UPDATE deliveries SET state = 'taken', taken_at = ?, held_at = ? WHERE recipient = ? AND state = 'new'", (last, last, addr))
    db.commit()
    db.close()
    return first, second, top, last + 24000


def scripts(folder):
    for seed in range(SEEDS):
        first, second, top, now = variant(folder, f"v{seed}", seed)
        db = sqlite3.connect(second)
        epics = db.execute("SELECT board, epic FROM participants WHERE epic IS NOT NULL GROUP BY 1, 2 ORDER BY max(state = 'joined') DESC, 1, 2").fetchall()
        addrs = [a for a, in db.execute("SELECT addr FROM participants WHERE state = 'joined'")]
        rnd = random.Random(seed)
        start = [f"now {now}", f"db {first}", "poll", f"db {second}", "poll"]
        # MESH and pulses at every size.
        sizes = list(itertools.product(range(1, 161, 7), range(1, 61, 5))) + [(119, 24), (120, 24), (120, 23), (160, 60), (208, 52), (300, 80)]
        yield f"mesh{seed}", start + [x for w, h in sizes for x in (f"now {now}", f"size {w} {h}", "draw", f"now {now + 200}", "draw")]
        # Trees: opening, growing, pulses, blinking.
        for part in range(4):
            out = []
            for board, epic in epics[part:40:4]:
                w, h = rnd.choice([(140, 40), (100, 30), (80, 24), (200, 60), (120, 23), (60, 50)])
                out += [f"now {now}", f"db {first}", "poll", f"open {board} {epic}", "poll", f"size {w} {h}", "draw", f"now {now + 150}", "draw",
                        f"now {now + 1000}", f"db {second}", "poll", "draw"]
                out += [x for t in (100, 350, 700, 1300, 2000, 3000) for x in (f"now {now + 1000 + t}", "draw")]
            yield f"tree{seed}.{part}", out
        small = [x for w, h in itertools.product(range(1, 120, 13), range(1, 40, 3)) for x in (f"size {w} {h}", f"now {now + 5000}", "draw")]
        yield f"small{seed}", start + [f"open {epics[0][0]} {epics[0][1]}", "poll", f"now {now + 9000}", "draw"] + small
        # Input.
        out = start + ["size 140 40", "draw"]
        for step in range(150):
            out.append(rnd.choice(["key left", "key right", "key enter", "key esc", "key down", "key up", "key pgdn", "key pgup", "key home",
                                   "key j", "key k", "key h", "key l", "wheel 1", "wheel -1", f"person {rnd.choice(addrs)}", f"event {top + rnd.randint(-250, 24)}"]
                                  + [f"click {rnd.randrange(140)} {rnd.randrange(40)}"] * 12))
            out += ["poll", f"now {now + 5000 + step * 250}", "draw"]
        yield f"input{seed}", out
    yield "none", ["db /nowhere/relay.db", "size 100 30", "poll", "draw", "size 30 5", "draw", "size 1 1", "draw"]


def play(job):
    folder, name, lines = job
    path = f"{folder}/{name}.txt"
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    outs = [subprocess.run([b, path], capture_output=True, timeout=100) for b in (RUST, BLOOD)]
    if any(o.returncode for o in outs):
        return name, 0, [f"exit {[o.returncode for o in outs]}: {outs[0].stderr[-300:]} {outs[1].stderr[-300:]}"]
    a, b = (o.stdout.decode().split("FRAME ")[1:] for o in outs)
    bad = [] if len(a) == len(b) else [f"{len(a)} and {len(b)} frames"]
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            for r, (p, q) in enumerate(zip(x.split("\n"), y.split("\n"))):
                if p != q:
                    p, q = p.split(";"), q.split(";")
                    c = next((k for k, (m, n) in enumerate(zip(p, q)) if m != n), -1)
                    bad.append(f"frame {i} ({x.splitlines()[0]}) row {r - 1} col {c}: rust {p[c:c + 12]} blood {q[c:c + 12]}")
                    break
    return name, len(a), bad


if __name__ == "__main__":
    folder = tempfile.mkdtemp(prefix="frames-")
    frames = wrong = 0
    with cf.ThreadPoolExecutor(max(2, (os.cpu_count() or 4) // 2)) as pool:
        for name, n, bad in pool.map(play, [(folder, *s) for s in scripts(folder)]):
            frames += n
            wrong += len(bad)
            if bad:
                print(f"{name}: {len(bad)} of {n} differ", *bad[:3], sep="\n  ")
    shutil.rmtree(folder)
    print(f"{frames} frames, {wrong} differ")
    sys.exit(bool(wrong) or not frames)
