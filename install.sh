#!/usr/bin/env bash
# Installs Tax Commit for the current user: `tax-commit` command + app-menu icon.
# Re-run after pulling updates. Your data (~/.local/share/tax-commit/fop.db) is never touched.
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/.local/share/tax-commit/app"
BIN="$HOME/.local/bin/tax-commit"

# One-time move from the old "FOP Commit" name: keep the data, drop the old command and icon.
OLD="$HOME/.local/share/fop-commit"
if [ -d "$OLD" ] && [ ! -e "$HOME/.local/share/tax-commit" ]; then
  mv "$OLD" "$HOME/.local/share/tax-commit"
  rm -f "$HOME/.local/bin/fop-commit" "$HOME/.local/share/applications/fop-commit.desktop"
fi

mkdir -p "$APP" "$HOME/.local/bin" "$HOME/.local/share/applications"
cp "$SRC/tax_commit.py" "$APP/"
cp -r "$SRC/static/." "$APP/static/"

cat > "$BIN" <<EOF
#!/bin/sh
exec python3 "$APP/tax_commit.py" "\$@"
EOF
chmod +x "$BIN"

cat > "$HOME/.local/share/applications/tax-commit.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Tax Commit
Comment=Income and taxes for Ukrainian FOP
Exec=$BIN
Icon=accessories-calculator
Terminal=false
Categories=Office;Finance;
EOF

echo "Installed. Start it from the app menu (Tax Commit) or run: tax-commit"
