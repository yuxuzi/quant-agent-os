# Settings for the Quant Analytics tutorials, for bash or zsh. Source it in every terminal you use,
# from any folder:
#   source /path/to/quant-agent-os/examples/analytics-tutorials/env.sh
# Everything the tutorials create is in one folder, $QAOS_TUT: `rm -rf "$QAOS_TUT"` removes it all.

if [ -n "${BASH_SOURCE:-}" ]; then
  _qaos_env="${BASH_SOURCE[0]}"
else
  _qaos_env="${(%):-%x}"  # zsh
fi
export REPO="$(cd "$(dirname "$_qaos_env")/../.." && pwd)"
unset _qaos_env
export DATA="$REPO/examples/analytics-tutorials/data"
export QAOS_TUT="${QAOS_TUT:-$HOME/qaos-analytics}"  # set QAOS_TUT first to use another folder
export DESK="$QAOS_TUT/desk"
export QUANT_AGENT_OS_HOME="$QAOS_TUT/home"
mkdir -p "$DESK" "$QUANT_AGENT_OS_HOME"

# `qaos`, `cleaning`, and `walkthrough` run from your clone, whatever folder you are in.
qaos() { uv run --quiet --project "$REPO" qaos "$@"; }
cleaning() { uv run --quiet --project "$REPO" python -m quant_toolbox.cleaning "$@"; }
walkthrough() { uv run --quiet --project "$REPO" python "$REPO/examples/analytics-tutorials/walkthrough.py" "$@"; }

echo "REPO=$REPO  (your clone)"
echo "DESK=$DESK  (start Claude Code here)"
echo "QUANT_AGENT_OS_HOME=$QUANT_AGENT_OS_HOME  (the datasets and the record of every call)"
printf 'In a new terminal, first run: source %q\n' "$REPO/examples/analytics-tutorials/env.sh"
