# Les recettes sont executees par PowerShell, quel que soit le terminal d'ou tu lances make.
SHELL := powershell.exe
.SHELLFLAGS := -NoProfile -Command

PY := .venv/Scripts/python.exe
OBS_DIR := C:\Program Files\obs-studio\bin\64bit
MODEL_URL := https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
ARGS ?=

.PHONY: help setup run preview test-cam test-local clean

help:
	@Write-Host 'make setup      cree le venv, installe les dependances, telecharge le modele'
	@Write-Host 'make run        lance vers la camera virtuelle - options : make run ARGS="--camera 2"'
	@Write-Host 'make preview    idem avec fenetre apercu locale'
	@Write-Host 'make test-cam   ouvre OBS puis lance vers la camera virtuelle'
	@Write-Host 'make test-local apercu seul dans une fenetre, sans OBS'
	@Write-Host 'make clean      supprime le venv'

setup: $(PY) models/hand_landmarker.task

$(PY):
	python -m venv .venv
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -r requirements.txt

models/hand_landmarker.task:
	New-Item -ItemType Directory -Force models | Out-Null
	Invoke-WebRequest "$(MODEL_URL)" -OutFile $@

run: setup
	$(PY) main.py $(ARGS)

preview: setup
	$(PY) main.py --preview $(ARGS)

test-cam: setup
	if (-not (Get-Process obs64 -ErrorAction SilentlyContinue)) { Start-Process -FilePath "$(OBS_DIR)\obs64.exe" -WorkingDirectory "$(OBS_DIR)" -ArgumentList "--disable-shutdown-check" }
	$(PY) main.py $(ARGS)

test-local: setup
	$(PY) main.py --no-vcam $(ARGS)

clean:
	if (Test-Path .venv) { Remove-Item -Recurse -Force .venv }
