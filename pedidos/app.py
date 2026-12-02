"""
Serviço de Pedidos
- Recebe pedidos dos clientes
- Chama o Serviço de Estoque para reservar os itens (comunicação entre nós)
- Salva o pedido no PostgreSQL
- Toda resposta informa qual pod atendeu (para mostrar o balanceamento de carga)
"""
import os
import socket
import time
from contextlib import asynccontextmanager

import httpx
import psycopg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://app:app@localhost:5432/lanchonete")
# No Kubernetes, "estoque" é o nome do Service: o DNS do cluster resolve sozinho (descoberta de serviços)
ESTOQUE_URL = os.getenv("ESTOQUE_URL", "http://localhost:8001")
POD = socket.gethostname()


def conectar():
    return psycopg.connect(DATABASE_URL, autocommit=True)


def criar_tabela():
    # O banco pode ainda não estar pronto quando o pod sobe: tenta algumas vezes
    for tentativa in range(15):
        try:
            with conectar() as conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS pedidos (
                        id SERIAL PRIMARY KEY,
                        produto TEXT NOT NULL,
                        quantidade INT NOT NULL,
                        atendido_por TEXT NOT NULL,
                        criado_em TIMESTAMP DEFAULT NOW()
                    )
                """)
            return
        except psycopg.Error as erro:
            print(f"[{POD}] Banco indisponível (tentativa {tentativa + 1}): {erro}")
            time.sleep(2)
    raise RuntimeError("Não foi possível conectar ao banco")


@asynccontextmanager
async def lifespan(app):
    criar_tabela()
    yield


app = FastAPI(title="Serviço de Pedidos", lifespan=lifespan)


class NovoPedido(BaseModel):
    produto: str
    quantidade: int = Field(gt=0)


def reservar_estoque(produto: str, quantidade: int) -> dict:
    """Chama o Serviço de Estoque com timeout, retentativas (backoff exponencial) e prazo total."""
    ultimo_erro = None
    inicio = time.monotonic()
    for tentativa in range(3):
        if time.monotonic() - inicio > 5:
            break  # prazo total estourado: desiste em vez de deixar o cliente esperando
        try:
            resposta = httpx.post(
                f"{ESTOQUE_URL}/estoque/reservar",
                json={"produto": produto, "quantidade": quantidade},
                timeout=2.0,
            )
            if resposta.status_code in (404, 409):
                # Erro de negócio (produto inexistente ou sem estoque): não adianta tentar de novo
                raise HTTPException(resposta.status_code, resposta.json()["detail"])
            resposta.raise_for_status()
            return resposta.json()
        except (httpx.TransportError, httpx.HTTPStatusError) as erro:
            ultimo_erro = erro
            time.sleep(0.2 * 2 ** tentativa)  # 0,2s, 0,4s, 0,8s
    raise HTTPException(503, f"Serviço de estoque indisponível: {ultimo_erro}")


@app.get("/health")
def health():
    """Liveness: o processo está vivo? (não depende do banco)"""
    return {"status": "ok", "pod": POD}


@app.get("/ready")
def ready():
    """Readiness: o pod consegue atender? (verifica o banco)"""
    try:
        with conectar() as conn:
            conn.execute("SELECT 1")
        return {"status": "pronto", "pod": POD}
    except psycopg.Error:
        raise HTTPException(503, "Banco indisponível")


@app.post("/pedidos", status_code=201)
def criar_pedido(pedido: NovoPedido):
    reserva = reservar_estoque(pedido.produto, pedido.quantidade)
    with conectar() as conn:
        id_pedido = conn.execute(
            "INSERT INTO pedidos (produto, quantidade, atendido_por) VALUES (%s, %s, %s) RETURNING id",
            (pedido.produto, pedido.quantidade, POD),
        ).fetchone()[0]
    return {
        "id": id_pedido,
        "produto": pedido.produto,
        "quantidade": pedido.quantidade,
        "estoque_restante": reserva["restante"],
        "pedido_atendido_por": POD,
        "estoque_atendido_por": reserva["pod"],
    }


@app.get("/pedidos")
def listar_pedidos():
    with conectar() as conn:
        linhas = conn.execute(
            "SELECT id, produto, quantidade, atendido_por, criado_em FROM pedidos ORDER BY id DESC LIMIT 20"
        ).fetchall()
    return {
        "pod": POD,
        "pedidos": [
            {"id": l[0], "produto": l[1], "quantidade": l[2], "atendido_por": l[3], "criado_em": str(l[4])}
            for l in linhas
        ],
    }


@app.get("/carga")
def carga(ms: int = 200):
    """Gasta CPU por 'ms' milissegundos. Usado no teste de carga para disparar o HPA."""
    fim = time.perf_counter() + min(ms, 2000) / 1000
    x = 0
    while time.perf_counter() < fim:
        x += 1
    return {"pod": POD, "iteracoes": x}
