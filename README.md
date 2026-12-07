# Sistema de Pedidos Resiliente com Microsserviços no Kubernetes

Trabalho final da disciplina **Sistemas Distribuídos** — Departamento de Computação, Universidade Federal do Piauí (UFPI).
Professor: Dr. José Torres Neto · Período 2026.2

Um sistema de pedidos de uma lanchonete, dividido em dois microsserviços que se comunicam pela rede e compartilham
um banco de dados, implantado em um cluster **Kubernetes**. O foco do trabalho é a **resiliência**: o sistema
distribui a carga entre réplicas, se recupera sozinho de falhas e ajusta o número de réplicas conforme a demanda.

| Material | Link |
|---|---|
| Vídeos (apresentação e aplicação funcionando) | [Google Drive](https://drive.google.com/drive/folders/1C0TCvXJynA6kFz-r-oYyVnapaaZLatPA?usp=sharing) |
| Relatório técnico (formato SBC) | [`docs/relatorio.pdf`](docs/relatorio.pdf) |
| Passo a passo das demonstrações | [`docs/passo-a-passo-k8s.md`](docs/passo-a-passo-k8s.md) |
| Decisões, desafios e resultados medidos | [`docs/decisoes.md`](docs/decisoes.md) |

---

## Sumário

1. [Integrantes](#integrantes)
2. [Arquitetura](#arquitetura)
3. [Tecnologias](#tecnologias)
4. [Estrutura do repositório](#estrutura-do-repositório)
5. [Serviços e endpoints](#serviços-e-endpoints)
6. [Mecanismos de resiliência](#mecanismos-de-resiliência)
7. [Como executar](#como-executar)
8. [Resultados](#resultados)
9. [Decisões e desafios](#decisões-e-desafios)
10. [Limitações](#limitações)

---

## Integrantes

| Integrante | Responsabilidade |
|---|---|
| Kauan Francisco Santos Saraiva | Fundamentação dos conceitos de orquestração e introdução da apresentação |
| Monnik Luianne Oliveira Nascimento Veloso Barbosa | Microsserviços de Pedidos e Estoque, cliente, Docker e testes de falha |
| Franciélio Evangelista dos Santos Castro | Implantação no Kubernetes, sondas, HPA, scripts e demonstrações |

---

## Arquitetura

![Arquitetura do sistema](docs/arquitetura.png)

```
cliente ──► Service pedidos ──► Pods Pedidos ──► Service estoque ──► Pods Estoque
            (NodePort 30080)    (2 a 6, HPA)     (ClusterIP)         (2 réplicas)
                                     │                                     │
                                     └──────────► PostgreSQL ◄─────────────┘
                                                  (StatefulSet + volume)
```

1. O cliente envia `POST /pedidos` ao **Serviço de Pedidos**.
2. O Pedidos chama o **Serviço de Estoque** pelo nome (`http://estoque:8000`), que o DNS do cluster resolve.
3. O Estoque desconta a quantidade no **PostgreSQL** com uma operação atômica.
4. O Pedidos grava o pedido no banco e responde ao cliente.

Os dois serviços **não guardam estado na memória**, então podem ter várias réplicas. Toda resposta informa
**qual pod atendeu**, o que deixa o balanceamento de carga visível nos testes.

---

## Tecnologias

| Tecnologia | Uso |
|---|---|
| Python 3.12 + FastAPI | Implementação dos dois serviços (API HTTP com JSON) |
| PostgreSQL 16 | Estado compartilhado (estoque e pedidos) |
| Docker / Docker Compose | Imagens dos serviços e testes locais |
| Kubernetes (minikube) | Orquestração: Deployments, Services, StatefulSet, probes e HPA |
| metrics-server | Medição de CPU usada pelo HPA |

---

## Estrutura do repositório

```
pedidos/               Serviço de Pedidos (FastAPI) + Dockerfile
estoque/               Serviço de Estoque (FastAPI) + Dockerfile
cliente/cliente.py     Envia N pedidos e mostra a distribuição entre os pods
docker-compose.yml     Execução local, sem Kubernetes
k8s/                   Manifests do Kubernetes
  00-config.yaml         Secret (credenciais do banco) e ConfigMap (endereço do Estoque)
  10-postgres.yaml       StatefulSet + Service do PostgreSQL, volume de 1 Gi
  20-estoque.yaml        Deployment (2 réplicas) + Service ClusterIP do Estoque
  30-pedidos.yaml        Deployment + Service NodePort (30080) do Pedidos
  40-hpa-pedidos.yaml    HorizontalPodAutoscaler do Pedidos (2 a 6 réplicas, 50% de CPU)
  teste-carga/           Gerador de carga (usado só na demonstração do HPA)
scripts/
  subir.sh               Sobe tudo: minikube, metrics-server, imagens e manifests
  painel.sh              Painel ao vivo com pods, HPA e uso de CPU
  observar.py            Faz um pedido a cada 0,4 s e mostra quem atendeu (demo de self-healing)
  cliente-no-cluster.sh  Roda o cliente dentro do cluster
  repor-estoque.sh       Restaura o estoque inicial (--zerar também apaga os pedidos)
  derrubar.sh            Remove os recursos do cluster (--tudo também apaga o volume e para o minikube)
docs/
  relatorio.pdf          Relatório técnico (formato SBC)
  arquitetura.png        Diagrama da arquitetura
  decisoes.md            Decisões, desafios, soluções e resultados medidos
  passo-a-passo-k8s.md   Como subir o sistema e reproduzir as demonstrações
  guia-estudo-demo.md    Guia de estudo dos comandos e roteiro da demonstração
```

---

## Serviços e endpoints

| Serviço | Endpoint | Função |
|---|---|---|
| Pedidos | `POST /pedidos` | Reserva no Estoque e registra o pedido |
| Pedidos | `GET /pedidos` | Lista os últimos pedidos |
| Pedidos | `GET /carga?ms=200` | Consome CPU por um tempo (usado no teste do HPA) |
| Estoque | `POST /estoque/reservar` | Desconta a quantidade de forma atômica |
| Estoque | `GET /estoque` | Lista o estoque atual |
| Ambos | `GET /health` | Processo vivo (não consulta o banco) — sondas *startup* e *liveness* |
| Ambos | `GET /ready` | Consegue atender (consulta o banco) — sonda *readiness* |

Documentação interativa (execução local): http://localhost:8000/docs e http://localhost:8001/docs

---

## Mecanismos de resiliência

### 1. Balanceamento de carga
Cada Service tem um endereço estável e o kube-proxy distribui as conexões entre os pods **prontos**.
O cliente não precisa saber quantas réplicas existem.

### 2. Self-healing (autorrecuperação)
O Deployment recria qualquer pod que some. Três sondas detectam falhas que não derrubam o pod:

| Sonda | Endpoint | Parâmetros | Efeito ao falhar |
|---|---|---|---|
| Startup | `/health` | a cada 2 s, até 30 falhas | Dá até 60 s para o serviço subir |
| Liveness | `/health` | a cada 10 s, timeout 3 s, 3 falhas | O kubelet reinicia o contêiner |
| Readiness | `/ready` | a cada 5 s, timeout 3 s, 2 falhas | O pod sai do Service, sem ser reiniciado |

A liveness **não** consulta o banco: se dependesse dele, uma queda do banco reiniciaria todos os pods em cascata.

### 3. Autoescalonamento (HPA)
O HPA mantém a CPU média do Pedidos em **50%** do `requests` (100m), entre **2 e 6 réplicas**:
`réplicas = ⌈réplicas atuais × uso atual / uso alvo⌉`. A janela de redução foi diminuída de 5 min para 60 s
para caber na demonstração.

### 4. Falhar rápido
Na chamada ao Estoque (`pedidos/app.py`), cada tentativa tem **timeout de 2 s**, há **até 3 tentativas** com
espera exponencial (0,2 s, 0,4 s, 0,8 s) e um **prazo total de 5 s**. Esgotado o prazo, o cliente recebe
**503** com mensagem clara em vez de ficar travado. Erros de negócio (404 e 409) não são repetidos.

### Consistência do estoque
O estoque fica no PostgreSQL, e a reserva é um único `UPDATE ... WHERE quantidade >= x`, atômico:
mesmo com várias réplicas ao mesmo tempo, o mesmo item nunca é vendido duas vezes.

---

## Como executar

### Localmente (Docker Compose)

```bash
docker compose up --build
python cliente/cliente.py --n 20
```

### No Kubernetes (minikube)

Pré-requisitos: Docker Desktop, kubectl, minikube e Python 3.

```bash
./scripts/subir.sh                         # cluster + metrics-server + imagens + manifests
minikube service pedidos --url             # deixe este terminal aberto e copie a URL
python3 cliente/cliente.py --url URL --n 20
```

Demonstrações:

```bash
# Self-healing: apagar um pod e ver outro nascer
kubectl get pods -l app=pedidos
kubectl delete pod <nome-de-um-pod-do-pedidos>
kubectl get pods -w

# HPA: ligar a carga, acompanhar o escalonamento e desligar
kubectl apply -f k8s/teste-carga/gerador-carga.yaml
kubectl get hpa pedidos -w
kubectl delete -f k8s/teste-carga/gerador-carga.yaml
```

Passo a passo completo, com saídas esperadas e problemas comuns: [`docs/passo-a-passo-k8s.md`](docs/passo-a-passo-k8s.md).

Para desligar: `./scripts/derrubar.sh` (ou `./scripts/derrubar.sh --tudo`).

---

## Resultados

Testes em minikube (1 nó, 4 CPUs, 4 GB):

| Teste | Resultado |
|---|---|
| Estoque parado (Docker Compose) | 503 em poucos segundos, sem travar; recuperação manual |
| Balanceamento (20 pedidos) | Pedidos 10/10, Estoque 12/8, 0 erros |
| Pod do Pedidos apagado | Substituto em execução em 7 s; nenhum pedido falhou |
| Todos os pods do Estoque apagados | 1 pedido com 503; serviço restabelecido em ~5 s |
| Processo encerrado no contêiner | Reiniciado pelo kubelet e pronto em ~4 s |
| Carga no Pedidos (HPA) | 2 → 6 réplicas; volta a 2 em ~3,5 min após retirar a carga |

---

## Decisões e desafios

As decisões de projeto, os problemas encontrados e as soluções estão detalhados em
[`docs/decisoes.md`](docs/decisoes.md) e na Seção 6 do [relatório](docs/relatorio.pdf). Destaques:

- **Cliente travado com o Estoque fora do ar** → prazo total de 5 s nas retentativas, com resposta 503.
- **`kubectl port-forward` não balanceia** (conecta direto a um pod) → acesso pelo NodePort ou de dentro do cluster.
- **HPA com métrica `<unknown>` no início** → aguardar ~1 min o metrics-server coletar medidas.
- **Estoque esgotado entre testes** → `scripts/repor-estoque.sh`.
- **Imagens com tag `latest` davam `ErrImagePull`** → tag fixa `1.0` com `imagePullPolicy: IfNotPresent`.

---

## Limitações

- O PostgreSQL tem uma única réplica (ponto único de falha).
- As retentativas não são idempotentes: se a resposta do Estoque se perder após a baixa, a nova tentativa desconta de novo.
- O HPA atua só no Pedidos e só por CPU.
- Cluster de um nó: a falha de um nó inteiro não foi avaliada.
- As credenciais do banco ficam em um Secret em texto (aceitável apenas em contexto acadêmico).
