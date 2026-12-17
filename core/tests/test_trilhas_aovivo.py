from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APITestCase

from core.models import Atividade, Bloco, Entrega, Matricula, Turma


class Base(APITestCase):
    def setUp(self):
        U = get_user_model()
        self.prof = U.objects.create_user(email='p@x.com', password='x12345678', name='Prof')
        self.aluno = U.objects.create_user(email='a@x.com', password='x12345678', name='Ana')
        self.outro = U.objects.create_user(email='b@x.com', password='x12345678', name='Bia')
        self.fora = U.objects.create_user(email='f@x.com', password='x12345678', name='Fora')
        self.turma = Turma.objects.create(nome='Lógica', dono=self.prof)
        Matricula.objects.create(turma=self.turma, usuario=self.prof, papel='professor')
        Matricula.objects.create(turma=self.turma, usuario=self.aluno, papel='aluno')
        Matricula.objects.create(turma=self.turma, usuario=self.outro, papel='aluno')
        self.mat = Atividade.objects.create(
            turma=self.turma, autor=self.prof, tipo='material', titulo='Leia', status='publicada'
        )
        self.tar = Atividade.objects.create(
            turma=self.turma, autor=self.prof, tipo='tarefa', titulo='Faça', status='publicada'
        )


class TrilhaTests(Base):
    def test_trilha_progresso_e_certificado(self):
        self.client.force_authenticate(self.prof)
        r = self.client.post(
            '/api/trilhas/',
            {'turma': self.turma.id, 'titulo': 'Começo', 'atividades': [self.mat.id, self.tar.id]},
            format='json',
        )
        self.assertEqual(r.status_code, 201, r.data)
        tid = r.data['id']
        self.assertEqual(len(r.data['passos']), 2)

        self.client.force_authenticate(self.aluno)
        r = self.client.post('/api/trilhas/', {'turma': self.turma.id, 'titulo': 'X'}, format='json')
        self.assertEqual(r.status_code, 403)
        r = self.client.get(f'/api/trilhas/{tid}/')
        self.assertEqual([p['liberado'] for p in r.data['passos']], [True, False])
        self.assertEqual(self.client.get(f'/api/trilhas/{tid}/certificado/').status_code, 400)

        self.assertEqual(self.client.post('/api/leituras/', {'atividade': self.mat.id}, format='json').status_code, 201)
        self.assertEqual(self.client.post('/api/leituras/', {'atividade': self.mat.id}, format='json').status_code, 200)
        Entrega.objects.create(atividade=self.tar, aluno=self.aluno, status='enviada')
        r = self.client.get(f'/api/trilhas/{tid}/')
        self.assertTrue(r.data['progresso']['concluida'])
        r = self.client.get(f'/api/trilhas/{tid}/certificado/')
        self.assertEqual(r.status_code, 200, r.data)
        codigo = r.data['codigo']
        self.assertEqual(r.data['aluno'], 'Ana')

        self.client.force_authenticate(None)
        r = self.client.get(f'/api/certificados/{codigo.lower()}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['trilha'], 'Começo')
        self.assertEqual(self.client.get('/api/certificados/NAOEXISTE/').status_code, 404)

    def test_atividade_de_outra_turma_recusada(self):
        outra = Turma.objects.create(nome='Outra', dono=self.prof)
        a = Atividade.objects.create(turma=outra, autor=self.prof, tipo='tarefa', titulo='Z', status='publicada')
        self.client.force_authenticate(self.prof)
        r = self.client.post(
            '/api/trilhas/', {'turma': self.turma.id, 'titulo': 'X', 'atividades': [a.id]}, format='json'
        )
        self.assertEqual(r.status_code, 400)

    def test_quem_esta_fora_nao_ve(self):
        self.client.force_authenticate(self.prof)
        tid = self.client.post('/api/trilhas/', {'turma': self.turma.id, 'titulo': 'X'}, format='json').data['id']
        self.client.force_authenticate(self.fora)
        self.assertEqual(self.client.get(f'/api/trilhas/{tid}/').status_code, 404)


class AoVivoTests(Base):
    def setUp(self):
        super().setUp()
        self.prova = Atividade.objects.create(
            turma=self.turma, autor=self.prof, tipo='prova', titulo='Quiz', status='rascunho'
        )
        Bloco.objects.create(
            atividade=self.prova,
            tipo='question',
            ordem=0,
            dados={
                'modo': 'multipla_escolha',
                'enunciado': '2+2?',
                'alternativas': [{'texto': '3'}, {'texto': '4'}],
                'correta': 1,
            },
        )
        Bloco.objects.create(
            atividade=self.prova, tipo='question', ordem=1, dados={'modo': 'discursiva', 'enunciado': 'Explique'}
        )
        Bloco.objects.create(
            atividade=self.prova,
            tipo='question',
            ordem=2,
            dados={'modo': 'verdadeiro_falso', 'enunciado': 'Céu é azul', 'respostaVf': True},
        )

    def test_fluxo_completo(self):
        self.client.force_authenticate(self.aluno)
        self.assertEqual(self.client.post('/api/aovivo/', {'atividade': self.prova.id}, format='json').status_code, 403)
        self.client.force_authenticate(self.prof)
        r = self.client.post('/api/aovivo/', {'atividade': self.prova.id, 'segundos': 30}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        sid = r.data['id']
        self.assertEqual(r.data['total'], 2)  # só objetivas
        r = self.client.post(f'/api/aovivo/{sid}/avancar/')
        self.assertEqual(r.data['estado'], 'pergunta')
        self.assertNotIn('correta', r.data['pergunta'])

        self.client.force_authenticate(self.aluno)
        r = self.client.get(f'/api/aovivo/{sid}/')
        self.assertNotIn('correta', r.data['pergunta'])
        self.assertNotIn('ranking', r.data)
        self.assertEqual(
            self.client.post(f'/api/aovivo/{sid}/responder/', {'resposta': 1}, format='json').status_code, 201
        )
        self.assertEqual(
            self.client.post(f'/api/aovivo/{sid}/responder/', {'resposta': 0}, format='json').status_code, 400
        )
        self.client.force_authenticate(self.outro)
        self.client.post(f'/api/aovivo/{sid}/responder/', {'resposta': 0}, format='json')

        self.client.force_authenticate(self.prof)
        r = self.client.post(f'/api/aovivo/{sid}/avancar/')
        self.assertEqual(r.data['estado'], 'resultado')
        self.assertEqual(r.data['pergunta']['correta'], 1)
        self.assertEqual(r.data['ranking'][0]['nome'], 'Ana')
        self.assertGreaterEqual(r.data['ranking'][0]['pontos'], 500)

        self.client.force_authenticate(self.aluno)
        r = self.client.get(f'/api/aovivo/{sid}/')
        self.assertTrue(r.data['minha_resposta']['correta'])
        self.assertEqual(r.data['eu']['posicao'], 1)
        self.assertEqual(
            self.client.post(f'/api/aovivo/{sid}/responder/', {'resposta': 1}, format='json').status_code, 400
        )

        self.client.force_authenticate(self.prof)
        self.client.post(f'/api/aovivo/{sid}/avancar/')  # pergunta 2
        r = self.client.post(f'/api/aovivo/{sid}/avancar/')  # resultado
        r = self.client.post(f'/api/aovivo/{sid}/avancar/')  # fim
        self.assertEqual(r.data['estado'], 'fim')
        self.assertEqual(self.client.get(f'/api/aovivo/?turma={self.turma.id}').data, [])

        self.client.force_authenticate(self.fora)
        self.assertEqual(self.client.get(f'/api/aovivo/{sid}/').status_code, 404)


class LembreteTests(Base):
    def test_manda_uma_vez_e_respeita_preferencia(self):
        self.tar.prazo = timezone.now() + timedelta(hours=5)
        self.tar.save()
        self.outro.lembretes_email = False
        self.outro.save()
        call_command('enviar_lembretes', stdout=StringIO())
        self.assertEqual([m.to for m in mail.outbox], [['a@x.com']])
        self.assertIn('Faça', mail.outbox[0].subject)
        call_command('enviar_lembretes', stdout=StringIO())
        self.assertEqual(len(mail.outbox), 1)


class NotificacaoTests(Base):
    def test_atividade_publicada_avisa_alunos_uma_vez(self):
        from core.models import Notificacao

        a = Atividade.objects.create(
            turma=self.turma, autor=self.prof, tipo='tarefa', titulo='Lista 9', status='rascunho'
        )
        self.assertFalse(Notificacao.objects.filter(titulo__contains='Lista 9').exists())
        a.status = 'publicada'
        a.save()
        a.save()
        self.assertEqual(Notificacao.objects.filter(titulo__contains='Lista 9').count(), 2)  # Ana e Bia
        self.client.force_authenticate(self.aluno)
        r = self.client.get('/api/notificacoes/')
        self.assertGreaterEqual(r.data['nao_lidas'], 1)
        self.client.post('/api/notificacoes/ler-todas/')
        self.assertEqual(self.client.get('/api/notificacoes/').data['nao_lidas'], 0)

    def test_preferencia_desliga_tipo(self):
        from core.models import Notificacao

        self.aluno.notificacoes_off = {'atividade': False}
        self.aluno.save()
        Atividade.objects.create(turma=self.turma, autor=self.prof, tipo='tarefa', titulo='Lista X', status='publicada')
        self.assertFalse(Notificacao.objects.filter(usuario=self.aluno, titulo__contains='Lista X').exists())
        self.assertTrue(Notificacao.objects.filter(usuario=self.outro, titulo__contains='Lista X').exists())

    def test_agenda_ics(self):
        self.tar.prazo = timezone.now() + timedelta(days=2)
        self.tar.save()
        self.client.force_authenticate(self.aluno)
        url = self.client.post('/api/notificacoes/agenda/').data['url']
        caminho = url[url.index('/api/') :]
        self.client.force_authenticate(None)
        r = self.client.get(caminho)
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'BEGIN:VEVENT', r.content)
        self.assertIn('Faça'.encode(), r.content)
        self.assertEqual(self.client.get('/api/agenda/tokenerradotokenerrado.ics').status_code, 404)
