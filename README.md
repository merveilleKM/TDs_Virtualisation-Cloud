# EMIoT — Event Manager IoT

Projet de fin de module **Virtualisation & Cloud Computing** (rendu : 31 janvier 2027).

## Membre du groupe
- **Merveille** (monôme)

---

## Présentation

**EMIoT** (*Event Manager IoT*) est une application de supervision de capteurs IoT basée sur une architecture **microservices événementielle (Event-Driven)** et déployée sur **Kubernetes**.

Elle permet de :
- Simuler périodiquement des mesures de **température**, **humidité** et **qualité de l'air**.
- Ingérer les mesures via une **API REST** documentée en OpenAPI/Swagger.
- Acheminer et trier les événements de façon asynchrone via **RabbitMQ** (routing par *topic exchange*).
- Détecter les valeurs anormales selon des seuils configurables par variables d'environnement.
- Historiser les mesures et les alertes dans **MongoDB**.
- Visualiser les dernières valeurs, leur évolution temporelle et les anomalies sur un **tableau de bord web**.

URL publique prévue sur le cluster : `https://emiot-merveille.polytech-dijon.dev`

---

## Organisation du dépôt

```text
.
├── README.md          # Rapport global du projet (ce fichier)
├── tds/               # Travaux pratiques précédents (Terraform, Docker, K8s)
├── application/       # Code source, Dockerfiles, swagger.yaml, compose.yaml
│   └── README.md      # Architecture applicative, schémas de données, build & push images
└── kubernetes/        # Manifestes YAML organisés par type de ressource (Option 3)
    └── README.md      # Architecture K8s, déploiement et état du namespace
```

---

## Architecture globale

```mermaid
flowchart LR
    Cron["CronJob (1/min)\nevent-simulator"] -->|POST /api/events| API["API REST\n(Flask + Gunicorn)"]
    Browser["Navigateur"] -->|GET /| Front["Frontend\n(Nginx + HTML/CSS/JS)"]
    Browser -->|GET / POST /api/...| API
    API -->|publish sensor.raw| RMQ[("RabbitMQ\nTopic Exchange")]
    RMQ -->|sensor_raw| Triage["Service Triage"]
    Triage -->|sensor.temperature| RMQ
    Triage -->|sensor.humidity| RMQ
    Triage -->|sensor.air_quality| RMQ
    RMQ -->|sensor_temperature| Temp["Worker Temperature"]
    RMQ -->|sensor_humidity| Hum["Worker Humidity"]
    RMQ -->|sensor_air_quality| Air["Worker Air Quality"]
    Temp --> Mongo[("MongoDB")]
    Hum --> Mongo
    Air --> Mongo
    API -->|read| Mongo
```

---

## Technologies utilisées

| Couche | Technologie | Rôle |
|---|---|---|
| API REST | Python 3.12, Flask, Flask-CORS, Gunicorn | Réception et consultation des mesures |
| Workers & Simulateur | Python 3.12, Pika, PyMongo, Requests | Routage, détection d'anomalies, génération de données |
| Broker de messages | RabbitMQ 3.12 (management) | Communication asynchrone par topics |
| Base de données | MongoDB 7 | Historisation des événements et alertes |
| Frontend | HTML5, CSS3, JavaScript, Chart.js, Nginx Alpine | Tableau de bord de supervision |
| Conteneurisation | Docker & Docker Compose | Images légères et tests locaux |
| Orchestration | Kubernetes (GKE), Gateway API (`HTTPRoute`) | Déploiement, exposition et exécution planifiée (`CronJob`) |
| Documentation API | OpenAPI 3.0.3 (`application/swagger.yaml`) | Spécification des endpoints REST |

---

## Déroulé du projet

1. **Réorganisation du dépôt** : déplacement de tous les TDs existants dans `tds/`.
2. **Conception de l'architecture** : découpage en 7 microservices (`api`, `triage`, `temperature`, `humidity`, `air_quality`, `event_simulator`, `frontend`) + `RabbitMQ` + `MongoDB`.
3. **Implémentation et conteneurisation** : développement des services Python, du dashboard web et des `Dockerfile`s associés (`application/`).
4. **Spécification OpenAPI et validation locale** : rédaction de `application/swagger.yaml` et orchestration locale avec `application/compose.yaml`.
5. **Déclaration Kubernetes** : écriture des manifestes séparés par type de ressource (`config/`, `deployments/`, `services/`, `cronjobs/`, `networking/`).
6. **Déploiement sur le cluster** : push des images vers Google Artifact Registry, déploiement dans le namespace `merveille` et exposition via `HTTPRoute`.

---

## Partis pris techniques

- **Topic exchange RabbitMQ unique (`sensors_exchange`)** : découplage total entre l'API, le triage et les workers grâce aux routing keys `sensor.raw`, `sensor.temperature`, `sensor.humidity` et `sensor.air_quality`.
- **Acknowledge manuel et reconnexion automatique** : les workers utilisent `basic_ack` / `basic_nack` et réessaient la connexion à RabbitMQ/MongoDB au démarrage pour résister à l'ordre de lancement des pods.
- **Configuration injectée au runtime côté frontend** : `env.sh` génère `config.js` au démarrage de Nginx afin d'utiliser la même image Docker en local (`http://localhost:5000`) et sur Kubernetes (`""` pour passer par `/api` via l'`HTTPRoute`).
- **Séparation des manifestes Kubernetes par type (Option 3)** : dossiers `config/`, `deployments/`, `services/`, `cronjobs/`, `networking/` pour plus de lisibilité.
- **Seuils d'anomalies externalisés** : stockés dans le `ConfigMap` (`TEMP_MIN/MAX`, `HUM_MIN/MAX`, `AIR_MIN/MAX`) et modifiables sans reconstruire les images.
- **Documentation dédiée** :
  - Détails applicatifs, schéma MongoDB et build Docker : [application/README.md](application/README.md)
  - Détails Kubernetes et commandes `kubectl` : [kubernetes/README.md](kubernetes/README.md)

---

## Difficultés rencontrées et solutions

- **Note sur l'énoncé (Redis vs MongoDB)** : l'énoncé mentionne brièvement Redis à deux endroits par erreur alors que la base demandée est MongoDB. Tout le projet utilise donc MongoDB de bout en bout.
- **Injection de `API_URL` dans un frontend statique** : comme le JavaScript s'exécute côté navigateur, la variable d'environnement du conteneur n'est pas accessible directement. Un script `/docker-entrypoint.d/40-env.sh` génère `config.js` au démarrage de Nginx (avec suppression des fins de ligne Windows `\r` dans le `Dockerfile`).
- **Convention de nommage Kubernetes (DNS-1123)** : les noms de ressources Kubernetes ne peuvent pas contenir d'underscore (`_`), le déploiement du service `air_quality` est donc nommé `air-quality-deployment`.
- **Gestion des erreurs `InvalidImageName` / tags** : attention à bien remplacer tout placeholder par le tag réel (`:merveille`) dans les manifestes et les tags Docker.

---

## Points d'amélioration possibles

- **Persistance MongoDB** : remplacer `emptyDir` par un `PersistentVolumeClaim` (`StatefulSet`) pour conserver les données en cas de redémarrage du pod.
- **Sécurité des secrets** : utiliser `SealedSecrets` ou `ExternalSecrets` au lieu d'un `Secret` en clair dans Git.
- **Index MongoDB & rétention** : ajouter des index sur `(type, timestamp)` et un index TTL pour limiter la taille des collections.
- **Tests automatisés & CI/CD** : ajouter des tests unitaires/intégration et une pipeline GitHub Actions pour builder, tester et pousser les images automatiquement.
- **Observabilité** : exposer des métriques Prometheus et un dashboard Grafana (latence, taux d'erreurs, profondeur des queues RabbitMQ).
- **Haute disponibilité** : augmenter le nombre de réplicas sur `api` et les workers + ajouter des `HorizontalPodAutoscaler`.
