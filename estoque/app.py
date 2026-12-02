"""
Serviço de Estoque
- Guarda a quantidade de cada produto no PostgreSQL (e não na memória do pod,
  porque com várias réplicas cada pod teria um estoque diferente)
- A reserva é feita com um UPDATE atômico, que evita vender o mesmo item duas vezes
  quando várias réplicas recebem pedidos ao mesmo tempo
"""
import os
import socket
import time
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://app:app@localhost:5432/lanchonete")
POD = socket.gethostname()

ESTOQUE_INICIAL = {"hamburguer": 100, "batata": 150, "refrigerante": 200, "milkshake": 80}


def conectar():
    return psycopg.connect(DATABASE_URL, autocommit=True)


def criar_tabela():
    for tentativa in range(15):
        try:
            with conectar() as conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS estoque (
                        produto TEXT PRIMARY KEY,
                        quantidade INT NOT NULL CHECK (quantidade >= 0)
                    )
                """)
                for produto, qtd in ESTOQUE_INICIAL.items():
                    conn.execute(
                        "INSERT INTO estoque (produto, quantidade) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                        (produto, qtd),
                    )
            return
        except psycopg.Error as erro:
            print(f"[{POD}] Banco indisponível (tentativa {tentativa + 1}): {erro}")
            time.sleep(2)
    raise RuntimeError("Não foi possível conectar ao banco")


@asynccontextmanager
async def lifespan(app):
    criar_tabela()
    yield


app = FastAPI(title="Serviço de Estoque", lifespan=lifespan)


class Reserva(BaseModel):
    produto: str
    quantidade: int = Field(gt=0)


@app.get("/health")
def health():
    return {"status": "ok", "pod": POD}


@app.get("/ready")
def ready():
    try:
        with conectar() as conn:
            conn.execute("SELECT 1")
        return {"status": "pronto", "pod": POD}
    except psycopg.Error:
        raise HTTPException(503, "Banco indisponível")


@app.get("/estoque")
def listar_estoque():
    with conectar() as conn:
        linhas = conn.execute("SELECT produto, quantidade FROM estoque ORDER BY produto").fetchall()
    return {"pod": POD, "estoque": {p: q for p, q in linhas}}


@app.post("/estoque/reservar")
def reservar(reserva: Reserva):
    with conectar() as conn:
        # Só desconta se houver quantidade suficiente: verificação e baixa numa única operação atômica
        linha = conn.execute(
            """UPDATE estoque SET quantidade = quantidade - %s
               WHERE produto = %s AND quantidade >= %s
               RETURNING quantidade""",
            (reserva.quantidade, reserva.produto, reserva.quantidade),
        ).fetchone()
        if linha is None:
            existe = conn.execute("SELECT 1 FROM estoque WHERE produto = %s", (reserva.produto,)).fetchone()
            if existe is None:
                raise HTTPException(404, f"Produto '{reserva.produto}' não existe")
            raise HTTPException(409, f"Estoque insuficiente de '{reserva.produto}'")
    return {"produto": reserva.produto, "restante": linha[0], "pod": POD}
