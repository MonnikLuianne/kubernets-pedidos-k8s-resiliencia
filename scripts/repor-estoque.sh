#!/usr/bin/env bash
# Volta o estoque para os valores iniciais (os testes e a gravação vão consumindo os produtos).
# Uso: ./scripts/repor-estoque.sh               (só repõe o estoque)
#      ./scripts/repor-estoque.sh --zerar       (também apaga os pedidos e reinicia a numeração)
set -euo pipefail

SQL="UPDATE estoque SET quantidade = CASE produto
       WHEN 'hamburguer' THEN 100 WHEN 'batata' THEN 150
       WHEN 'refrigerante' THEN 200 WHEN 'milkshake' THEN 80
       ELSE quantidade END;"
if [[ "${1:-}" == "--zerar" ]]; then
  SQL="$SQL TRUNCATE pedidos RESTART IDENTITY;"
fi

kubectl exec postgres-0 -- psql -U app -d lanchonete -c "$SQL" -c "SELECT * FROM estoque ORDER BY produto;"
