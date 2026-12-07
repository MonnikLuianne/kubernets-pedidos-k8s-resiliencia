"""
Observador contínuo para a demonstração de self-healing.
Faz um pedido a cada INTERVALO segundos, sem parar, e imprime uma linha por pedido:
qual pod do Pedidos e qual pod do Estoque atenderam, ou o erro (ex.: 503 quando o Estoque cai).
Assim o vídeo mostra o pod sumindo, os erros (se houver) e o pod novo assumindo.

Uso:
  python3 scripts/observar.py --url http://127.0.0.1:PORTA            (Ctrl+C para parar)
  python3 scripts/observar.py --url http://127.0.0.1:PORTA --intervalo 0.5
"""
import argparse
import json
import random
import time
import urllib.error
import urllib.request
from collections import Counter

PRODUTOS = ["hamburguer", "batata", "refrigerante", "milkshake"]
VERDE, VERMELHO, AMARELO, FIM = "\033[32m", "\033[31m", "\033[33m", "\033[0m"


def pedir(url: str):
    corpo = json.dumps({"produto": random.choice(PRODUTOS), "quantidade": 1}).encode()
    req = urllib.request.Request(f"{url}/pedidos", data=corpo, headers={"Content-Type": "application/json"})
    inicio = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            dados = json.loads(resp.read())
            return resp.status, dados, time.monotonic() - inicio
    except urllib.error.HTTPError as e:
        return e.code, {"detail": json.loads(e.read() or b"{}").get("detail", "")}, time.monotonic() - inicio
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        return 0, {"detail": str(getattr(e, "reason", e))}, time.monotonic() - inicio


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--intervalo", type=float, default=0.4)
    args = parser.parse_args()

    contagem = Counter()
    try:
        while True:
            status, dados, duracao = pedir(args.url)
            hora = time.strftime("%H:%M:%S")
            if status == 201:
                contagem["ok"] += 1
                print(f"{hora} {VERDE}{status}{FIM} pedido #{dados['id']:<5} "
                      f"pedidos: {dados['pedido_atendido_por']:<28} estoque: {dados['estoque_atendido_por']:<28} "
                      f"{duracao * 1000:5.0f} ms")
            else:
                contagem["erro"] += 1
                cor = AMARELO if status == 409 else VERMELHO
                print(f"{hora} {cor}{status or 'ERRO'}{FIM} {dados['detail'][:90]}  ({duracao * 1000:.0f} ms)")
            time.sleep(args.intervalo)
    except KeyboardInterrupt:
        print(f"\nTotal: {contagem['ok']} pedidos atendidos, {contagem['erro']} erros")


if __name__ == "__main__":
    main()
