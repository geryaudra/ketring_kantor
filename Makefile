.PHONY: install test cov lint up down e2e demo load dev-up dev-down
SERVICES := gateway catalog order payment notification recommendation

install:
	pip install -r requirements-dev.txt

test:            ## tes unit semua layanan + pustaka bersama
	python -m pytest libs/platform_kit/tests -p no:cacheprovider
	@for s in $(SERVICES); do echo "== $$s"; (cd services/$$s && python -m pytest tests -p no:cacheprovider) || exit 1; done

cov:             ## cakupan tes per layanan
	@for s in $(SERVICES); do echo "== $$s"; (cd services/$$s && python -m pytest tests -p no:cacheprovider --cov=app --cov-report=term-missing:skip-covered | tail -8) || exit 1; done

lint:
	ruff check .

up:              ## satu perintah menjalankan seluruh sistem
	docker compose up --build -d --wait
down:
	docker compose down -v

e2e:             ## uji ujung-ke-ujung + chaos terhadap docker compose
	E2E_BASE_URL=http://localhost:8000 E2E_STOP_CMD="docker compose stop {svc}" E2E_START_CMD="docker compose start {svc}" python -m pytest tests/e2e -v -p no:cacheprovider

load:
	python scripts/loadtest.py --base http://localhost:8000

dev-up:          ## alternatif tanpa Docker (fakeredis)
	python scripts/dev.py up
dev-down:
	python scripts/dev.py down
