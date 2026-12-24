export PATH := env("HOME") / ".blood/bin:" + env("PATH")
installed := env("HOME") / ".local/lib/relay-scope-tui-blood"
link := env("HOME") / ".local/bin/relay-scope-tui"
base := env("XDG_STATE_HOME", env("HOME") / ".local/state") / "relayd/relay.db"

# Everything, touching nothing installed
test: unit build live

unit:
    blood check
    blood test

build:
    mkdir -p bin
    blood build scope.main -o bin/relay-scope-tui --release

# The binary in a pseudo-terminal (needs python-pyte), on a copy of the real base
live:
    #!/usr/bin/env bash
    set -euo pipefail
    copy=$(mktemp) && trap 'rm -f "$copy"' EXIT
    sqlite3 "file:{{base}}?mode=ro" ".backup '$copy'"
    python3 contract/live.py bin/relay-scope-tui "$copy"

# Every cell of every frame against the Rust version: `rust` is its `tui` built with contract/rust-dump.patch
frames rust seeds="4":
    #!/usr/bin/env bash
    set -euo pipefail
    copy=$(mktemp) && trap 'rm -f "$copy"' EXIT
    sqlite3 "file:{{base}}?mode=ro" ".backup '$copy'"
    blood build scope.dump.main -o bin/dump --release
    python3 contract/frames.py {{rust}} bin/dump "$copy" {{seeds}}

install: test
    mkdir -p {{installed}}
    cp bin/relay-scope-tui {{installed}}/relay-scope-tui.new && mv {{installed}}/relay-scope-tui.new {{installed}}/relay-scope-tui
    ln -sfn {{installed}}/relay-scope-tui {{link}}
    @echo "installed {{link}}"
