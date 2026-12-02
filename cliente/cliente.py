"""
Cliente: envia vários pedidos e mostra quais pods atenderam.
Uso:
  python cliente.py                         # 20 pedidos em http://localhost:8000
  python cliente.py --url http://IP:PORTA --n 50
"""
import argparse
import json
import random
import urllib.error
import urllib.request
from collections import Counter

PRODUTOS = ["hamburguer", "batata", "refrigerante", "milkshake"]


def enviar_pedido(url: str) -> dict:
    corpo = json.dumps({"produto": random.choice(PRODUTOS), "quantidade": random.randint(1, 3)}).encode()
    req = urllib.request.Request(f"{url}/pedidos", data=corpo, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--n", type=int, default=20)
    args = parser.parse_args()

    pods_pedidos, pods_estoque, erros = Counter(), Counter(), 0
        for _ in range(args.n):
        try:
            r = enviar_pedido(args.url)
            pods_pedidos[r["pedido_atendido_por"]] += 1
            pods_estoque[r["estoque_atendido_por"]] += 1
            print(f"#{r['id']:>4} {r['quantidade']}x {r['produto']:<12} "
                  f"pedidos: {r['pedido_atendido_por']:<28} estoque: {r['estoque_atendido_por']}")
        except urllib.error.HTTPError as e:
            erros += 1
            print(f"Erro {e.code}: {e.read().decode()}")
        except urllib.error.URLError as e:
            erros += 1
            print(f"Falha de conexão: {e.reason}")
        except TimeoutError:
            erros += 1
            print("Sem resposta do servidor (timeout)")

    print("\n=== Distribuição entre os pods ===")

    print("\n=== Distribuição entre os pods ===")
    print("Serviço de Pedidos:")
    for pod, qtd in pods_pedidos.most_common():
        print(f"  {pod:<30} {qtd} requisições")
    print("Serviço de Estoque:")
    for pod, qtd in pods_estoque.most_common():
        print(f"  {pod:<30} {qtd} requisições")
    print(f"Erros: {erros}")


if __name__ == "__main__":
    main()
