"""
Cria uma conta de demonstração bem populada para testar a área logada localmente.

    python manage.py popular_demo            # cria (ou recria) a conta demo@sala.dev
    python manage.py popular_demo --email x@y.com --senha outra123

Apaga e recria tudo o que pertence à conta e aos usuários fictícios (@demo.sala), então pode rodar de novo.
Não use em produção.
"""

import random
from datetime import timedelta
from decimal import Decimal

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.models import Arquivo, Atividade, Aviso, Bloco, Entrega, Matricula, Turma, User

DOMINIO_FAKE = 'demo.sala'
NOMES = [
    'Ana Beatriz Souza', 'Bruno Henrique Lima', 'Camila Rocha', 'Daniel Martins', 'Eduarda Alves', 'Felipe Costa',
    'Gabriela Pereira', 'Gustavo Ribeiro', 'Helena Carvalho', 'Igor Fernandes', 'Isabela Gomes', 'João Pedro Silva',
    'Júlia Barbosa', 'Kauã Moreira', 'Larissa Teixeira', 'Lucas Oliveira', 'Manuela Dias', 'Mateus Cardoso',
    'Nicole Araújo', 'Otávio Mendes', 'Pietra Nunes', 'Rafael Monteiro', 'Sofia Batista', 'Thiago Freitas',
    'Valentina Correia', 'Vinícius Pinto', 'Yasmin Castro', 'Arthur Machado',
]
PROFESSORES = ['Marina Costa', 'Ricardo Almeida', 'Fernanda Lopes']


def agora_mais(dias=0, horas=0):
    base = timezone.now().replace(minute=0, second=0, microsecond=0)
    return base + timedelta(days=dias, hours=horas)


class Command(BaseCommand):
    help = 'Cria uma conta de demonstração com turmas, alunos, atividades, entregas, avisos e arquivos.'

    def add_arguments(self, parser):
        parser.add_argument('--email', default='demo@sala.dev')
        parser.add_argument('--senha', default='sala12345')
        parser.add_argument('--nome', default='Paulo Artur')

    @transaction.atomic
    def handle(self, *args, **op):
        random.seed(42)
        self.limpar(op['email'])
        eu = User.objects.create_user(email=op['email'], password=op['senha'], name=op['nome'], termos_aceitos_em=timezone.now())
        alunos = [User.objects.create_user(email=f'aluno{i}@{DOMINIO_FAKE}', password=op['senha'], name=n) for i, n in enumerate(NOMES)]
        profs = [User.objects.create_user(email=f'prof{i}@{DOMINIO_FAKE}', password=op['senha'], name=n) for i, n in enumerate(PROFESSORES)]

        # Turmas em que eu dou aula
        ensino = [
            ('Programação Web', 'Vue, APIs e deploy', 255, 24),
            ('Banco de Dados', 'SQL e modelagem', 285, 18),
            ('Design de Interfaces', 'UX e protótipos', 320, 21),
            ('Lógica de Programação', 'Algoritmos em Python', 230, 27),
        ]
        for nome, materia, cor, qtd in ensino:
            t = self.turma(eu, nome, materia, cor)
            turma_alunos = random.sample(alunos, qtd)
            for a in turma_alunos:
                Matricula.objects.create(turma=t, usuario=a, papel=Matricula.Papel.ALUNO)
            self.avisos(t, eu)
            self.conteudo_professor(t, eu, turma_alunos)

        # Turmas em que eu estudo
        estudo = [
            ('Matemática Aplicada', 'Cálculo I', 20, profs[0]),
            ('Inglês Técnico', 'Leitura de documentação', 45, profs[1]),
            ('Redes de Computadores', 'TCP/IP na prática', 255, profs[2]),
        ]
        for nome, materia, cor, prof in estudo:
            t = self.turma(prof, nome, materia, cor)
            Matricula.objects.create(turma=t, usuario=eu, papel=Matricula.Papel.ALUNO)
            for a in random.sample(alunos, 15):
                Matricula.objects.create(turma=t, usuario=a, papel=Matricula.Papel.ALUNO)
            self.avisos(t, prof)
            self.conteudo_aluno(t, prof, eu)

        # Uma turma arquivada
        velha = self.turma(eu, 'Introdução à Informática (2025)', 'Turma do ano passado', 285)
        velha.arquivada = True
        velha.save(update_fields=['arquivada'])
        for a in random.sample(alunos, 12):
            Matricula.objects.create(turma=velha, usuario=a, papel=Matricula.Papel.ALUNO)
        self.atividade(velha, eu, 'tarefa', 'Trabalho final: meu primeiro site', -200, pontos=10)

        self.stdout.write(self.style.SUCCESS(f'Conta pronta: {op["email"]} / {op["senha"]}'))

    # ---------- partes ----------

    def limpar(self, email):
        fakes = User.objects.filter(email__endswith=f'@{DOMINIO_FAKE}')
        Turma.objects.filter(dono__in=fakes).delete()
        Turma.objects.filter(dono__email=email).delete()
        fakes.delete()
        User.objects.filter(email=email).delete()

    def turma(self, dono, nome, materia, cor):
        t = Turma.objects.create(nome=nome, materia=materia, cor=str(cor), dono=dono,
                                 descricao=f'Turma de {materia.lower()} do curso técnico.')
        Matricula.objects.create(turma=t, usuario=dono, papel=Matricula.Papel.PROFESSOR)
        return t

    def avisos(self, turma, autor):
        textos = [
            ('Bem-vindos à turma! Leiam o plano de ensino na aba Atividades antes da primeira aula.', True),
            ('Lembrete: a aula de quinta será no laboratório 3.', False),
            ('Subi o material da última aula. Quem faltou, dá uma olhada antes da próxima tarefa.', False),
            ('Na semana que vem teremos revisão para a prova. Tragam as dúvidas!', False),
        ]
        for texto, fixado in textos[: random.randint(2, 4)]:
            Aviso.objects.create(turma=turma, autor=autor, texto=texto, fixado=fixado)

    def atividade(self, turma, autor, tipo, titulo, dias, pontos=None, topico='', questoes=False, status='publicada'):
        a = Atividade.objects.create(
            turma=turma, autor=autor, tipo=tipo, titulo=titulo, status=status, topico=topico,
            descricao=f'{titulo}. Leia as instruções com atenção antes de começar.',
            prazo=agora_mais(dias) if dias is not None else None,
            pontos=Decimal(pontos) if pontos else None,
            tempo_limite=40 if tipo == 'prova' else None,
            mostrar_resultado='apos_prazo',
        )
        blocos = [
            ('heading', {'content': 'O que fazer', 'level': 2}),
            ('text', {'content': 'Siga os passos abaixo e entregue até o prazo. Dúvidas, pergunte no mural.'}),
            ('list', {'items': ['Leia o material de apoio', 'Faça os exercícios', 'Envie o link ou o arquivo'], 'ordered': True}),
            ('alert', {'content': 'Entregas depois do prazo valem metade da nota.', 'tipo': 'aviso'}),
        ]
        if questoes:
            blocos = [
                ('text', {'content': 'Responda com calma. Você tem 40 minutos depois de começar.'}),
                ('question', {'modo': 'multipla_escolha', 'enunciado': 'Qual comando cria uma tabela em SQL?', 'pontos': 2,
                              'alternativas': [{'texto': 'MAKE TABLE'}, {'texto': 'CREATE TABLE'}, {'texto': 'NEW TABLE'}], 'correta': 1}),
                ('question', {'modo': 'verdadeiro_falso', 'enunciado': 'HTML é uma linguagem de programação.', 'pontos': 1, 'respostaVf': False}),
                ('question', {'modo': 'multipla_escolha', 'enunciado': 'Qual destes é um framework JavaScript?', 'pontos': 2,
                              'alternativas': [{'texto': 'Django'}, {'texto': 'Laravel'}, {'texto': 'Vue'}, {'texto': 'Flask'}], 'correta': 2}),
                ('question', {'modo': 'discursiva', 'enunciado': 'Explique com suas palavras o que é uma API.', 'pontos': 5}),
            ]
        if tipo == 'material':
            blocos = [
                ('heading', {'content': titulo, 'level': 2}),
                ('text', {'content': 'Material de apoio da aula. Leia antes da próxima atividade.'}),
                ('code', {'language': 'python', 'content': 'for i in range(3):\n    print("Olá, turma!", i)'}),
            ]
        for ordem, (t, dados) in enumerate(blocos):
            Bloco.objects.create(atividade=a, tipo=t, ordem=ordem, dados=dados)
        return a

    def entrega(self, atividade, aluno, enviada_dias, nota=None, comentario=''):
        e = Entrega.objects.create(
            atividade=atividade, aluno=aluno, status='devolvida' if nota is not None else 'enviada',
            texto='Segue a minha entrega. Qualquer coisa me avise!', links=['https://github.com/exemplo/projeto'],
            enviada_em=agora_mais(enviada_dias), nota=Decimal(str(nota)) if nota is not None else None,
            comentario=comentario,
        )
        return e

    def arquivo(self, atividade, autor, nome, conteudo, entrega=None):
        dados = conteudo.encode()
        a = Arquivo(atividade=None if entrega else atividade, entrega=entrega, enviado_por=autor, nome=nome,
                    tipo_arquivo=nome.rsplit('.', 1)[-1], tamanho=len(dados))
        a.arquivo.save(nome, ContentFile(dados), save=True)

    def conteudo_professor(self, turma, eu, alunos):
        m1 = self.atividade(turma, eu, 'material', f'Plano de ensino de {turma.nome}', None, topico='Começo')
        self.arquivo(m1, eu, 'plano-de-ensino.txt', f'Plano de ensino - {turma.nome}\n\nUnidade 1...\nUnidade 2...\n')
        m2 = self.atividade(turma, eu, 'material', 'Slides da aula 2', None, topico='Unidade 1')
        self.arquivo(m2, eu, 'slides-aula-2.md', '# Aula 2\n\n- tópico 1\n- tópico 2\n')

        corrigida = self.atividade(turma, eu, 'tarefa', 'Exercícios da unidade 1', -10, pontos=10, topico='Unidade 1')
        for al in alunos[:-3]:
            self.entrega(corrigida, al, -11, nota=random.choice([6, 7, 7.5, 8, 8.5, 9, 10]), comentario='Bom trabalho!')
        para_corrigir = self.atividade(turma, eu, 'tarefa', 'Projeto em dupla', -2, pontos=20, topico='Unidade 2')
        for al in alunos[: len(alunos) * 2 // 3]:
            e = self.entrega(para_corrigir, al, random.choice([-4, -3, -2, -1]))
            if random.random() < 0.3:
                self.arquivo(para_corrigir, al, f'projeto-{al.name.split()[0].lower()}.txt', 'Entrega do projeto.\n', entrega=e)
        aberta = self.atividade(turma, eu, 'tarefa', 'Pesquisa sobre o tema da unidade 2', 3, pontos=10, topico='Unidade 2')
        for al in alunos[:5]:
            self.entrega(aberta, al, -1)
        prova = self.atividade(turma, eu, 'prova', 'Prova 1', 7, pontos=10, topico='Avaliações', questoes=True)
        self.atividade(turma, eu, 'tarefa', 'Lista extra (rascunho)', 14, pontos=5, status='rascunho')
        self.atividade(turma, eu, 'tarefa', 'Trabalho final', 21, pontos=30, topico='Avaliações')
        return prova

    def conteudo_aluno(self, turma, prof, eu):
        self.atividade(turma, prof, 'material', f'Apostila de {turma.materia}', None, topico='Começo')
        feita = self.atividade(turma, prof, 'tarefa', 'Lista 1', -12, pontos=10)
        self.entrega(feita, eu, -13, nota=random.choice([7, 8.5, 9.5]), comentario='Muito bem, só revise a questão 3.')
        enviada = self.atividade(turma, prof, 'tarefa', 'Resumo do capítulo 2', -1, pontos=5)
        self.entrega(enviada, eu, -2)
        self.atividade(turma, prof, 'tarefa', 'Lista 2', -3, pontos=10)  # atrasada
        self.atividade(turma, prof, 'tarefa', 'Exercícios para a semana', random.choice([1, 2, 4]), pontos=10)
        self.atividade(turma, prof, 'prova', 'Prova bimestral', random.choice([6, 9, 11]), pontos=10, questoes=True)
