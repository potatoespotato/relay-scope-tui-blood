"""Drives a program in a pseudo-terminal and keeps the screen it draws."""
import fcntl, os, pty, select, signal, struct, termios, time

import pyte


class Term:
    def __init__(self, argv, cols=140, rows=40, env=None):
        self.screen = pyte.Screen(cols, rows)
        self.stream = pyte.ByteStream(self.screen)
        self.raw = b""
        self.master, slave = pty.openpty()
        self.resize(cols, rows, tell=False)
        self.before = termios.tcgetattr(slave)
        self.pid = os.fork()
        if self.pid == 0:
            os.setsid()
            fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
            for fd in (0, 1, 2):
                os.dup2(slave, fd)
            os.closerange(3, 256)
            os.execve(argv[0], argv, {**os.environ, "TERM": "xterm-256color", **(env or {})})
        self.slave = slave
        self.status = None

    def resize(self, cols, rows, tell=True):
        fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        if tell:
            self.screen.resize(rows, cols)
            os.kill(self.pid, signal.SIGWINCH)

    def run(self, seconds):
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            if select.select([self.master], [], [], left)[0]:
                data = os.read(self.master, 65536)
                self.raw += data
                # pyte does not know these private forms and would print their tails
                import re
                self.stream.feed(re.sub(rb"\x1b\[[<>=?][0-9;:]*[a-zA-Z]|\x1b\[[0-9;?]*\$[a-z]|\x1b[P\]_][^\x07\x1b]*(\x07|\x1b\\)",
                                        lambda m: m[0] if m[0].endswith((b"h", b"l")) and b"?" in m[0] else b"", data))
        return self

    def send(self, data, wait=0.3):
        os.write(self.master, data)
        return self.run(wait)

    def click(self, col, row, wait=0.3):
        """`col` and `row` count from 0."""
        at = b"%d;%d" % (col + 1, row + 1)
        return self.send(b"\x1b[<0;" + at + b"M\x1b[<0;" + at + b"m", wait)

    def text(self):
        return "\n".join(self.screen.display)

    def find(self, what):
        for y, line in enumerate(self.screen.display):
            if (x := line.find(what)) >= 0:
                return x, y
        raise AssertionError(f"{what!r} is not on the screen\n{self.text()}")

    def ended(self, seconds=3):
        """Exit status, or None while it runs."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.run(0.02)
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                return status
        return None

    def restored(self):
        return termios.tcgetattr(self.slave) == self.before
