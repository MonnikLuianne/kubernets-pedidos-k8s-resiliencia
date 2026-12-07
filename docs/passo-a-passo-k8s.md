# Passo a passo: rodar e demonstrar o sistema no Kubernetes

Guia para subir o Sistema de Pedidos num cluster Kubernetes local (minikube) e reproduzir as três
demonstrações do trabalho: **balanceamento de carga**, **self-healing** e **autoescalonamento (HPA)**.

Testado em macOS (Apple Silicon) com Docker Desktop 29, minikube 1.39 (Kubernetes 1.37) e kubectl 1.34.

---

## 1. Pré-requisitos (uma vez só)

| Ferramenta | Para quê | Como instalar (macOS) |
|---|---|---|
| Docker Desktop | roda o nó do minikube | https://www.docker.com/products/docker-desktop |
| kubectl | conversa com o cluster | `brew install kubectl` (o Docker Desktop já traz um) |
| minikube | cria o cluster local | `brew install minikube` |
| Python 3 | roda o cliente e o observador | já vem no macOS (só biblioteca padrão, sem `pip install`) |

Abra o Docker Desktop e espere ele ficar verde antes de continuar.

## 2. Pegar o código

```bash
git clone https://github.com/MonnikLuianne/kubernets-pedidos-k8s-resiliencia.git
cd kubernets-pedidos-k8s-resiliencia
```

Se já tem a pasta: `git pull`.

## 3. Subir tudo com um comando

```bash
./scripts/subir.sh
```

O script faz, nesta ordem (e mostra cada comando na tela):

1. `minikube start --driver=docker --cpus=4 --memory=4096` (se o cluster ainda não existir);
2. `minikube addons enable metrics-server`, que o HPA usa para medir a CPU;
3. `minikube image build -t pedidos:1.0 ./pedidos` e o mesmo para `estoque:1.0`. As imagens são construídas
   **dentro** do minikube, porque o cluster não enxerga as imagens do Docker do Mac;
4. `kubectl apply -f k8s/` (todos os manifests);
5. espera o banco, o Estoque e o Pedidos ficarem prontos e lista o que foi criado.

Leva uns 30 s com as imagens em cache (a primeira vez demora mais, por causa dos downloads). No final, deve aparecer:

```
pod/estoque-...    1/1   Running   0
pod/estoque-...    1/1   Running   0
pod/pedidos-...    1/1   Running   0
pod/pedidos-...    1/1   Running   0
pod/postgres-0     1/1   Running   0
service/pedidos    NodePort    ...   8000:30080/TCP
horizontalpodautoscaler.autoscaling/pedidos   Deployment/pedidos   cpu: <unknown>/50%   2   6   2
```

O `<unknown>` do HPA some em ~1 minuto, quando o metrics-server colhe as primeiras medidas.

## 4. Acessar o sistema pelo Mac

No macOS, com o driver Docker, o NodePort não fica acessível direto: o minikube abre um túnel.
**Abra um terminal só para isso e deixe-o aberto:**

```bash
minikube service pedidos --url
```

Ele imprime algo como `http://127.0.0.1:62471`. A porta muda a cada execução. Nos comandos abaixo,
troque `URL` por esse endereço (ou faça `export URL=http://127.0.0.1:62471`).

- Documentação interativa (Swagger): `URL/docs`
- Teste rápido: `curl URL/health` e `curl URL/ready`

> **Não use `kubectl port-forward` para a demonstração.** Ele conecta direto em **um** pod e ignora o
> balanceamento do Service. No nosso teste, os 20 pedidos caíram todos no mesmo pod.

## 5. Demonstração 1: balanceamento de carga

```bash
python3 cliente/cliente.py --url URL --n 20
```

Cada linha mostra qual pod do Pedidos e qual pod do Estoque atenderam. No final, o resumo mostra a
divisão. Resultado real do nosso teste:

```
=== Distribuição entre os pods ===
Serviço de Pedidos:
  pedidos-6784677477-n7782       10 requisições
  pedidos-6784677477-cm74n       10 requisições
Serviço de Estoque:
  estoque-595bfd79d4-hdzsk       12 requisições
  estoque-595bfd79d4-mkkx5       8 requisições
Erros: 0
```

Repare que são **dois níveis de balanceamento**: cliente → Service `pedidos` e Pedidos → Service `estoque`.

**Alternativa sem túnel** (funciona em qualquer cluster): roda o mesmo cliente dentro do cluster.

```bash
./scripts/cliente-no-cluster.sh 20
```

## 6. Demonstração 2: self-healing

Use três terminais lado a lado:

| Terminal | Comando | O que mostra |
|---|---|---|
| A | `./scripts/painel.sh` | pods, prontidão, reinícios e HPA, atualizado a cada 2 s |
| B | `python3 scripts/observar.py --url URL` | um pedido a cada 0,4 s, com os pods que atenderam |
| C | comandos de falha (abaixo) | a falha que você provoca |

Antes de começar: `./scripts/repor-estoque.sh` (os testes vão consumindo o estoque e geram `409`).

### 6a. Derrubar um pod do Pedidos

```bash
kubectl get pods -l app=pedidos
kubectl delete pod <nome-de-um-pod-pedidos>
```

**O que esperar:** o ReplicaSet cria um pod novo na hora (nome diferente). Ele aparece `0/1` (subindo) e
vira `1/1` em ~5 s, quando a readiness probe (`/ready`) passa. Nesse intervalo o outro pod atende sozinho:
**nenhum pedido falhou** no nosso teste.

### 6b. Derrubar TODOS os pods do Estoque (o caso do slide 6)

```bash
kubectl delete pod -l app=estoque
```

**O que esperar** (trecho real do observador):

```
17:31:58 201 pedido #192  pedidos: pedidos-...-n7782  estoque: estoque-...-hdzsk
17:32:02 503 Serviço de estoque indisponível: [Errno 111] Connection refused  (3492 ms)
17:32:03 201 pedido #193  pedidos: pedidos-...-xnzxq  estoque: estoque-...-jf8s5   <- pod novo
17:32:03 201 pedido #194  pedidos: pedidos-...-xnzxq  estoque: estoque-...-2rchn   <- pod novo
```

Só um pedido recebeu 503 (as retentativas com backoff se esgotaram). Cerca de 5 s depois, dois pods
novos do Estoque já atendiam, **sem ninguém intervir**. No Docker Compose, o serviço ficava caído até alguém
religar.

### 6c. Matar o processo dentro do contêiner

```bash
kubectl exec <nome-de-um-pod-pedidos> -- sh -c 'kill 1'
```

**O que esperar:** o pod é o mesmo (mesmo nome), mas a coluna `REINICIOS` vai de 0 para 1. O kubelet reinicia o
contêiner que morreu (`restartPolicy: Always`) e ele volta a ficar pronto em ~4 s.

## 7. Demonstração 3: autoescalonamento (HPA)

Terminal A continua com `./scripts/painel.sh` (ou `kubectl get hpa pedidos -w`).

```bash
# liga a carga: 4 laços chamando GET /carga?ms=200 sem parar, de dentro do cluster
kubectl apply -f k8s/teste-carga/gerador-carga.yaml
```

Espere ~1 a 2 min vendo o HPA. Depois:

```bash
kubectl delete -f k8s/teste-carga/gerador-carga.yaml
```

Em ~3 a 4 min o número de réplicas volta ao mínimo (a queda demora mais que a subida, veja abaixo).

**O que esperar** (números do nosso teste):

| Momento | O que aconteceu |
|---|---|
| 0 s | gerador de carga ligado; CPU dos 2 pods sobe para ~193% do alvo |
| ~45 s | HPA decide: `New size: 6` (2 × 193% ÷ 50% = 7,7, limitado ao máximo de 6) |
| ~60 s | 6 pods prontos, cada um com 240m a 300m de CPU, **nenhum reinício** |
| carga desligada | CPU cai para ~5m por pod |
| +2,5 min | `New size: 5` |
| +3,5 min | `New size: 2`, de volta ao mínimo |

A descida demora mais que a janela de 60 s porque o metrics-server do minikube mede a CPU em janelas de
~1 min. O HPA só enxerga a queda depois disso e ainda espera os 60 s de estabilização.

No vídeo: **2 → 6 → 2**.

Regras configuradas em `k8s/40-hpa-pedidos.yaml`: mínimo 2, máximo 6 réplicas, alvo de 50% de CPU
(sobre o `requests` de 100m de cada pod). A redução espera 60 s de carga baixa (o padrão do Kubernetes é 5 min).

> Se quiser mais carga: `kubectl scale deployment/gerador-carga --replicas=2`.

## 8. Dicas para a gravação do vídeo

1. Antes de gravar: `./scripts/repor-estoque.sh --zerar` (estoque cheio e pedidos começando do #1).
2. Aumente a fonte do terminal (Cmd + algumas vezes) e use fundo escuro.
3. Layout sugerido: painel à esquerda (metade da tela), observador/cliente e comandos à direita.
4. Grave cada demonstração separada (balanceamento, self-healing, HPA) e acelere no editor os trechos de
   espera, principalmente no HPA (são ~5 min reais: ~1 min subindo e ~3,5 min descendo).
5. Ordem que conta a melhor história: balanceamento → derrubar o Estoque inteiro → HPA.

## 9. Desligar e limpar

```bash
./scripts/derrubar.sh          # apaga os recursos do cluster (o volume do banco fica)
./scripts/derrubar.sh --tudo   # também apaga o volume do banco e para o minikube
minikube delete                # apaga o cluster inteiro (opcional)
```

## 10. Problemas comuns

| Sintoma | Causa | Solução |
|---|---|---|
| `ErrImagePull` / `ImagePullBackOff` | a imagem não existe dentro do minikube | rode `./scripts/subir.sh` de novo (ele reconstrói as imagens no minikube) |
| HPA mostra `cpu: <unknown>/50%` | metrics-server ainda sem dados | espere ~1 min; confira com `kubectl top pods` |
| Cliente dá `Falha de conexão` | o terminal do `minikube service` foi fechado | abra de novo e use a porta nova |
| Muitos `409 Estoque insuficiente` | o estoque acabou nos testes | `./scripts/repor-estoque.sh` |
| Pods em `CrashLoopBackOff` logo após subir | o banco demorou mais de ~30 s para aceitar conexões | espere: o Kubernetes reinicia sozinho até o banco ficar pronto |
| `Connection refused` logo depois de subir | o kube-proxy ainda está criando as regras do Service | espere alguns segundos (o `subir.sh` já espera) |
| `minikube start` falha | Docker Desktop desligado | abra o Docker Desktop e tente de novo |

## 11. Outros clusters (opcional)

- **Docker Desktop (Kubernetes ativado em Settings → Kubernetes):** troque o passo das imagens por
  `docker build -t pedidos:1.0 ./pedidos` e `docker build -t estoque:1.0 ./estoque`. Depois rode
  `kubectl apply -f k8s/` e instale o metrics-server (`kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml`,
  com o argumento `--kubelet-insecure-tls` no Deployment dele). O NodePort fica em `http://localhost:30080`.
- **kind:** `kind load docker-image pedidos:1.0 estoque:1.0` depois do `docker build`. Para acessar, use
  `./scripts/cliente-no-cluster.sh`.

## 12. O que tem na pasta `k8s/`

| Arquivo | Recursos | Papel |
|---|---|---|
| `00-config.yaml` | Secret `postgres-credenciais`, ConfigMap `app-config` | credenciais do banco e `ESTOQUE_URL` |
| `10-postgres.yaml` | Service `postgres`, StatefulSet `postgres` + volume de 1 Gi | banco com dados persistentes |
| `20-estoque.yaml` | Deployment `estoque` (2 réplicas), Service `estoque` (ClusterIP) | Estoque com probes e limites |
| `30-pedidos.yaml` | Deployment `pedidos`, Service `pedidos` (NodePort 30080) | porta de entrada do sistema |
| `40-hpa-pedidos.yaml` | HorizontalPodAutoscaler `pedidos` | 2 a 6 réplicas, alvo 50% de CPU |
| `teste-carga/gerador-carga.yaml` | Deployment `gerador-carga` | só para o teste do HPA (não sobe com o resto) |

Scripts de apoio em `scripts/`: `subir.sh`, `painel.sh`, `observar.py`, `cliente-no-cluster.sh`,
`repor-estoque.sh`, `derrubar.sh`.
