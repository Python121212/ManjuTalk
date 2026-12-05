# ManjuTalk developer shortcuts
PY := .venv/bin/python
.PHONY: help setup web test android-bundle apk clean

help:
	@echo "make setup          - create .venv and install dependencies"
	@echo "make web            - run the studio + API on :8000"
	@echo "make test           - run the test suite"
	@echo "make android-bundle - prepare Python sources for the APK"
	@echo "make apk            - build a signed release APK (needs Android SDK + keystore)"

setup:
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

web:
	.venv/bin/uvicorn manjutalk.api:app --host 0.0.0.0 --port 8000

test:
	$(PY) -m pytest tests -q

android-bundle:
	$(PY) scripts/make_android_bundle.py

apk: android-bundle
	cd androidApp && ./gradlew :app:assembleRelease

clean:
	rm -rf out androidApp/app/build .pytest_cache
