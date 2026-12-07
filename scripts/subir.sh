#!/usr/bin/env bash
# Sobe o sistema inteiro no minikube: cluster, metrics-server, imagens e manifests.
# Uso: ./scripts/subir.sh
set -euo pipefail
cd "$(dirname "$0")/.."

run() { echo -e "\n\033[1;36m\$ $*\033[0m"; "$@"; }

if ! minikube status >/dev/null 2>&1; then
  run minikube start --driver=docker --cpus=4 --memory=4096
fi

# O HPA lê a CPU dos pods pelo metrics-server
run minikube addons enable metrics-server

# Constrói as imagens direto dentro do minikube (o cluster não enxerga as imagens do Docker do Mac)
run minikube image build -t pedidos:1.0 ./pedidos
run minikube image build -t estoque:1.0 ./estoque

run kubectl apply -f k8s/

run kubectl rollout status statefulset/postgres --timeout=180s
run kubectl rollout status deployment/estoque --timeout=180s
run kubectl rollout status deployment/pedidos --timeout=180s

# Pod pronto não quer dizer Service roteando: o kube-proxy leva alguns segundos para criar as regras.
# Testado: chamar logo em seguida deu "Connection refused"; segundos depois, funcionou.
echo -e "\nEsperando o Service 'pedidos' começar a rotear..."
until kubectl get endpointslices -l kubernetes.io/service-name=pedidos \
        -o jsonpath='{.items[*].endpoints[*].conditions.ready}' | grep -q true; do
  sleep 1
done
sleep 5

run kubectl get pods,svc,hpa -o wide
echo -e "\nPronto. Próximos passos: docs/passo-a-passo-k8s.md"
