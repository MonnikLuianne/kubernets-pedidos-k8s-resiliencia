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
