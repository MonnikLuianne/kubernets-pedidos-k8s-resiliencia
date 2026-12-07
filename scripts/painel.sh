#!/usr/bin/env bash
# Painel ao vivo para a gravação: pods, HPA e uso de CPU, atualizado a cada 2 s.
# Uso: ./scripts/painel.sh      (Ctrl+C para sair)
while true; do
  saida=$(
    echo "=== $(date +%H:%M:%S) ============================================"
    kubectl get pods -l 'app in (pedidos,estoque,postgres)' \
      -o custom-columns='POD:.metadata.name,STATUS:.status.phase,PRONTO:.status.containerStatuses[0].ready,REINICIOS:.status.containerStatuses[0].restartCount' 2>&1
    echo
    kubectl get hpa pedidos 2>&1
    echo
    kubectl top pods -l 'app in (pedidos,estoque)' 2>/dev/null || echo "(métricas de CPU ainda carregando...)"
  )
  clear
  echo "$saida"
  sleep 2
done
