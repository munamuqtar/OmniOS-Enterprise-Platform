#!/bin/sh
# Regenerate the generated documentation: the database reference and the OpenAPI schema.
# Run from the repository root:  sh scripts/make_docs.sh
set -e
cd "$(dirname "$0")/../backend"
[ -f venv/bin/activate ] && . venv/bin/activate
python manage.py dbdocs --output ../docs/database.md
python manage.py spectacular --file ../docs/openapi.yml
echo "docs/database.md and docs/openapi.yml are up to date."
