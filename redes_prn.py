#!/usr/bin/env python3
"""Um processo por nó PRN, usando somente a biblioteca padrão."""
import argparse
import csv
import json
import math
import random
import socket
import time
from datetime import datetime
from pathlib import Path

PORTAS = {'S':5000, 'R1':5001, 'R2':5002, 'R3':5003, 'R4':5004, 'C':5005}
ENTRADAS = {'S':(), 'R1':('S',), 'R2':('R1',), 'R3':('S',), 'R4':('R3',), 'C':('R2','R4')}
SAIDAS = {'S':('R1','R3'), 'R1':('R2',), 'R2':('C',), 'R3':('R4',), 'R4':('C',), 'C':()}
CAMPOS = ['execucao','horario','no','origem','sequencia','remetente','proximo','ttl','acao','temperatura_c','detalhe']

def horario():
    return datetime.now().astimezone().isoformat(timespec='milliseconds')

class Log:
    def __init__(self, pasta, no):
        self.no, self.execucao = no, pasta.name
        self.arquivo = (pasta / f'{no}.csv').open('x', newline='', encoding='utf-8')
        self.writer = csv.DictWriter(self.arquivo, fieldnames=CAMPOS)
        self.writer.writeheader(); self.arquivo.flush()

    def evento(self, acao, pacote=None, remetente='', proximo='', detalhe=''):
        p = pacote if isinstance(pacote, dict) else {}
        linha = dict(execucao=self.execucao, horario=horario(), no=self.no,
                     origem=p.get('origem',''), sequencia=p.get('sequencia',''),
                     remetente=remetente, proximo=proximo, ttl=p.get('ttl',''),
                     acao=acao, temperatura_c=p.get('temperatura_c',''), detalhe=detalhe)
        self.writer.writerow(linha); self.arquivo.flush()
        print(f"{linha['horario']} [{self.no}] {acao} seq={linha['sequencia']} ttl={linha['ttl']} de={remetente} para={proximo} temp={linha['temperatura_c']} {detalhe}", flush=True)


def validar(p):
    if not isinstance(p, dict):
        return False
    return (p.get('origem') == 'S' and p.get('destino') == 'C'
            and type(p.get('sequencia')) is int and p['sequencia'] >= 1
            and type(p.get('ttl')) is int and p['ttl'] >= 0
            and type(p.get('temperatura_c')) in (int, float)
            and abs(p['temperatura_c']) <= 1.7976931348623157e308
            and math.isfinite(p['temperatura_c']))


def enviar(sock, host, log, pacote, destino):
    log.evento('TENTATIVA_ENVIO', pacote, log.no, destino)
    try:
        sock.sendto(json.dumps(pacote, allow_nan=False).encode('utf-8'), (host, PORTAS[destino]))
    except OSError as erro:
        log.evento('ERRO_ENVIO', pacote, log.no, destino, str(erro))
        return False
    log.evento('ENVIO_ACEITO', pacote, log.no, destino)
    return True


def sensor(sock, args, log):
    destinos = ('R1',) if args.um_caminho else SAIDAS['S']
    rng = random.Random(42)  # temperaturas fictícias reproduzíveis
    quantidade = 1 if args.repetido else args.quantidade
    for seq in range(1, quantidade + 1):
        p = dict(origem='S', destino='C', sequencia=seq, ttl=args.ttl,
                 temperatura_c=round(rng.uniform(20, 35), 1))
        log.evento('GERACAO', p)
        if p['ttl'] > 0:
            for destino in (('R1','R1') if args.repetido else destinos):
                enviar(sock, args.host, log, dict(p, ttl=p['ttl']-1), destino)
        else:
            log.evento('DESCARTE_TTL', p)
        if seq == args.pausa_apos:
            log.evento('PAUSA', p)
            (args.pasta / 'sensor.pausado').touch()
            while not (args.pasta / 'sensor.retomar').exists():
                time.sleep(0.1)
            log.evento('RETOMADA', p)
        if seq < quantidade:
            time.sleep(2)


def receptor(sock, args, log):
    vistos = set()
    arquivo = None
    if args.no == 'C':
        arquivo = (args.pasta / 'leituras.csv').open('x', newline='', encoding='utf-8')
        writer = csv.writer(arquivo)
        writer.writerow(['execucao','horario','origem','sequencia','temperatura_c','ttl','ultimo_retransmissor'])
        arquivo.flush()
    try:
        while True:
            dados, endereco = sock.recvfrom(65535)
            remetente = next((n for n, porta in PORTAS.items() if endereco == (args.host, porta)), f'{endereco[0]}:{endereco[1]}')
            try:
                p = json.loads(dados.decode('utf-8'))
            except (UnicodeError, ValueError, RecursionError):
                p = None
            log.evento('RECEPCAO', p, remetente)
            if remetente not in ENTRADAS[args.no]:
                log.evento('DESCARTE_REMETENTE', p, remetente)
                continue
            if not validar(p):
                log.evento('DESCARTE_FORMATO', p, remetente)
                continue
            chave = (p['origem'], p['sequencia'])
            if chave in vistos:
                log.evento('DUPLICATA', p, remetente)
                continue
            if args.no == 'C':
                writer.writerow([log.execucao, horario(), p['origem'], p['sequencia'], p['temperatura_c'], p['ttl'], remetente])
                arquivo.flush()
                vistos.add(chave)
                log.evento('ENTREGA_UNICA', p, remetente)
            elif p['ttl'] == 0:
                log.evento('DESCARTE_TTL', p, remetente)
            else:
                destino = SAIDAS[args.no][0]
                if enviar(sock, args.host, log, dict(p, ttl=p['ttl']-1), destino):
                    vistos.add(chave)
    finally:
        if arquivo:
            arquivo.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('no', choices=PORTAS)
    parser.add_argument('--pasta', type=Path, required=True)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--quantidade', type=int, default=10)
    parser.add_argument('--ttl', type=int, default=3)
    parser.add_argument('--um-caminho', action='store_true')
    parser.add_argument('--repetido', action='store_true')
    parser.add_argument('--pausa-apos', type=int, default=0)
    args = parser.parse_args()
    if args.ttl < 0 or args.quantidade < 1:
        parser.error('TTL não negativo; quantidade positiva.')
    args.pasta.mkdir(parents=True, exist_ok=True)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((args.host, PORTAS[args.no]))
        log = Log(args.pasta, args.no)
        try:
            log.evento('INICIO', detalhe=f'{args.host}:{PORTAS[args.no]}')
            (args.pasta / f'{args.no}.pronto').touch()
            if args.no == 'S':
                sensor(sock, args, log)
            else:
                receptor(sock, args, log)
        except KeyboardInterrupt:
            pass
        finally:
            log.evento('FIM'); log.arquivo.close()

if __name__ == '__main__':
    main()
