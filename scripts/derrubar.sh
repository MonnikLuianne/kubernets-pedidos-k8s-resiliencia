#!/usr/bin/env bash
# Remove tudo o que foi criado no cluster.
# Uso: ./scripts/derrubar.sh            (apaga os recursos, mantém o minikube)
#      ./scripts/derrubar.sh --tudo     (também apaga o volume do banco e para o minikube)
set -uo pipefail
cd "$(dirname "$0")/.."

kubectl delete -f k8s/teste-carga/gerador-carga.yaml --ignore-not-found
kubectl delete -f k8s/ --ignore-not-found

if [[ "${1:-}" == "--tudo" ]]; then
  # O volume do StatefulSet não é apagado junto com ele (proteção dos dados)
  kubectl delete pvc -l app=postgres --ignore-not-found
  minikube stop
fi
