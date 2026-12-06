# PRN — quatro retransmissores

Trabalho de Redes Móveis, Engenharia de Software, IFG Inhumas (2026/2).
Emulação de Packet Radio Networks em Linux. Python 3.8+; sem dependências externas.

## Instalação (Ubuntu/Debian)

```bash
sudo apt update
sudo apt install -y python3 unzip git
python3 --version
unzip PRN_Linux.zip
cd prn_rede
```
Se o ZIP estiver em Downloads, primeiro execute `cd ~/Downloads` (ou `cd ~/Transferências`, conforme sua pasta). Em Fedora: `sudo dnf install python3 unzip git`. Não é necessário pip, venv ou sudo para executar o projeto.

## Topologia

```text
      R1:5001 --> R2:5002
     /                  \
S:5000                  C:5005
     \                  /
      R3:5003 --> R4:5004
```

Todos os nós usam 127.0.0.1 e um socket UDP vinculado à sua própria porta. As listas de vizinhos estão em `prn.py`. Cada pacote JSON tem origem S, destino C, sequência, TTL e temperatura_c. O TTL inicial 3 vira 2, 1 e 0 ao longo dos saltos. C aceita TTL zero; os retransmissores não encaminham TTL zero. Cada nó controla duplicatas com um conjunto de pares (origem, sequencia). A temperatura é fictícia, com semente 42 para facilitar comparação.

## Executar os testes

```bash
python3 executar.py T1
python3 executar.py T2
python3 executar.py T3
python3 executar.py T4
python3 executar.py T5
python3 executar.py T6
python3 executar.py T7
# Ou todos, sequencialmente, com tabela consolidada:
python3 executar.py todos
```
Não execute esses comandos simultaneamente no mesmo endereço. O executor inicia receptores antes do sensor, gera uma leitura a cada 2 s, pausa após a leitura 10 em T3–T5, aguarda 2 s, encerra os nós indicados, confirma que saíram, retoma na leitura 11 e aguarda 5 s ao final. Cada teste tem uma pasta nova. Para comandar a falha na apresentação:

```bash
python3 executar.py T4 --manual
```
Pressione Enter para desligar R2 quando solicitado; pressione Enter novamente para retomar. Em outro terminal, dentro de `prn_rede`, acompanhe a execução:

```bash
P=$(ls -td resultados/T4_*/ | head -1)
tail -f "$P/S.txt" "$P/R1.txt" "$P/R2.txt" "$P/C.txt"
```
Ctrl+C encerra somente o `tail`. Aguarde a conclusão do executor.

## Modo manual: seis terminais (T2)

Em cada terminal entre na mesma pasta do projeto. No primeiro, crie uma pasta nova com `mkdir -p resultados/T2_manual_01`. Em cada terminal rode um dos comandos abaixo, nesta ordem (um comando por terminal):

```bash
python3 prn.py C --pasta resultados/T2_manual_01
python3 prn.py R2 --pasta resultados/T2_manual_01
python3 prn.py R4 --pasta resultados/T2_manual_01
python3 prn.py R1 --pasta resultados/T2_manual_01
python3 prn.py R3 --pasta resultados/T2_manual_01
python3 prn.py S --pasta resultados/T2_manual_01 --quantidade 10
```
Após o sensor terminar, aguarde pelo menos 5 s; finalize os receptores com Ctrl+C em cada terminal. Consolide:

```bash
python3 -c "from executar import resumo; from pathlib import Path; resumo(Path('resultados/T2_manual_01'))"
```
Use uma pasta nova para cada repetição. Para T1, omita R3/R4 e acrescente `--um-caminho` ao sensor. Para T6, use `--ttl 2` no sensor; para T7, omita R3/R4 e use `--repetido`. Para as falhas, prefira o executor.

## Resultados esperados sem perdas adicionais

| Teste | Geradas | Únicas | Duplicatas C | Entrega | Envios aceitos* |
|---|---:|---:|---:|---:|---:|
| T1 | 10 | 10 | 0 | 100% | 30 |
| T2 | 10 | 10 | 10 | 100% | 60 |
| T3 | 20 | 20 | 10 | 100% | 100 |
| T4 | 20 | 20 | 10 | 100% | 110 |
| T5 | 20 | 10 | 10 | 50% | 100 |
| T6 | 10 | 0 | 0 | 0% | 40 |
| T7 | 1 | 1 | 0 | 100% | 4 |

*Se o socket aceitar todas as tentativas, inclusive a nós desligados. T6: 20 descartes TTL (10 em R2, 10 em R4). T7: 1 duplicata em R1. UDP não confirma recebimento; compare ENVIO_ACEITO com RECEPCAO no próximo nó. T3/T4: sensor mantém 40 envios; T5: nenhum pacote 11–20 chega a C. O tráfego T2 é o dobro de T1 (60 contra 30 envios).

## Evidências

- `resultados/Tn_data_hora/`: logs por nó (`.csv` e `.txt`), `leituras.csv` (apenas entregas únicas), `eventos.csv` (todos os eventos dos nós), `controle.jsonl` (pausa/falha/retomada), `resumo.json` (contagens por nó e motivo).
- `resultados/tabela_resultados.csv`: consolidado de uma execução de `todos`.
- `evidencias/`: resultados de referência obtidos na validação do projeto; não substituem os testes do grupo.

Para inspecionar a primeira leitura de T2:

```bash
P=$(ls -td resultados/T2_*/ | head -1)
awk -F, 'NR==1 || $5==1' "$P/eventos.csv"
cat "$P/leituras.csv"
cat "$P/resumo.json"
```
Os horários podem coincidir em milissegundos: use também os remetentes e destinos para reconstruir a cadeia.

## Arquivos e conceitos

- `prn.py`: `sensor` gera e duplica; `enviar` chama `sendto`; `receptor` chama `recvfrom`, valida remetente, pacote, TTL e duplicatas; `Log` registra eventos.
- `executar.py`: usa `subprocess.Popen` para lançar os nós, arquivos de sinalização para a pausa e SIGINT para interromper processos. `resumo` calcula entrega = 100 × únicas / geradas.
- UDP é sem conexão, confirmação ou retransmissão automática. As rotas são fixas, ambos os caminhos já estão ativos; não há descoberta dinâmica de rotas. Não há propagação real por rádio, interferência, alcance ou mobilidade.

## Problemas comuns

- `Address already in use`: veja `ss -lunp | grep -E ':500[0-5]'`. Encerre somente os processos antigos do projeto (Ctrl+C nos terminais ou `kill PID` identificado). Não inicie testes simultâneos com o mesmo host.
- `FileExistsError`: escolha uma pasta nova no modo manual; o executor já faz isso.
- `python3: command not found`: instale Python 3.
- Sem dados: confira os arquivos `.txt`, a ordem de inicialização e a pasta correta. O CSV de T6 contém só cabeçalho por definição.

## GitHub e entrega

Crie um repositório público vazio no GitHub, sem README inicial, e execute na pasta do projeto:

```bash
git init
git add .
git commit -m "Implementacao PRN e evidencias dos testes"
git branch -M main
git remote add origin https://github.com/SEU_USUARIO/SEU_REPOSITORIO.git
git push -u origin main
```
Se necessário configure `git config --global user.name "Seu Nome"` e `git config --global user.email "seu-email"`. Autentique com a opção suportada pelo GitHub. Substitua o endereço pelo seu repositório. Publique seus próprios logs, acrescente integrantes e link ao relatório técnico de até cinco páginas. O manual de execução é um material complementar, não o relatório final assinado pelo grupo.
# Redes-Moveis
