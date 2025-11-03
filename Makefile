\.PHONY: venv run freeze

venv:
	python3 -m venv .venv && . .venv/bin/activate && pip install -U pip && pip install -r requirements.txt

run:
	. .venv/bin/activate && python agent.py

freeze:
	. .venv/bin/activate && pip freeze > requirements.txt
