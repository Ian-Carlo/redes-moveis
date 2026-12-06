#!/usr/bin/env python3
"""Executa T1 a T7 em processos independentes e consolida os logs."""
import argparse
import csv
import json
import signal
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from redes_prn import PORTAS, CAMPOS, horario

# quantidade, TTL inicial, caminho único, nós desligados, pacote repetido
TESTES = {'T1':(10,3,True,(),False), 'T2':(10,3,False,(),False),
          'T3':(20,3,False,('R1',),False), 'T4':(20,3,False,('R2',),False),
          'T5':(20,3,False,('R2','R4'),False), 'T6':(10,2,False,(),False),
          'T7':(1,3,True,(),True)}
BASE = Path(__file__).resolve().parent


def resumo(pasta):
    eventos=[]
    for no in PORTAS:
        arq=pasta/f'{no}.csv'
        if arq.exists():
            with arq.open(encoding='utf-8',newline='') as f:
                eventos.extend(csv.DictReader(f))
    totais=Counter((e['no'],e['acao']) for e in eventos)
    geradas=totais['S','GERACAO']; unicas=totais['C','ENTREGA_UNICA']
    dados=dict(teste=pasta.name.split('_')[0], execucao=pasta.name,
               geradas=geradas, unicas=unicas, duplicatas_C=totais['C','DUPLICATA'],
               taxa_pct=round(100*unicas/geradas,2) if geradas else 0,
               tentativas=sum(v for (n,a),v in totais.items() if a=='TENTATIVA_ENVIO'),
               envios_aceitos=sum(v for (n,a),v in totais.items() if a=='ENVIO_ACEITO'),
               erros_envio=sum(v for (n,a),v in totais.items() if a=='ERRO_ENVIO'))
    for n in PORTAS:
        for a in ('TENTATIVA_ENVIO','ENVIO_ACEITO','ERRO_ENVIO','RECEPCAO','DUPLICATA','DESCARTE_TTL','DESCARTE_FORMATO','DESCARTE_REMETENTE'):
            dados[f'{n}_{a.lower()}']=totais[n,a]
    (pasta/'resumo.json').write_text(json.dumps(dados,indent=2,ensure_ascii=False),encoding='utf-8')
    with (pasta/'eventos.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=CAMPOS); w.writeheader(); w.writerows(sorted(eventos,key=lambda e:e['horario']))
    print(f"{dados['teste']}: {unicas}/{geradas} entregues ({dados['taxa_pct']}%), duplicatas C={dados['duplicatas_C']}, envios aceitos={dados['envios_aceitos']}",flush=True)
    return dados


def aguardar_arquivo(path, processo, limite=65):
    inicio=time.monotonic()
    while not path.exists():
        if processo.poll() is not None:
            raise RuntimeError(f'Processo terminou antes de criar {path.name}; veja os arquivos .txt')
        if time.monotonic()-inicio > limite:
            raise TimeoutError(str(path))
        time.sleep(.05)


def rodar(teste, raiz, host, manual=False):
    qtd,ttl,um,falhas,repetido=TESTES[teste]
    pasta=raiz/(teste+'_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    pasta.mkdir(parents=True)
    processos,arquivos={},[]
    def iniciar(no, extras=()):
        f=(pasta/f'{no}.txt').open('w',encoding='utf-8'); arquivos.append(f)
        p=subprocess.Popen([sys.executable,'-u',str(BASE/'redes_prn.py'),no,'--pasta',str(pasta),'--host',host,*extras],stdout=f,stderr=subprocess.STDOUT)
        processos[no]=p
        aguardar_arquivo(pasta/f'{no}.pronto',p,10)
    def parar(no):
        p=processos[no]
        if p.poll() is None:
            p.send_signal(signal.SIGINT)
            try: p.wait(timeout=4)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
    def evento(acao,no='',detalhe=''):
        with (pasta/'controle.jsonl').open('a',encoding='utf-8') as f:
            f.write(json.dumps(dict(execucao=pasta.name,horario=horario(),no=no,acao=acao,detalhe=detalhe),ensure_ascii=False)+'\n')
    print(f'\n{teste} — {pasta}',flush=True)
    evento('INICIO_TESTE',detalhe=f'host={host}; Python {sys.version.split()[0]}')
    try:
        for no in (('C','R2','R1') if um else ('C','R2','R4','R1','R3')):
            iniciar(no)
        extras=['--quantidade',str(qtd),'--ttl',str(ttl)]
        if um: extras+=['--um-caminho']
        if repetido: extras+=['--repetido']
        if falhas: extras+=['--pausa-apos','10']
        iniciar('S',extras)
        if falhas:
            aguardar_arquivo(pasta/'sensor.pausado',processos['S'])
            evento('PAUSA_SENSOR','S'); time.sleep(2)
            if manual: input(f'Leitura 10 concluída. Enter para desligar {", ".join(falhas)}: ')
            for no in falhas:
                if processos[no].poll() is not None: raise RuntimeError(f'{no} já estava desligado')
                parar(no); evento('NO_DESLIGADO',no)
                print(f'{no} desligado após leitura 10',flush=True)
            if manual: input('Enter para retomar a partir da leitura 11: ')
            (pasta/'sensor.retomar').touch(); evento('RETOMADA_SENSOR','S')
        if processos['S'].wait(timeout=120)!=0: raise RuntimeError('Sensor falhou; verifique S.txt')
        time.sleep(5)
        for no,p in processos.items():
            if no!='S' and no not in falhas and p.poll() is not None: raise RuntimeError(f'{no} encerrou inesperadamente')
        evento('FIM_TESTE')
    finally:
        for no in reversed(list(processos)): parar(no)
        for f in arquivos: f.close()
    return resumo(pasta)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('teste',choices=[*TESTES,'todos'])
    p.add_argument('--saida',type=Path,default=Path('resultados'))
    p.add_argument('--host',default='127.0.0.1')
    p.add_argument('--manual',action='store_true',help='pausa interativa nos testes T3–T5')
    args=p.parse_args()
    dados=[rodar(t,args.saida,args.host,args.manual) for t in (TESTES if args.teste=='todos' else [args.teste])]
    if args.teste=='todos':
        with (args.saida/'tabela_resultados.csv').open('w',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=dados[0].keys()); w.writeheader(); w.writerows(dados)

if __name__=='__main__': main()
