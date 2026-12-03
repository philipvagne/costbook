#!/bin/sh
# Starts the front end dev server on http://localhost:5173
# Run from Git Bash:  ./scripts/start-frontend.sh
cd "$(dirname "$0")/../frontend" || exit 1
[ -d node_modules ] || npm install
exec npm run dev
