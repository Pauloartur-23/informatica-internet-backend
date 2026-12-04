"""Cria dados de exemplo (contas, turmas, avisos e atividades) num backend rodando localmente.

Uso: python scripts/dados_exemplo.py  (com o servidor em http://127.0.0.1:8000)
Contas: prof@exemplo.com e aluno@exemplo.com, senha senha12345.
"""
import json, urllib.request
import os
B=os.environ.get('API_URL','http://127.0.0.1:8000')
def req(m,p,body=None,tok=None):
    h={'Content-Type':'application/json'}
    if tok: h['Authorization']='Bearer '+tok
    r=urllib.request.Request(B+p,data=json.dumps(body).encode() if body is not None else None,method=m,headers=h)
    try:
        with urllib.request.urlopen(r) as x: t=x.read(); return json.loads(t) if t else None
    except urllib.error.HTTPError as e: print(m,p,e.code,e.read()[:300]); raise
def user(email,name):
    req('POST','/api/registro/',{'email':email,'name':name,'password':'senha12345'})
    return req('POST','/api/token/',{'email':email,'password':'senha12345'})['access']
P=user('prof@exemplo.com','Marina Costa'); A=user('aluno@exemplo.com','Lucas Andrade')
for n in ['Beatriz Souza','Caio Ramos','Davi Lima']: user(n.split()[0].lower()+'@exemplo.com',n)
t1=req('POST','/api/turmas/',{'nome':'3º B · Desenvolvimento Web','materia':'Vue e Django','descricao':'Front-end com Vue 3, APIs com Django REST e um projeto integrador no fim do ano.','cor':'255'},P)
t2=req('POST','/api/turmas/',{'nome':'Lógica de Programação','materia':'JavaScript','cor':'45'},P)
t3=req('POST','/api/turmas/',{'nome':'Redes de Computadores','materia':'Infraestrutura','cor':'320'},A)
for e in ['aluno','beatriz','caio','davi']:
    tok=req('POST','/api/token/',{'email':e+'@exemplo.com','password':'senha12345'})['access']
    req('POST','/api/turmas/entrar/',{'codigo':t1['codigo']},tok)
req('POST','/api/turmas/entrar/',{'codigo':t3['codigo']},P)
req('POST',f"/api/turmas/{t1['id']}/avisos/",{'texto':'Pessoal, a prova de componentes fica aberta de segunda a quarta. São 40 minutos e uma tentativa.\nRevisem a aula de props e emits!'},P)
req('POST',f"/api/turmas/{t1['id']}/avisos/",{'texto':'Bem-vindos à turma! Tudo que formos fazer no ano fica aqui no mural.'},P)
import datetime
amanha=(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(days=2)).isoformat()
semana=(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(days=6)).isoformat()
req('POST','/api/atividades/',{'turma':t1['id'],'tipo':'material','titulo':'Aula 1 · Componentes em Vue','topico':'Unidade 1 · Vue básico','status':'publicada','blocos':[{'tipo':'heading','dados':{'content':'O que é um componente','level':2}},{'tipo':'text','dados':{'content':'Um componente junta template, lógica e estilo.'}},{'tipo':'code','dados':{'content':'<script setup>\\nconst msg = \"oi\"\\n</script>','language':'vue'}}]},P)
req('POST','/api/atividades/',{'turma':t1['id'],'tipo':'tarefa','titulo':'Lista 1 · Props e emits','topico':'Unidade 1 · Vue básico','status':'publicada','prazo':semana,'blocos':[{'tipo':'question','dados':{'enunciado':'Explique a diferença entre props e emits.','modo':'discursiva'}}]},P)
req('POST','/api/atividades/',{'turma':t1['id'],'tipo':'prova','titulo':'Prova 1 · Componentes','topico':'Unidade 1 · Vue básico','status':'publicada','prazo':amanha,'tempo_limite':40,'embaralhar':True,'mostrar_resultado':'apos_prazo','pontos':10,'blocos':[{'tipo':'question','dados':{'enunciado':'Qual diretiva repete elementos?','modo':'multipla_escolha','alternativas':[{'texto':'v-if'},{'texto':'v-for'},{'texto':'v-model'}],'correta':1}},{'tipo':'question','dados':{'enunciado':'defineProps só funciona em <script setup>.','modo':'verdadeiro_falso','respostaVf':True}}]},P)
req('POST','/api/atividades/',{'turma':t1['id'],'tipo':'material','titulo':'Rascunho · Rotas com vue-router','topico':'Unidade 2 · Rotas','status':'rascunho'},P)
print('ok',t1['id'],t1['codigo'])
