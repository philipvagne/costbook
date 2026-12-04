#!/bin/sh
# Stops a leftover API process that is still holding port 8000.
# Run from Git Bash:  ./scripts/stop-api.sh        (another port:  ./scripts/stop-api.sh 8001)
#
# Why it exists: the API runs with --reload, which starts a "reloader" and a "worker". If the
# terminal is closed the wrong way, the worker can survive and keep port 8000 busy, and the next
# start fails with "address already in use". This only stops Python processes (the API); if
# something else holds the port it tells you what, and leaves it alone.
PORT="${1:-8000}"

# Process ids that are LISTENING on the port (the last column of netstat's output).
PIDS=$(netstat -ano | grep -E "[:.]$PORT[[:space:]].*LISTENING" | awk '{print $NF}' | sort -u)
if [ -z "$PIDS" ]; then
  echo "Nothing is listening on port $PORT. Nothing to stop."
  exit 0
fi

REFUSED=0
for PID in $PIDS; do
  # PowerShell does the process look-up and the stopping (taskkill's flags clash with Git Bash).
  powershell -NoProfile -Command "
    \$p = Get-CimInstance Win32_Process -Filter 'ProcessId=$PID'
    if (-not \$p) { Write-Host 'Process $PID is already gone (the port entry is stale).'; exit 0 }
    if (\$p.Name -notmatch 'python') {
      Write-Host ('Port $PORT is used by ' + \$p.Name + ' (process $PID), not by Python. Leaving it alone.')
      exit 2
    }
    # Also stop the reloader that started it, if it is still alive.
    \$parent = Get-CimInstance Win32_Process -Filter ('ProcessId=' + \$p.ParentProcessId)
    \$ids = @($PID)
    if (\$parent -and \$parent.CommandLine -match 'uvicorn') { \$ids = @(\$parent.ProcessId) + \$ids }
    foreach (\$id in \$ids) {
      Write-Host ('Stopping process ' + \$id)
      Stop-Process -Id \$id -Force -ErrorAction SilentlyContinue
    }
  " || REFUSED=1
done

if [ "$REFUSED" = 1 ]; then
  exit 2 # something that is not the API holds the port, see the message above
fi

sleep 1
if netstat -ano | grep -E "[:.]$PORT[[:space:]].*LISTENING" > /dev/null; then
  echo "Port $PORT is still busy. Try again, or restart the computer if it stays busy."
  exit 1
fi
echo "Port $PORT is free."
