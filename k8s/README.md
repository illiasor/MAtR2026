# SunSub Kubernetes / K3s Deployment Guide

Маніфести розгортають усю систему SunSub в ізольований namespace `sunsub` без змін у коді мікросервісів.

## Структура маніфестів
- `00-namespace-config.yaml` — `Namespace`, `ConfigMap`, `Secret` та скрипт ініціалізації 4 баз даних (`postgres-initdb`).
- `10-infra.yaml` — `PostgreSQL 16.2` (з PVC), `Redis 7.2`, `RabbitMQ 3.12` (з PVC), `Mailpit`.
- `20-microservices.yaml` — `auth-service`, `subscriptions-service`, `sharing-service`, `notifications-service` з `/health` readiness-пробами.
- `30-frontend-ingress.yaml` — `frontend` (Nginx + reverse proxy до всіх сервісів) на `NodePort 30080` та `Ingress`.

## Швидкий запуск у k3s / Docker Desktop Kubernetes

1. Зібрати Docker-образи всіх сервісів:
   ```bash
   docker compose build
   ```
2. *(Лише для k3s на Linux)* Імпортувати локальні образи у containerd k3s:
   ```bash
   docker save project-auth-service:latest project-subscriptions-service:latest project-sharing-service:latest project-notifications-service:latest project-frontend:latest | sudo k3s ctr images import -
   ```
3. Застосувати маніфести:
   ```bash
   kubectl apply -f k8s/
   ```
4. Перевірити статус подів:
   ```bash
   kubectl get pods -n sunsub
   ```
5. Відкрити веб-інтерфейс:
   - Через Ingress: `http://localhost/`
   - Через NodePort: `http://localhost:30080/`
