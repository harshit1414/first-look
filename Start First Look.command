#!/bin/zsh
# Double-click this file to open First Look in your browser.
cd "$(dirname "$0")" || exit 1

if [ ! -f .venv/ready ] && ! .venv/bin/python -c "import src.app" 2>/dev/null; then
  echo "First start: setting up. This takes a few minutes."
  python=""
  for name in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v $name >/dev/null && $name -c "import sys; sys.exit(sys.version_info < (3, 10))" 2>/dev/null; then
      python=$name
      break
    fi
  done
  if [ -z "$python" ]; then
    echo "First Look needs Python 3.10 or newer. Install it from python.org/downloads, then try again."
    exit 1
  fi
  $python -m venv .venv && .venv/bin/python -m pip install --quiet -r requirements.txt && touch .venv/ready || {
    echo "Setup didn't finish. Check your internet connection and try again."
    exit 1
  }
fi
exec .venv/bin/python -m src.app
