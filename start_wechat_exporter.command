#!/bin/zsh
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR" || exit 1
python3 "$SCRIPT_DIR/wechat_exporter.py" wizard
status=$?
echo
if [ "$status" -eq 0 ]; then
  echo "Finished."
else
  echo "Exited with status $status."
fi
read -r "?Press Enter to close..."
exit "$status"
