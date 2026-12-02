#!/bin/sh
set -eu

mkdir -p /data/tender_documents /data/company_documents
chown app:app /data /data/tender_documents /data/company_documents
exec gosu app "$@"
