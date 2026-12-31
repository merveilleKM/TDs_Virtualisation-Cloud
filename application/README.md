# Application EMIoT — Microservices

Ce dossier regroupe les 7 microservices de l'application **EMIoT**, leur spécification OpenAPI (`swagger.yaml`) et un fichier `compose.yaml` pour les tests locaux.

---

## Répartition des fonctionnalités

| Dossier | Rôle | Dépendances | Port |
|---|---|---|---|
| `api/` | API REST (Flask + Gunicorn) : reçoit les mesures (`POST /api/events`), les publie vers RabbitMQ (`sensor_raw`), et expose les données/alertes/statistiques depuis MongoDB. | RabbitMQ, MongoDB | `5000` |
| `triage/` | Consomme la file `sensor_raw`, valide le champ `type` et republie chaque message vers `sensors_exchange` avec la clé `sensor.<type>`. | RabbitMQ | — |
| `temperature/` | Consomme `sensor_temperature`, vérifie les seuils `TEMP_MIN` / `TEMP_MAX`, marque les anomalies et enregistre dans MongoDB. | RabbitMQ, MongoDB | — |
| `humidity/` | Consomme `sensor_humidity`, vérifie les seuils `HUM_MIN` / `HUM_MAX`, marque les anomalies et enregistre dans MongoDB. | RabbitMQ, MongoDB | — |
| `air_quality/` | Consomme `sensor_air_quality`, vérifie les seuils `AIR_MIN` / `AIR_MAX`, marque les anomalies et enregistre dans MongoDB. | RabbitMQ, MongoDB | — |
| `event_simulator/` | Génère aléatoirement des mesures (température, humidité, qualité de l'air, ~25 % d'anomalies) et les envoie en `POST` à l'API. | API | — |
| `frontend/` | Dashboard web (HTML/CSS/JS + Chart.js) servi par Nginx Alpine, avec injection de `API_URL` au démarrage (`env.sh`). | API | `80` |

---

## Interconnexions (flux événementiel)

```mermaid
sequenceDiagram
    participant Sim as event_simulator / UI
    participant API as api (Flask)
    participant RMQ as RabbitMQ (sensors_exchange)
    participant Tri as triage
    participant Wkr as temperature / humidity / air_quality
    participant DB as MongoDB

    Sim->>API: POST /api/events (JSON)
    API->>RMQ: publish routing_key="sensor.raw" (queue: sensor_raw)
    API-->>Sim: 202 Accepted (event_id)
    RMQ->>Tri: consume sensor_raw
    Tri->>RMQ: publish routing_key="sensor.<type>"
    RMQ->>Wkr: consume sensor_<type>
    Wkr->>DB: insert events (+ alerts si anomalie)
    Sim->>API: GET /api/events, /api/events/latest, /api/alerts, /api/stats
    API->>DB: query sorted by timestamp DESC
    API-->>Sim: 200 OK (JSON)
```

### Configuration RabbitMQ
- **Exchange :** `sensors_exchange` (type `topic`, durable)
- **Files et clés de routage :**
  - `sensor_raw` ← `sensor.raw`
  - `sensor_temperature` ← `sensor.temperature`
  - `sensor_humidity` ← `sensor.humidity`
  - `sensor_air_quality` ← `sensor.air_quality`

---

## Schéma de données (MongoDB)

Base de données : **`emiot`** (`MONGO_DB`).

### Collection `events` (toutes les mesures traitées)
```json
{
  "event_id": "550e8400-e29b-41d4-a716-446655440000",
  "sensor_id": "sensor-001",
  "type": "temperature",
  "value": 38.4,
  "unit": "celsius",
  "timestamp": "2026-12-28T22:15:00Z",
  "processed_at": "2026-12-28T22:15:00.245123Z",
  "is_anomaly": true,
  "anomaly_reason": "Temperature too high (38.4 > 35.0)",
  "threshold_min": 10.0,
  "threshold_max": 35.0
}
```

### Collection `alerts` (sous-ensemble des anomalies)
Même structure que `events`, insérée uniquement lorsque `is_anomaly` vaut `true`.

### Seuils par défaut (configurables par variables d'environnement)
| Type | Variables | Défaut | Unité |
|---|---|---|---|
| `temperature` | `TEMP_MIN` / `TEMP_MAX` | `10` / `35` | `celsius` |
| `humidity` | `HUM_MIN` / `HUM_MAX` | `30` / `70` | `percent` |
| `air_quality` | `AIR_MIN` / `AIR_MAX` | `0` / `100` | `aqi` |

---

## Documentation API (Swagger / OpenAPI)

La spécification complète OpenAPI 3.0.3 se trouve dans [`swagger.yaml`](swagger.yaml) (importable dans [Swagger Editor](https://editor.swagger.io/)).

Endpoints principaux :
- `GET /api/health` — statut de l'API, MongoDB et RabbitMQ
- `POST /api/events` — ingestion d'une mesure capteur
- `GET /api/events?type=...&anomaly=...&limit=...` — historique filtrable
- `GET /api/events/latest` — dernière mesure par catégorie
- `GET /api/alerts?type=...&limit=...` — anomalies détectées
- `GET /api/stats` — compteurs agrégés

---

## Tester en local avec Docker Compose

Depuis le dossier `application/` :

```bash
# 1. Créer le fichier d'environnement local (non suivi par Git)
cp .env.example .env
# Adapter RABBITMQ_USER, RABBITMQ_PASSWORD, MONGO_USER, MONGO_PASSWORD si besoin

# 2. Démarrer toute la stack (build inclus)
docker compose up -d --build

# 3. Générer un lot de 10 événements de test
docker compose run --rm event_simulator

# 4. Vérifier les logs
docker compose logs -f

# 5. Arrêter et nettoyer
docker compose down
```

- Dashboard : `http://localhost:8080`
- API : `http://localhost:5000/api/health`
- Console RabbitMQ : `http://localhost:15672` (identifiants définis dans `application/.env`)

---

## Construire et pousser les images vers Google Artifact Registry

Prérequis d'authentification Docker vers Artifact Registry :
```bash
gcloud auth configure-docker europe-west1-docker.pkg.dev
```

Depuis le dossier `application/` :

```bash
REGISTRY="europe-west1-docker.pkg.dev/polytech-dijon/polytech-dijon"
TAG="merveille"

# Build & Tag de chaque microservice
docker build -t $REGISTRY/emiot-api:$TAG ./api
docker build -t $REGISTRY/emiot-triage:$TAG ./triage
docker build -t $REGISTRY/emiot-temperature:$TAG ./temperature
docker build -t $REGISTRY/emiot-humidity:$TAG ./humidity
docker build -t $REGISTRY/emiot-air-quality:$TAG ./air_quality
docker build -t $REGISTRY/emiot-event-simulator:$TAG ./event_simulator
docker build -t $REGISTRY/emiot-frontend:$TAG ./frontend

# Push de toutes les images
docker push $REGISTRY/emiot-api:$TAG
docker push $REGISTRY/emiot-triage:$TAG
docker push $REGISTRY/emiot-temperature:$TAG
docker push $REGISTRY/emiot-humidity:$TAG
docker push $REGISTRY/emiot-air-quality:$TAG
docker push $REGISTRY/emiot-event-simulator:$TAG
docker push $REGISTRY/emiot-frontend:$TAG
```

*(Sous PowerShell, remplace `$REGISTRY` / `$TAG` par `$REGISTRY = "..."` / `$TAG = "merveille"` et `docker build -t "$REGISTRY/emiot-api:$TAG" ./api`.)*

Vérification dans Artifact Registry :
```bash
gcloud artifacts docker images list europe-west1-docker.pkg.dev/polytech-dijon/polytech-dijon --include-tags | grep emiot-
```
