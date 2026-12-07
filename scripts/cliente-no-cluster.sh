#!/usr/bin/env bash
# Roda o cliente/cliente.py DENTRO do cluster, chamando o Service "pedidos".
# Alternativa que funciona em qualquer cluster (minikube, kind, Docker Desktop),
# sem depender de túnel ou NodePort acessível pelo Mac.
# Uso: ./scripts/cliente-no-cluster.sh [N]      (padrão: 20 pedidos)
set -euo pipefail
cd "$(dirname "$0")/.."
N="${1:-20}"

# Usa a imagem do Pedidos (já tem Python) e manda o script pela entrada padrão
kubectl run cliente-teste --rm -i --quiet --restart=Never \
  --image=pedidos:1.0 --image-pull-policy=IfNotPresent \
  -- python - --url http://pedidos:8000 --n "$N" < cliente/cliente.py
