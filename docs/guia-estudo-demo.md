# Guia de estudo e roteiro da demonstração

Duas partes:

- **Parte A – Estudar:** do zero até o sistema funcionando, uma etapa por vez. Cada etapa traz o comando,
  o que ele faz, o que aprender, onde olhar no código e um experimento para você mexer.
- **Parte B – Apresentar:** a sua parte na apresentação (7 min 30 s), com o vídeo de 5 minutos da
  demonstração: o que gravar, o que acelerar e o plano para fazer ao vivo.

Todos os tempos foram medidos neste Mac em 07/12/2026 (minikube com 4 CPUs e 4 GB).
Para problemas comuns, veja a seção 10 de [passo-a-passo-k8s.md](passo-a-passo-k8s.md).

---

## O mapa do sistema

```
Mac: cliente.py, observar.py, curl
  │  http://127.0.0.1:PORTA        ← túnel aberto por "minikube service pedidos --url"
  ▼
Service "pedidos" (NodePort 30080) ──balanceia──► pods do Pedidos (2 a 6, quem decide é o HPA)
                                                      │ http://estoque:8000   (nome resolvido pelo DNS do cluster)
                                                      ▼
Service "estoque" (ClusterIP) ───────balanceia──► pods do Estoque (2)
                                                      │ postgres:5432
                                                      ▼
Service "postgres" ─────────────────────────────► postgres-0 (StatefulSet) + volume de 1 Gi (PVC)
```

**A ideia que explica tudo:** nos arquivos YAML você descreve o *estado desejado*: "quero 2 pods do Estoque".
Os controladores do Kubernetes comparam isso o tempo todo com o *estado real* e corrigem a diferença.
Self-healing, balanceamento e HPA são esse mesmo laço de correção em ação.

---

# Parte A – Estudar, etapa por etapa

## Etapa 1 – Ligar o cluster

```bash
minikube start --driver=docker --cpus=4 --memory=4096
minikube addons enable metrics-server
kubectl config current-context
kubectl get nodes -o wide
```

| Comando | O que faz |
|---|---|
| `minikube start --driver=docker --cpus=4 --memory=4096` | Cria um cluster Kubernetes de **um nó** dentro de um contêiner do Docker Desktop. `--cpus` e `--memory` são os recursos desse nó: o HPA precisa de CPU sobrando para criar pods. |
| `minikube addons enable metrics-server` | Instala o coletor de CPU e memória dos pods. Sem ele, `kubectl top` não funciona e o HPA fica em `<unknown>`. |
| `kubectl config current-context` | Mostra com qual cluster o `kubectl` está falando. Tem que aparecer `minikube`. |
| `kubectl get nodes -o wide` | Lista as máquinas do cluster. Aqui há uma só, `minikube`, com o papel `control-plane`. `-o wide` mostra colunas extras, como o IP e o runtime de contêineres. |

**O que aprender**
- O `kubectl` é só um cliente: cada comando vira uma requisição HTTP para o **API server** do cluster.
- O **control plane** (API server, agendador e controladores) decide. O **kubelet**, em cada nó, executa os contêineres. No minikube, os dois ficam na mesma máquina.

## Etapa 2 – Construir as imagens

```bash
minikube image build -t pedidos:1.0 ./pedidos
minikube image build -t estoque:1.0 ./estoque
minikube image ls | grep -E 'pedidos|estoque'
```

- **O que faz:** lê o `Dockerfile` de cada pasta e gera a imagem **dentro do nó do minikube**. O nó tem o próprio runtime de contêineres (containerd) e não enxerga as imagens do Docker do Mac.
- **Onde olhar:**
  - [pedidos/Dockerfile](../pedidos/Dockerfile): parte do Python 3.12, instala as dependências e sobe o uvicorn na porta 8000.
  - [30-pedidos.yaml, linhas 21–22](../k8s/30-pedidos.yaml#L21-L22): `image: pedidos:1.0` com `imagePullPolicy: IfNotPresent`, que manda usar a imagem local em vez de baixar da internet.
- **O que aprender:**
  - A **imagem** é o pacote imutável; o **pod** é uma instância dela rodando.
  - Usamos a tag fixa `1.0` porque, com `latest`, o Kubernetes tentaria baixar a imagem do Docker Hub, onde ela não existe, e daria `ErrImagePull`.

## Etapa 3 – Aplicar os manifests

```bash
kubectl apply -f k8s/
kubectl get all
kubectl get deploy,rs,pods -l app=pedidos
kubectl get pvc
```

| Comando | O que faz |
|---|---|
| `kubectl apply -f k8s/` | Envia todos os YAML da pasta, em ordem alfabética (por isso os números 00, 10, 20…). É **declarativo**: rodar de novo não duplica nada; só aplica o que mudou (aparece `unchanged`). Não entra em subpastas, por isso o gerador de carga fica de fora. |
| `kubectl get all` | Lista pods, Services, Deployments, ReplicaSets, StatefulSets e HPAs. |
| `kubectl get deploy,rs,pods -l app=pedidos` | Mostra a cadeia **Deployment → ReplicaSet → Pods**. `-l app=pedidos` filtra pelo rótulo (label). |
| `kubectl get pvc` | Mostra o volume do banco (`dados-postgres-0`, 1 Gi, `Bound`). |

**O que cada arquivo cria**

| Arquivo | Cria | Por quê |
|---|---|---|
| [00-config.yaml](../k8s/00-config.yaml) | Secret (credenciais do banco) e ConfigMap (`ESTOQUE_URL`) | A mesma imagem roda em qualquer ambiente: a configuração entra por variáveis de ambiente. |
| [10-postgres.yaml](../k8s/10-postgres.yaml) | Service, StatefulSet e o volume (PVC) | O banco é o único componente com estado: precisa de nome fixo (`postgres-0`) e de um disco que sobreviva ao pod. |
| [20-estoque.yaml](../k8s/20-estoque.yaml) | Deployment com 2 réplicas e Service ClusterIP | Serviço sem estado, visível só dentro do cluster. |
| [30-pedidos.yaml](../k8s/30-pedidos.yaml) | Deployment e Service NodePort (30080) | A porta de entrada do sistema, acessível de fora do cluster. |
| [40-hpa-pedidos.yaml](../k8s/40-hpa-pedidos.yaml) | HPA | Escala o Pedidos de 2 a 6 réplicas pela CPU. |

**O que aprender**
- O Deployment não cria pods direto: ele cria um **ReplicaSet**, que mantém o número de pods. A cada atualização
  (por exemplo, `kubectl rollout restart`) nasce um ReplicaSet novo, e o antigo fica com 0 pods, guardado para um
  eventual `kubectl rollout undo`.
- O **Service** encontra os pods pelo **rótulo**: `selector: app: pedidos` ([30-pedidos.yaml, linhas 71–72](../k8s/30-pedidos.yaml#L71-L72)). Pod novo com o mesmo rótulo entra sozinho no balanceamento.
- A configuração vem do Secret e do ConfigMap ([linhas 26–36](../k8s/30-pedidos.yaml#L26-L36)).

**Mexa você mesmo**

```bash
kubectl exec deploy/pedidos -- env | grep -E 'DATABASE_URL|ESTOQUE_URL'   # as variáveis que o Kubernetes injetou
kubectl explain deployment.spec.replicas                                  # documentação de qualquer campo do YAML
```

`deploy/pedidos` escolhe um pod qualquer do Deployment. O `--` separa as opções do kubectl do comando que vai rodar dentro do contêiner.

## Etapa 4 – Esperar ficar pronto (probes)

```bash
kubectl rollout status deployment/pedidos
kubectl get pods
kubectl describe pod <nome-de-um-pod-do-pedidos>
```

- `rollout status`: espera até todas as réplicas ficarem prontas.
- Coluna `READY 1/1`: a **readiness probe** passou.
- `describe`: mostra as probes configuradas e, no fim, os **Events** do pod: agendado, imagem, criado, iniciado.

**As três probes** ([30-pedidos.yaml, linhas 37–52](../k8s/30-pedidos.yaml#L37-L52))

| Probe | Pergunta | Como verifica | Se falhar |
|---|---|---|---|
| startup | Já terminou de iniciar? | `/health` a cada 2 s, até 30 vezes (60 s) | Adia as outras duas até passar |
| liveness | O processo está vivo? | `/health` a cada 10 s; 3 falhas seguidas | **Reinicia** o contêiner (RESTARTS +1) |
| readiness | Pode receber tráfego? | `/ready` a cada 5 s; 2 falhas seguidas | **Tira o pod do Service**, sem reiniciar |

**Onde olhar no código**
- [pedidos/app.py, linhas 87–101](../pedidos/app.py#L87-L101): `/health` só responde "ok", não toca no banco. `/ready` faz `SELECT 1` no banco.
- [pedidos/app.py, linhas 28–52](../pedidos/app.py#L28-L52): ao subir, o serviço tenta conectar ao banco até 15 vezes (2 s entre tentativas). É por isso que existe a startup probe: ela dá esse tempo sem a liveness matar o pod.

**O que aprender**
- A liveness **não** consulta o banco de propósito. Se o banco cair, reiniciar os pods não resolve nada e só gera uma onda de reinícios. O experimento da etapa 7 prova isso.
- A ordem de subida importa: um pod que sobe com o banco fora do ar tenta por 30 s, desiste e é reiniciado pelo kubelet. Aconteceu no teste ao reiniciar o banco e os serviços ao mesmo tempo: o sistema se recuperou sozinho, mas alguns pods ficaram com RESTARTS 1.

## Etapa 5 – Acessar o sistema de fora do cluster

```bash
minikube service pedidos --url           # deixe ESTE terminal aberto; ele imprime http://127.0.0.1:PORTA
```

Em outro terminal:

```bash
URL=http://127.0.0.1:PORTA               # troque PORTA pelo número impresso
curl $URL/health
curl -X POST $URL/pedidos -H 'Content-Type: application/json' -d '{"produto":"hamburguer","quantidade":2}'
curl $URL/pedidos
```

- **Por que o túnel:** o Service NodePort abre a porta 30080 no nó. No macOS com o driver Docker, o IP do nó (192.168.49.2) não é acessível pelo Mac, então o minikube cria um túnel até `127.0.0.1`, numa porta aleatória. Fechou o terminal, o túnel cai.
- **A resposta do POST** traz `pedido_atendido_por` e `estoque_atendido_por`. É o nome do pod que atendeu (o hostname do contêiner, [pedidos/app.py, linha 21](../pedidos/app.py#L21)), e é assim que vemos o balanceamento.

**Siga um pedido pelo código** (o caminho mais importante para entender a aplicação)

1. [pedidos/app.py, linhas 104–119](../pedidos/app.py#L104-L119): `POST /pedidos` recebe o pedido.
2. [linhas 63–84](../pedidos/app.py#L63-L84): `reservar_estoque` chama `http://estoque:8000/estoque/reservar`, com timeout de 2 s, 3 tentativas (espera de 0,2, 0,4 e 0,8 s entre elas) e prazo total de 5 s. Se não der, devolve **503**.
3. [estoque/app.py, linhas 85–100](../estoque/app.py#L85-L100): o Estoque faz `UPDATE ... WHERE quantidade >= pedido` numa operação só. Com várias réplicas atendendo ao mesmo tempo, isso impede vender o mesmo item duas vezes. Se não houver estoque, devolve **409**; produto inexistente, **404**.
4. De volta ao Pedidos: o pedido é gravado no banco com o nome do pod que atendeu.

**Mexa você mesmo**

```bash
curl -X POST $URL/pedidos -H 'Content-Type: application/json' -d '{"produto":"pizza","quantidade":1}'   # 404
curl -X POST $URL/pedidos -H 'Content-Type: application/json' -d '{"produto":"batata","quantidade":0}'  # 422 (validação do FastAPI)
kubectl exec postgres-0 -- psql -U app -d lanchonete -c "SELECT atendido_por, count(*) FROM pedidos GROUP BY 1;"
```

A última linha mostra, direto do banco, quantos pedidos cada pod gravou.

## Etapa 6 – Balanceamento de carga

```bash
python3 cliente/cliente.py --url $URL --n 20
kubectl get pods -o wide
kubectl get endpointslices -l kubernetes.io/service-name=estoque
kubectl exec deploy/pedidos -- python -c "import socket; print(socket.gethostbyname('estoque'))"
kubectl get svc estoque
```

| Comando | O que mostra |
|---|---|
| `cliente.py --n 20` | 20 pedidos e, no fim, quantos cada pod atendeu, nos dois serviços |
| `get pods -o wide` | O IP de cada pod |
| `get endpointslices ...` | A lista de IPs de pods por trás do Service `estoque`. São os mesmos IPs do comando anterior. |
| `exec ... gethostbyname('estoque')` | O nome `estoque` resolve para o IP **do Service**, não de um pod… |
| `get svc estoque` | …que é este `CLUSTER-IP` aqui |

**O que aprender**
- **Há dois balanceamentos:** Mac → Pedidos (Service `pedidos`) e Pedidos → Estoque (Service `estoque`, interno).
- **Descoberta de serviços:** o Pedidos só conhece o nome `estoque` (ConfigMap). O DNS do cluster devolve o IP fixo do Service, e o kube-proxy sorteia um pod **a cada nova conexão**.
- **A divisão é aleatória:** com 20 pedidos já saiu 10/10, mas com 10 já saiu 8/2. Quanto maior a amostra, mais equilibrado.
- **Pegadinha:** `kubectl port-forward svc/pedidos 8080:8000` conecta direto em **um** pod e pula o Service. Testamos: 20 de 20 pedidos no mesmo pod.

**Mexa você mesmo**

```bash
kubectl scale deployment estoque --replicas=3
python3 cliente/cliente.py --url $URL --n 30      # medido: 11 / 10 / 9 entre os 3 pods do Estoque
kubectl scale deployment estoque --replicas=2     # volta ao normal
```

## Etapa 7 – Self-healing

Use três terminais lado a lado:

```bash
./scripts/painel.sh                                   # terminal 1: pods, HPA e CPU, atualizados a cada 2 s
python3 scripts/observar.py --url $URL                # terminal 2: um pedido a cada 0,4 s (Ctrl+C mostra o total)
```

No terminal 3, um cenário por vez:

```bash
kubectl delete pod <um-pod-do-pedidos>                # (a) mata um pod
kubectl delete pod -l app=estoque                     # (b) mata TODOS os pods do Estoque
kubectl exec <um-pod-do-pedidos> -- sh -c 'kill 1'    # (c) mata o processo dentro do contêiner
```

| Cenário | Quem conserta | Resultado medido |
|---|---|---|
| (a) um pod do Pedidos apagado | O controlador do Deployment vê 1 pod onde deviam ser 2 e cria outro, com nome novo | Pod novo em 1 s, pronto em ~5 s, **0 falhas**: o Service parou de mandar pedidos ao pod que estava morrendo |
| (b) os 2 pods do Estoque apagados | O mesmo controlador recria os dois | **1 pedido** com erro 503 (3,5 s tentando), pods novos atendendo ~5 s depois |
| (c) `kill 1` no contêiner | O **kubelet** reinicia o contêiner **no mesmo pod** | Mesmo nome, RESTARTS 0 → 1, pronto em 2 a 4 s |

**O que aprender**
- Pod apagado → o **controlador** cria **outro pod**. Contêiner que morreu → o **kubelet** reinicia **o mesmo pod**.
- No cenário (b), quem segurou a falha foram as retentativas do Pedidos ([pedidos/app.py, linhas 63–84](../pedidos/app.py#L63-L84)): o erro chega ao cliente só depois de ~3,5 s tentando.

**Experimento: derrubar o banco (readiness × liveness)**

Com o painel e o observador abertos:

```bash
kubectl scale statefulset postgres --replicas=0       # desliga o banco
# espere ~30 s olhando o painel
kubectl scale statefulset postgres --replicas=1       # liga de novo
```

Medido em 07/12:

| Momento | O que aconteceu |
|---|---|
| 0 s | Banco desligado |
| +3 s | Primeiro 503 no observador |
| +6 a +10 s | Os 4 pods (Pedidos e Estoque) passam para `0/1`, com **REINICIOS 0** |
| +12 s | O Service fica sem pods prontos: o observador mostra erro de conexão |
| +31 s | Banco ligado de novo |
| +35 s | Pedidos voltam a ser atendidos; a numeração continuou do #35 para o #36 |

**O que aprender**
- A readiness tirou os pods do balanceamento; a liveness não reiniciou ninguém, porque reiniciar não traria o banco de volta.
- O `postgres-0` voltou com o mesmo nome e o mesmo volume: os dados sobreviveram (StatefulSet + PVC).

## Etapa 8 – Autoescalonamento (HPA)

```bash
kubectl apply -f k8s/teste-carga/gerador-carga.yaml   # liga a carga
kubectl get hpa pedidos -w                            # acompanha ao vivo (-w = watch; Ctrl+C sai)
kubectl top pods -l app=pedidos                       # CPU de cada pod
kubectl delete -f k8s/teste-carga/gerador-carga.yaml  # desliga a carga
kubectl describe hpa pedidos                          # no fim, a seção Events conta cada decisão
```

**Onde olhar**
- [40-hpa-pedidos.yaml](../k8s/40-hpa-pedidos.yaml): mínimo 2, máximo 6, alvo de 50% de CPU e janela de redução de 60 s.
- [30-pedidos.yaml, linhas 53–60](../k8s/30-pedidos.yaml#L53-L60): `requests.cpu: 100m` é a base do cálculo; `limits.cpu: 500m` é o teto de cada pod.
- [pedidos/app.py, linhas 137–144](../pedidos/app.py#L137-L144): `/carga` gasta CPU de propósito.
- [gerador-carga.yaml, linhas 31–34](../k8s/teste-carga/gerador-carga.yaml#L31-L34): 4 laços chamando `/carga?ms=200` sem parar, de dentro do cluster e através do Service.

**A conta do HPA**

```
uso (%) = CPU usada pelo pod ÷ requests.cpu (100m)
réplicas desejadas = arredondar para cima( réplicas atuais × uso médio ÷ alvo )
```

Exemplo medido: 2 pods a 298% → 2 × 298 ÷ 50 = 11,9 → 12, limitado pelo máximo → **6**.

**Medido no ensaio de 07/12**

| Momento | O que aconteceu |
|---|---|
| 0 s | Gerador de carga ligado |
| 0 a 60 s | Nada muda no painel: o metrics-server ainda não fez a medição seguinte |
| +61 s | CPU medida: 298%. O HPA vai direto de 2 para 6 |
| +66 s | As 6 réplicas prontas, nenhuma reiniciada |
| desliga a carga | O HPA continua em 6 enquanto a CPU medida cai (343% → 70% → 7%) |
| +3 min 19 s depois de desligar | De volta a 2. Nenhum dos 186 pedidos feitos durante a redução falhou |

Nos Events do `kubectl describe hpa pedidos`, avisos `FailedGetResourceMetric` logo no começo são normais:
são do período `<unknown>`, logo depois de os pods subirem.

**Por que reduzir demora mais que subir:** o HPA espera 60 s de CPU baixa (a janela de estabilização), e o
metrics-server do minikube só atualiza a CPU a cada ~60 s. No total, ~3 min e 20 s. O padrão do Kubernetes é
esperar 5 min, para não ficar criando e apagando pods quando a carga oscila (*flapping*).

**Mexa você mesmo:** troque `averageUtilization: 50` por `30` no [40-hpa-pedidos.yaml](../k8s/40-hpa-pedidos.yaml#L21)
e rode `kubectl apply -f k8s/40-hpa-pedidos.yaml`. O `kubectl get hpa` passa a mostrar `/30%`, e o HPA escala mais cedo.
Volte para 50 e aplique de novo.

## Etapa 9 – Desligar

```bash
./scripts/derrubar.sh          # apaga os recursos do sistema; o volume do banco e o minikube continuam
./scripts/subir.sh             # sobe de novo: os pedidos antigos continuam no banco
./scripts/derrubar.sh --tudo   # apaga também o volume e para o minikube (libera memória do Mac)
```

O volume não é apagado junto com o StatefulSet: é uma proteção do Kubernetes para não perder dados por engano.

## O que cada script faz por você

| Script | Equivale a |
|---|---|
| `subir.sh` | Etapas 1 a 4, mais a espera até o Service começar a rotear (sem isso, o primeiro acesso dava `Connection refused`) |
| `painel.sh` | `kubectl get pods`, `kubectl get hpa` e `kubectl top pods` a cada 2 s |
| `observar.py` | Um `curl -X POST /pedidos` a cada 0,4 s, com cores e contagem no fim |
| `repor-estoque.sh [--zerar]` | Um `UPDATE` no banco que devolve o estoque inicial (com `--zerar`, apaga os pedidos e a numeração volta ao #1) |
| `cliente-no-cluster.sh` | Roda o `cliente.py` num pod temporário, dentro do cluster |
| `derrubar.sh [--tudo]` | Etapa 9 |

---

# Parte B – Sua parte na apresentação (7 min 30 s)

Divisão combinada com a Monnik:

| Slide | Tempo | Formato | Conteúdo |
|---|---|---|---|
| 7 · O cluster se reorganiza | 1 min 30 s | Falado | Estado desejado, probes, recriação de pods e HPA |
| 8 · Demonstração | 5 min | Vídeo narrado | Balanceamento com o `cliente.py`, pod apagado e recriado, HPA aumentando as réplicas (esperas aceleradas) |
| 9 · O que aprendemos | 1 min | Falado | Três desafios reais e o encerramento |

As falas completas e cronometradas estão no roteiro em PDF (`Roteiro-Apresentacao-Parte3-Franciélio.pdf`);
as notas dos slides têm a mesma fala.

## Antes de gravar (não conta no tempo)

1. `./scripts/subir.sh`: 61 s com o minikube parado; 7 s se já estiver no ar.
2. Se o minikube foi reiniciado, todos os pods aparecem com RESTARTS 1 (o nó reiniciou). Para começar do zero,
   troque os pods, **primeiro o banco e depois os serviços** (8 s no total; espere ~30 s para os pods antigos sumirem do painel):
   ```bash
   kubectl rollout restart statefulset/postgres && kubectl rollout status statefulset/postgres
   kubectl rollout restart deployment/estoque deployment/pedidos
   ```
   Os pods dos serviços são trocados um a um; o banco fica fora por alguns segundos, por isso faça antes de gravar.
   Não reinicie os três juntos: os serviços sobem antes do banco e alguns pods voltam a ficar com RESTARTS 1.
3. `./scripts/repor-estoque.sh --zerar` (estoque cheio, pedidos começando no #1).
4. Abra quatro terminais:
   - **A:** `minikube service pedidos --url` (minimize; só não feche).
   - **B:** `./scripts/painel.sh`.
   - **C:** o observador, que você liga na hora certa.
   - **D:** os comandos. Rode `URL=http://127.0.0.1:PORTA` em C e em D.
5. Espere o painel mostrar `cpu: X%/50%` no lugar de `<unknown>` (~30 a 60 s depois dos pods subirem).
6. Aumente a fonte e silencie as notificações. Painel (B) à esquerda; observador (C) e comandos (D) à direita.

## O vídeo do slide 8: o que gravar e o que acelerar

Grave a tela numa tomada só, seguindo a tabela (~8 min reais). No editor, acelere os dois trechos de espera do HPA.
Depois grave a narração por cima do vídeo editado, lendo o PDF: assim fica fácil acertar os 5 minutos.

| No vídeo | Faça (terminal D, salvo indicação) | Real | Velocidade | Deve aparecer |
|---|---|---|---|---|
| 0:00–0:20 | `kubectl get pods,svc,hpa` | ~20 s | 1× | 5 pods `1/1`, 3 Services, HPA com 2 réplicas |
| 0:20–1:10 | `python3 cliente/cliente.py --url $URL --n 20` | ~50 s | 1× | A divisão entre os pods nos dois serviços, `Erros: 0` |
| 1:10–1:50 | Terminal C: `python3 scripts/observar.py --url $URL`. Depois, `kubectl delete pod <um-pod-do-pedidos>` | ~40 s | 1× | Painel: surge um pod com nome novo (`Pending` → `Running`, PRONTO `false` → `true` em ~5 s); o apagado passa a `Succeeded` e some. Observador sem erro |
| 1:50–2:40 | `kubectl delete pod -l app=estoque`. No fim, Ctrl+C no terminal C | ~50 s | 1× | Um `503` vermelho e, ~5 s depois, verde com nomes novos do Estoque. `Total: N pedidos atendidos, 1 erros` |
| 2:40–3:00 | `kubectl apply -f k8s/teste-carga/gerador-carga.yaml` | ~20 s | 1× | — |
| 3:00–3:15 | Espere | ~60 s | **4×** | O painel quase não muda: o metrics-server mede a cada ~60 s |
| 3:15–3:45 | Mostre o painel | ~30 s | 1× | CPU ~300% e réplicas 2 → 6 de uma vez; as 6 prontas em ~66 s desde o `apply` |
| 3:45–4:10 | `kubectl delete -f k8s/teste-carga/gerador-carga.yaml` e espere | ~3 min 20 s | **8×** | CPU caindo e, no fim, réplicas 6 → 2 |
| 4:10–4:30 | `kubectl describe hpa pedidos` | ~20 s | 1× | Events: `New size: 6 ... above target` e `New size: 2 ... below target` |
| 4:30–4:50 | Painel de volta ao normal | ~20 s | 1× | — |

Total: ~4 min 50 s, com ~10 s de folga.

- Nos trechos acelerados, ponha na tela um aviso como "4×" ou "8×", para ficar claro que o tempo foi comprimido.
- Avisos `FailedGetResourceMetric` no topo dos Events do HPA são normais: são do período `<unknown>`, logo
  depois de os pods subirem.

## Se a demonstração tiver que ser ao vivo (5 min, sem edição)

Ao vivo não dá para acelerar, e a volta a 2 réplicas leva ~3 min 20 s: não cabe. Faça assim:

| Tempo | O quê |
|---|---|
| 0:00–1:00 | `kubectl get pods,svc,hpa` e `cliente.py --n 20` |
| 1:00–2:30 | Observador ligado; apague um pod do Pedidos e depois o Estoque inteiro |
| 2:30–4:15 | Ligue a carga. No minuto em que o painel fica parado, explique a conta do HPA. Mostre 2 → 6 |
| 4:15–5:00 | Desligue a carga e rode `kubectl describe hpa pedidos` (linha `New size: 6`). Diga: "em ~3 minutos ele volta sozinho para 2" |

## Se algo der errado na gravação

| Sintoma | O que fazer |
|---|---|
| `Connection refused` ou o túnel caiu | Rode de novo `minikube service pedidos --url` no terminal A e atualize a variável `URL` em C e D |
| Observador cheio de `409` amarelo | Acabou o estoque: `./scripts/repor-estoque.sh` |
| HPA em `<unknown>` | Espere ~1 min depois dos pods subirem; o metrics-server ainda não mediu |
| Pods com RESTARTS 1 logo no começo | O minikube foi reiniciado; veja o item 2 de "Antes de gravar" |
| Pod em `CrashLoopBackOff` | `kubectl logs <pod> --previous` mostra o erro da execução anterior |

## Se pedirem para mostrar o código

Uma frase por trecho, com o arquivo aberto no editor:
- *30-pedidos.yaml, réplicas e probes:* "Começa com 2 réplicas. A liveness pergunta se o processo está vivo; a readiness, se ele consegue acessar o banco."
- *30-pedidos.yaml, resources:* "O `requests` de 100m é a base da porcentagem do HPA. Sem ele, o HPA fica em unknown."
- *pedidos/app.py, `/health` e `/ready`:* "A liveness não olha o banco de propósito: se o banco cair, reiniciar o pod não resolve."
- *pedidos/app.py, `reservar_estoque`:* "Timeout, 3 tentativas e prazo de 5 s. Foi isso que segurou a queda do Estoque com 1 erro só."
- *estoque/app.py, `UPDATE`:* "Várias réplicas podem vender o mesmo item ao mesmo tempo; o UPDATE atômico no banco impede vender duas vezes."
- *40-hpa-pedidos.yaml:* "Mínimo 2, máximo 6, alvo de 50%. A janela de 60 s evita que o HPA reduza no primeiro segundo de calmaria."

---

## Confira se você entendeu

<details><summary>1. O que acontece se eu apagar o Service <code>estoque</code>, mas deixar os pods?</summary>
Os pods continuam rodando, mas o nome <code>estoque</code> deixa de existir no DNS: o Pedidos não acha mais o Estoque e devolve 503 (testado: <code>Name or service not known</code>, em 1,6 s). Ao recriar o Service com <code>kubectl apply -f k8s/20-estoque.yaml</code>, ele ganha outro IP, e o pedido seguinte já funciona, porque o Pedidos procura pelo nome, não pelo IP.
</details>

<details><summary>2. Por que o banco é StatefulSet, e o Pedidos e o Estoque são Deployment?</summary>
O banco guarda dados: precisa de nome estável (<code>postgres-0</code>) e de um volume próprio que sobreviva ao pod. Os outros dois não guardam nada na memória, então qualquer réplica serve a qualquer pedido.
</details>

<details><summary>3. Liveness ou readiness: qual tira o pod do balanceamento e qual reinicia?</summary>
A readiness tira do balanceamento; a liveness reinicia. Prova: com o banco desligado, os pods ficaram <code>0/1</code> com 0 reinícios.
</details>

<details><summary>4. O que o HPA faria com 3 pods a 80% de CPU?</summary>
3 × 80 ÷ 50 = 4,8 → arredonda para cima: 5 réplicas.
</details>

<details><summary>5. Por que o port-forward não serve para mostrar o balanceamento?</summary>
Ele conecta direto num único pod e pula o Service, que é quem balanceia.
</details>

<details><summary>6. Se os pods do Pedidos são trocados o tempo todo, como o Estoque não perde as reservas?</summary>
O estoque fica no PostgreSQL, não na memória dos pods, e a baixa é um <code>UPDATE</code> atômico. Qualquer pod lê e grava o mesmo dado.
</details>
