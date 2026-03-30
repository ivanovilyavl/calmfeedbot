#!/bin/bash
set -e

PROJECT="/Users/ivanovilyavl/Desktop/antidoom-bot"
SERVER="root@209.131.70.121:/root/antidoom-bot/"

echo "🚀 Deploying to prod..."
cd "$PROJECT"

rsync -avz --delete 
--exclude '__MACOSX/' \
--exclude '.DS_Store' \
--exclude '__pycache__/' \
--exclude '*.pyc' \
--exclude 'users.json' \
--exclude 'digests.json' \
--exclude 'cache_store/' \
--exclude 'ptb_persistence.pkl' \
--exclude 'run.log' \
--exclude '.env' \
--exclude '.env.*' \
--exclude 'venv/' \
  "$PROJECT/" \
  "$SERVER"

echo "✅ Code synced to prod."
echo "👉 Now SSH to server and restart the bot."
