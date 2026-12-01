#!/bin/bash
# Runs once, on the first start of an empty Mongo volume (after init-mongo.js made the qiaoqiaoyun user).
set -e
if [ -f /docker-entrypoint-initdb.d/qiaoqiaoyun.archive.gz ]; then
  mongorestore --quiet --gzip --archive=/docker-entrypoint-initdb.d/qiaoqiaoyun.archive.gz --nsInclude='qiaoqiaoyun.*'
fi
