#!/bin/zsh
cd "${0:A:h}"
PYTHONUNBUFFERED=1 .venv/bin/python radio.py "$@" 2>&1 | tee radio.log
