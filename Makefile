PY := .venv/Scripts/python.exe
ARGS ?=

.PHONY: help setup run preview test-cam clean

help:
	@echo "make setup     - cree le venv, installe les dependances, telecharge le modele"
	@echo "make run       - lance vers la camera virtuelle (ARGS='--camera 1' pour options)"
	@echo "make preview   - idem avec fenetre d'apercu locale"
	@echo "make test-cam  - apercu seul, sans camera virtuelle"
	@echo "make clean     - supprime le venv et les emojis generes"

setup: $(PY) models/hand_landmarker.task

$(PY):
	python -m venv .venv
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -r requirements.txt

models/hand_landmarker.task:
	mkdir -p models
	curl -L -o $@ https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task

run: setup
	$(PY) main.py $(ARGS)

preview: setup
	$(PY) main.py --preview $(ARGS)

test-cam: setup
	$(PY) main.py --no-vcam $(ARGS)

clean:
	rm -rf .venv emojis
