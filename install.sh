#!/usr/bin/env bash
# Installs FOP Commit for the current user: `fop-commit` command + app-menu icon.
# Re-run after pulling updates. Your data (~/.local/share/fop-commit/fop.db) is never touched.
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/.local/share/fop-commit/app"
BIN="$HOME/.local/bin/fop-commit"

mkdir -p "$APP" "$HOME/.local/bin" "$HOME/.local/share/applications"
cp "$SRC/fop_commit.py" "$APP/"
cp -r "$SRC/static/." "$APP/static/"

cat > "$BIN" <<EOF
#!/bin/sh
exec python3 "$APP/fop_commit.py" "\$@"
EOF
chmod +x "$BIN"

cat > "$HOME/.local/share/applications/fop-commit.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=FOP Commit
Comment=Income and taxes for Ukrainian FOP
Exec=$BIN
Icon=accessories-calculator
Terminal=false
Categories=Office;Finance;
EOF

echo "Installed. Start it from the app menu (FOP Commit) or run: fop-commit"
