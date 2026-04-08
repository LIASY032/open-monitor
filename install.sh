#!/usr/bin/env bash
# One-line installer for open-monitor.
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/liasy032/open-monitor/main/install.sh | bash
set -euo pipefail

REPO="liasy032/open-monitor"
BRANCH="main"
MIN_PYTHON_MINOR=8

# ── helpers ──────────────────────────────────────────────────────────────────

red()   { printf '\033[31m%s\033[0m\n' "$*"; }
green() { printf '\033[32m%s\033[0m\n' "$*"; }
bold()  { printf '\033[1m%s\033[0m\n'  "$*"; }

die() { red "Error: $*" >&2; exit 1; }

# ── find Python ───────────────────────────────────────────────────────────────

PY=""
for candidate in python3 python; do
  if command -v "$candidate" &>/dev/null; then
    ver=$("$candidate" -c "import sys; print('%d%d' % sys.version_info[:2])" 2>/dev/null || echo "0")
    if [ "$ver" -ge "$((3 * 10 + MIN_PYTHON_MINOR))" ] 2>/dev/null; then
      PY="$candidate"
      break
    fi
  fi
done
[ -n "$PY" ] || die "Python 3.$MIN_PYTHON_MINOR+ required. Install it from https://python.org"

PY_VER=$("$PY" -c "import sys; print('%d.%d' % sys.version_info[:2])")
echo "Using Python $PY_VER ($($PY -c 'import sys; print(sys.executable)'))"

# ── install ───────────────────────────────────────────────────────────────────

PKG="git+https://github.com/$REPO.git@$BRANCH"

if command -v pipx &>/dev/null; then
  echo "Installing via pipx..."
  pipx install "$PKG" --force
elif command -v pip3 &>/dev/null; then
  echo "Installing via pip3..."
  pip3 install --user --upgrade "$PKG"
elif command -v pip &>/dev/null; then
  echo "Installing via pip..."
  pip install --user --upgrade "$PKG"
else
  die "pip or pipx required. Run: $PY -m ensurepip && $PY -m pip install --upgrade pip"
fi

# ── path check ────────────────────────────────────────────────────────────────

if ! command -v open-monitor &>/dev/null; then
  echo ""
  echo "  NOTE: open-monitor is not in your PATH."
  echo "  Add one of these to your shell profile (~/.zshrc or ~/.bashrc):"
  echo "    export PATH=\"\$HOME/.local/bin:\$PATH\"   # Linux / pip --user"
  echo "    export PATH=\"\$HOME/.local/bin:\$PATH\"   # macOS pip --user"
  echo "  Then restart your shell or run: source ~/.zshrc"
  exit 0
fi

# ── done ──────────────────────────────────────────────────────────────────────

echo ""
green "$(open-monitor --version) installed successfully."
bold ""
bold "Quick start:"
echo "  cd your-project"
echo "  open-monitor init          # auto-detect AI tool, create config, install hook"
echo "  open-monitor check --repair --config open-monitor.json   # manual check"
