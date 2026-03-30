#!/usr/bin/env bash
set -euo pipefail

SERVER="root@45.87.107.177"
REMOTE_DIR="/opt/antidoom/app"
REMOTE_SRC="/opt/antidoom/app/src"

cd "$(dirname "$0")"

echo "==> Pack..."
tar -czf antidoom.tar.gz .

echo "==> Upload..."
scp antidoom.tar.gz "$SERVER:$REMOTE_DIR/antidoom.tar.gz"

echo "==> Deploy..."
ssh "$SERVER" "
  set -e;
  cd $REMOTE_DIR;

  rm -rf src_new;
  mkdir -p src_new;
  tar -xzf antidoom.tar.gz -C src_new;
  rm -f antidoom.tar.gz;

  # если .env.prod уже лежит в старой папке — сохраним его
  if [ -f $REMOTE_SRC/.env.prod ] && [ ! -f $REMOTE_DIR/src_new/.env.prod ]; then
    cp $REMOTE_SRC/.env.prod $REMOTE_DIR/src_new/.env.prod;
  fi

  rm -rf $REMOTE_SRC;
  mv $REMOTE_DIR/src_new $REMOTE_SRC;

  cd $REMOTE_SRC;
  ENV_FILE=.env.prod docker compose up -d --build;
  docker compose ps;
"

echo "==> Done."
rm -f antidoom.tar.gz
