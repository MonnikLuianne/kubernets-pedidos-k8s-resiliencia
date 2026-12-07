# Decisões e desafios

Cada integrante anota aqui o que fez, as decisões e os problemas encontrados.
Esse arquivo vai virar a seção de implementação do relatório.

## Monnik – 01/12/2026

- **O que fiz:** implementei os microsserviços de Pedidos e Estoque (FastAPI), o cliente, os Dockerfiles e o docker-compose para testes locais. Testei a comunicação entre os serviços e a falha/recuperação do Estoque.

- **Decisão 1 – Descoberta de serviços pelo nome:** o Serviço de Pedidos acessa o Estoque por `http://estoque:8000`, sem IP fixo. No Docker Compose e no Kubernetes, o DNS interno resolve o nome do serviço. Assim, os pods podem ser recriados com IPs novos sem quebrar a comunicação.

- **Decisão 2 – Estado no banco, não na memória:** o estoque fica no PostgreSQL. Com várias réplicas, cada pod teria um estoque diferente se ele ficasse na memória. A reserva usa um `UPDATE ... WHERE quantidade >= x` atômico, que impede vender o mesmo item duas vezes quando várias réplicas atendem ao mesmo tempo.

- **Decisão 3 – Timeout e retentativas com backoff:** o Pedidos tenta chamar o Estoque até 3 vezes (esperando 0,2 s, 0,4 s e 0,8 s), para tolerar falhas momentâneas, como um pod sendo recriado. Limitação: se a resposta se perder depois de o estoque já ter sido descontado, a retentativa desconta de novo. Resolver isso exigiria idempotência.

- **Problema que apareceu:** com o Estoque desligado, o cliente travava até estourar o tempo e quebrava com `TimeoutError`. O log mostrou "Temporary failure in name resolution": o nome `estoque` deixou de existir na rede e a busca de DNS demorava para falhar, sem respeitar o timeout de 2 s de cada tentativa.

- **Como resolvi:** adicionei um prazo total de 5 s às retentativas do Pedidos, que agora responde 503 rapidamente, e tratei o `TimeoutError` no cliente. Testado: com o Estoque parado, os 3 pedidos retornaram 503; ao religar, voltaram a funcionar normalmente. Os pedidos continuaram a numeração (#41 em diante), confirmando que os dados persistem no PostgreSQL.

## Franciélio – 05/12/2026

- **O que fiz:** escrevi os manifests do Kubernetes (`k8s/`), os scripts de apoio (`scripts/`) e o passo a passo (`docs/passo-a-passo-k8s.md`). Testei as três demonstrações no minikube (Kubernetes 1.37, 1 nó, 4 CPUs): balanceamento de carga, self-healing e HPA.

- **Decisão 4 – Três probes com papéis diferentes:** *startupProbe* em `/health` dá até 60 s para o pod subir (o app espera o banco antes de abrir a porta); enquanto ela não passa, a liveness não roda e o pod não é morto à toa. *Liveness* em `/health` não consulta o banco: se o banco caísse e a liveness dependesse dele, o Kubernetes reiniciaria todos os pods em cascata sem resolver nada. *Readiness* em `/ready` consulta o banco: se falhar, o pod só sai do Service (para de receber tráfego), mas não é reiniciado. Usei `timeoutSeconds: 3` na liveness por precaução: sob carga a CPU fica no limite e o padrão de 1 s poderia reiniciar pods saudáveis no meio do teste do HPA.

- **Decisão 5 – Recursos e regra do HPA:** cada pod pede `requests.cpu: 100m` (base do cálculo do HPA) com limite de 500m. O HPA do Pedidos vai de 2 a 6 réplicas, com alvo de 50% de CPU. O mínimo é 2 (e não 1) para que o balanceamento apareça desde o início e a queda de um pod não derrube o serviço. Reduzi a janela de estabilização da redução de 5 min (padrão) para 60 s, para a volta ao mínimo caber no vídeo. Em produção, uma janela maior evita *flapping*.

- **Decisão 6 – PostgreSQL em StatefulSet com volume persistente:** é o único componente com estado. O volume (PVC de 1 Gi) sobrevive à recriação do pod do banco. Ficou com 1 réplica: replicar o banco estava fora do escopo, então ele é um ponto único de falha (limitação assumida).

- **Decisão 7 – Imagens locais com tag fixa:** as imagens são construídas dentro do minikube (`minikube image build`) com tag `1.0` e `imagePullPolicy: IfNotPresent`. Com a tag `latest`, o Kubernetes tentaria baixar a imagem do Docker Hub e o pod ficaria em `ErrImagePull`.

- **Decisão 8 – Pedidos exposto por NodePort; Estoque e banco só internos (ClusterIP):** só a porta de entrada fica acessível de fora do cluster.

- **Problema 1 – `kubectl port-forward` não balanceia:** no primeiro teste, os 20 pedidos caíram no mesmo pod. O port-forward conecta direto em um pod e ignora o Service. **Solução:** acessar pelo NodePort, com o túnel de `minikube service pedidos --url` (que passa pelo kube-proxy), ou rodar o cliente dentro do cluster (`scripts/cliente-no-cluster.sh`). Assim a divisão ficou 10/10.

- **Problema 2 – HPA com `<unknown>` no início:** nos primeiros ~60 s o HPA registrou `FailedGetResourceMetric`, porque o metrics-server ainda não tinha medidas. **Solução:** esperar ~1 min antes do teste de carga e conferir com `kubectl top pods`.

- **Problema 3 – Estoque acabando durante os testes:** depois de várias rodadas, os pedidos passaram a voltar `409 Estoque insuficiente`, o que poluiria o vídeo. **Solução:** `scripts/repor-estoque.sh`, que volta o estoque aos valores iniciais pelo `psql` do pod do banco.

- **Problema 4 – O cliente termina rápido demais para mostrar o pod novo:** os 150 pedidos do `cliente.py` acabam em ~3 s, antes de o pod substituto ficar pronto. **Solução:** `scripts/observar.py`, que faz um pedido a cada 0,4 s sem parar e mostra os pods que atenderam (ou o erro).

- **Problema 5 – A redução demorou mais que a janela de 60 s:** desligada a carga, o HPA levou ~3,5 min para voltar a 2 réplicas. O metrics-server do minikube mede a CPU em janelas de ~1 min, então o HPA continuou vendo a média antiga (34%) por um tempo, mesmo com os pods já em 5m. Só depois disso a janela de estabilização de 60 s começou a contar. **Solução:** nenhuma mudança no sistema; na gravação, acelerar esse trecho.

- **Resultados medidos:**
  - Balanceamento: 20 pedidos divididos 10/10 entre os pods do Pedidos e 12/8 entre os do Estoque, sem erros.
  - Pod do Pedidos apagado com tráfego: o substituto nasceu em 1 s e ficou pronto em ~5 s. Nenhum pedido falhou.
  - Todos os pods do Estoque apagados: **1 pedido** recebeu 503 (as retentativas se esgotaram em 3,5 s); ~5 s depois, dois pods novos já atendiam, sem intervenção manual.
  - Processo morto dentro do contêiner (`kill 1`): o kubelet reiniciou o contêiner (RESTARTS 0 → 1) e ele voltou a ficar pronto em ~4 s.
  - HPA: com o gerador de carga ligado, a CPU foi a 193% do alvo e o Pedidos escalou de **2 para 6 réplicas** em ~60 s, sem nenhum reinício de pod sob carga. Com a carga desligada, voltou para **2** em ~3,5 min (6 → 5 → 2).

- **Limitações:** banco sem réplica; HPA só no Pedidos (o `/carga` só existe nele); cluster de 1 nó, então a falha de um nó inteiro não foi demonstrada.
