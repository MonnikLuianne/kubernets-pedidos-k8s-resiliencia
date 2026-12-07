# Sistema de Pedidos com Microsserviços no Kubernetes

Trabalho final de Sistemas Distribuídos (UFPI). Foco em resiliência: balanceamento de carga, self-healing e autoescalonamento (HPA).

**Integrantes:** Monnik Barbosa, [nome], Franciélio Castro

## Arquitetura

```
cliente ──► Serviço de Pedidos ──► Serviço de Estoque
                    │                      │
                    └────► PostgreSQL ◄────┘
```

| Serviço | Porta local | Endpoints |
|---|---|---|
| Pedidos | 8000 | `POST /pedidos`, `GET /pedidos`, `GET /carga?ms=200`, `GET /health`, `GET /ready` |
| Estoque | 8001 | `POST /estoque/reservar`, `GET /estoque`, `GET /health`, `GET /ready` |

Toda resposta informa o nome do pod que atendeu.

## Estrutura

```
pedidos/    Serviço de Pedidos (FastAPI)
estoque/    Serviço de Estoque (FastAPI)
cliente/    Cliente que envia pedidos e mostra a distribuição entre pods
k8s/        Manifests do Kubernetes (Deployments, Services, HPA)
scripts/    Subir o cluster, painel, observador e utilitários da demonstração
docs/       Decisões, desafios e passo a passo do Kubernetes
```

## Rodar localmente

```bash
docker compose up --build
python cliente/cliente.py --n 20
```

Documentação interativa: http://localhost:8000/docs e http://localhost:8001/docs

## Rodar no Kubernetes (minikube)

```bash
./scripts/subir.sh                      # cluster + metrics-server + imagens + manifests
minikube service pedidos --url          # deixe aberto; use a URL impressa abaixo
python3 cliente/cliente.py --url URL --n 20
```

Demonstrações de balanceamento, self-healing e HPA, passo a passo: [docs/passo-a-passo-k8s.md](docs/passo-a-passo-k8s.md)
Guia de estudo (o que cada comando faz e onde olhar no código) e roteiro da demonstração: [docs/guia-estudo-demo.md](docs/guia-estudo-demo.md)

## Notas para o Kubernetes (Pessoa 3)

- Os Services devem se chamar `pedidos`, `estoque` e `postgres`, para que `ESTOQUE_URL=http://estoque:8000` funcione via DNS do cluster.
- Liveness probe: `GET /health` · Readiness probe: `GET /ready`
- Para o HPA: os Deployments precisam de `resources.requests.cpu`, e o teste de carga pode usar `GET /carga?ms=200`.
