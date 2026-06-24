#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────
# run.sh  –  Start the iMessage AI Agent
# ─────────────────────────────────────────────────────────────
# Usage:
#   ./run.sh
#
# Required environment variables (set them here or export them
# in your shell before running):
#
#   ANTHROPIC_API_KEY   Your Anthropic API key
#                       Get one at: https://console.anthropic.com/settings/api-keys
#
#   WIFE_CONTACT        Your wife's phone number or Apple ID
#                       Examples:  +15551234567   or   jane@icloud.com
# ─────────────────────────────────────────────────────────────

set -euo pipefail

# ── Edit these two lines (or export the vars in your shell) ──
: "${ANTHROPIC_API_KEY:?Please set ANTHROPIC_API_KEY}"
: "${WIFE_CONTACT:?Please set WIFE_CONTACT}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"

# ── Create / activate virtualenv ─────────────────────────────
if [[ ! -d "$VENV_DIR" ]]; then
    echo "Creating Python virtual environment..."
    python3 -m venv "$VENV_DIR"
fi

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

# ── Install / upgrade dependencies ───────────────────────────
pip install -q --upgrade pip
pip install -q -r "$SCRIPT_DIR/requirements.txt"

# ── Run the agent ─────────────────────────────────────────────
echo ""
echo "Starting iMessage AI Agent..."
echo "  Monitoring messages from: $WIFE_CONTACT"
echo "  Press Ctrl+C to stop."
echo ""

python3 "$SCRIPT_DIR/imessage_agent.py"
