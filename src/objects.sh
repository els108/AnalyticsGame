#!/bin/sh
set -eu
attempt=0
until mc alias set lake http://minio:9000 "$AWS_ACCESS_KEY_ID" "$AWS_SECRET_ACCESS_KEY" &&
      mc mb --ignore-existing lake/warehouse; do
    attempt=$((attempt + 1))
    [ "$attempt" -lt 60 ] || exit 1
    sleep 2
done

case "$1" in
    restore)
        test -d /bundle/shooter
        mc mirror --overwrite /bundle lake/warehouse
        ;;
    export)
        mkdir -p /export/warehouse
        mc mirror lake/warehouse /export/warehouse
        ;;
    init) ;;
    *) exit 2 ;;
esac
