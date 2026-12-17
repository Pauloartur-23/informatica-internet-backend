from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from datetime import date, timedelta

from django.utils import timezone

from core.models import Entrega

from .test_sala_de_aula import Base, questao_me, questao_vf


class NotasTests(Base):
    def preparar(self):
        self.turma = self.criar_turma()
        self.entrar(self.aluno, self.turma)
        self.como(self.prof)
        hoje = timezone.localdate()
        resp = self.client.put(
            f'/api/turmas/{self.turma.id}/periodos/',
            {
                'calculo_notas': 'media_ponderada',
                'nota_maxima': 10,
                'media_aprovacao': 6,
                'periodos': [
                    {'nome': '1º trimestre', 'peso': 1, 'inicio': str(hoje - timedelta(days=60)), 'fim': str(hoje + timedelta(days=30))},
                    {'nome': '2º trimestre', 'peso': 2, 'inicio': str(hoje + timedelta(days=31)), 'fim': str(hoje + timedelta(days=120))},
                ],
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.p1, self.p2 = [p['id'] for p in resp.data['periodos']]

    def test_media_ponderada_e_situacao(self):
        self.preparar()
        a1 = self.criar_atividade(self.turma, tipo='tarefa', pontos='10', prazo=(timezone.now() + timedelta(days=2)).isoformat())
        a2 = self.criar_atividade(self.turma, tipo='tarefa', pontos='5', periodo=self.p2)
        Entrega.objects.create(atividade=a1, aluno=self.aluno, status='devolvida', nota=8)
        Entrega.objects.create(atividade=a2, aluno=self.aluno, status='devolvida', nota=5)
        self.como(self.aluno)
        resp = self.client.get(f'/api/turmas/{self.turma.id}/notas/')
        self.assertEqual(resp.status_code, 200)
        linha = resp.data['alunos'][0]
        self.assertEqual(linha['notas_periodos'][str(self.p1)], '8.00')
        self.assertEqual(linha['notas_periodos'][str(self.p2)], '10.00')
        # (8*1 + 10*2) / 3 = 9.33
        self.assertEqual(linha['final'], '9.33')
        self.assertEqual(linha['situacao'], 'aprovado')

    def test_aluno_so_ve_a_propria_nota(self):
        self.preparar()
        self.entrar(self.outro, self.turma)
        self.como(self.aluno)
        resp = self.client.get(f'/api/turmas/{self.turma.id}/notas/')
        self.assertEqual([a['aluno']['id'] for a in resp.data['alunos']], [self.aluno.id])
        self.como(self.prof)
        resp = self.client.get(f'/api/turmas/{self.turma.id}/notas/')
        self.assertEqual(len(resp.data['alunos']), 2)

    def test_aluno_nao_mexe_nos_periodos(self):
        self.preparar()
        self.como(self.aluno)
        resp = self.client.put(f'/api/turmas/{self.turma.id}/periodos/', {'periodos': []}, format='json')
        self.assertEqual(resp.status_code, 403)

    def test_boletim_junta_as_turmas(self):
        self.preparar()
        outra = self.criar_turma('Banco de Dados')
        self.entrar(self.aluno, outra)
        a = self.criar_atividade(outra, tipo='tarefa', pontos='10')
        Entrega.objects.create(atividade=a, aluno=self.aluno, status='devolvida', nota=4)
        self.como(self.aluno)
        resp = self.client.get('/api/boletim/')
        self.assertEqual(resp.status_code, 200)
        nomes = {t['turma_nome']: t for t in resp.data}
        self.assertEqual(set(nomes), {'Web II', 'Banco de Dados'})
        self.assertEqual(nomes['Banco de Dados']['final'], '4.00')
        self.assertEqual(nomes['Banco de Dados']['situacao'], 'abaixo_da_media')

    def test_prazo_perdido_conta_zero(self):
        self.preparar()
        a = self.criar_atividade(self.turma, tipo='tarefa', pontos='10', periodo=self.p1)
        a.prazo = timezone.now() - timedelta(hours=1)
        a.save()
        self.como(self.aluno)
        linha = self.client.get(f'/api/turmas/{self.turma.id}/notas/').data['alunos'][0]
        self.assertEqual(linha['atividades'][0]['estado'], 'perdida')
        self.assertEqual(linha['final'], '0.00')


class SorteioTests(Base):
    def test_cada_aluno_recebe_so_as_sorteadas(self):
        turma = self.criar_turma()
        self.entrar(self.aluno, turma)
        prova = self.criar_atividade(
            turma, tipo='prova', sortear=2, blocos=[questao_me(), questao_vf(), questao_me(correta=2), questao_vf(False)]
        )
        self.como(self.aluno)
        resp = self.client.post(f'/api/atividades/{prova.id}/iniciar/', format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        entrega = Entrega.objects.get(pk=resp.data['id'])
        self.assertTrue(entrega.questoes_sorteadas)
        self.assertEqual(len(entrega.ordem_questoes), 2)
        dados = self.client.get(f'/api/atividades/{prova.id}/').data
        recebidas = [b['id'] for b in dados['blocos'] if b['tipo'] == 'question']
        self.assertEqual(sorted(recebidas), sorted(entrega.ordem_questoes))
        self.assertEqual(dados['total_questoes'], 2)
        # A nota conta só as questões sorteadas.
        resp = self.client.post(f'/api/entregas/{entrega.id}/enviar/', {'respostas': {}}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        entrega.refresh_from_db()
        self.assertEqual(len(entrega.correcao), 2)


class QuestoesNovasTests(Base):
    def test_lacunas_associacao_e_ordenar(self):
        turma = self.criar_turma()
        self.entrar(self.aluno, turma)
        blocos = [
            {'tipo': 'question', 'dados': {'enunciado': 'Complete', 'modo': 'lacunas', 'texto': 'O [[for|para]] repete', 'pontos': 2}},
            {'tipo': 'question', 'dados': {'enunciado': 'Ligue', 'modo': 'associacao', 'pares': [{'a': 'HTML', 'b': 'estrutura'}, {'a': 'CSS', 'b': 'estilo'}]}},
            {'tipo': 'question', 'dados': {'enunciado': 'Ordene', 'modo': 'ordenar', 'itens': ['um', 'dois', 'três']}},
        ]
        prova = self.criar_atividade(turma, tipo='prova', blocos=blocos, mostrar_resultado='imediato')
        self.como(self.aluno)
        entrega_id = self.client.post(f'/api/atividades/{prova.id}/iniciar/', format='json').data['id']
        dados = self.client.get(f'/api/atividades/{prova.id}/').data
        q = {b['dados']['modo']: b for b in dados['blocos']}
        self.assertNotIn('texto', q['lacunas']['dados'])
        self.assertEqual(q['lacunas']['dados']['totalLacunas'], 1)
        self.assertNotIn('pares', q['associacao']['dados'])
        self.assertEqual(q['associacao']['dados']['colunaB'], ['estilo', 'estrutura'])
        self.assertNotIn('itens', q['ordenar']['dados'])
        respostas = {
            str(q['lacunas']['id']): ['Para'],
            str(q['associacao']['id']): {'0': 'estrutura', '1': 'estrutura'},
            str(q['ordenar']['id']): ['um', 'dois', 'três'],
        }
        self.client.post(f'/api/entregas/{entrega_id}/enviar/', {'respostas': respostas}, format='json')
        entrega = Entrega.objects.get(pk=entrega_id)
        # 2 (lacuna) + 0.5 (metade da associação) + 1 (ordem certa) = 3.5 de 4
        self.assertEqual(str(entrega.nota), '3.50')


class BancoTests(Base):
    def test_analisar_e_guardar(self):
        self.como(self.prof)
        texto = '1) Quanto é 1+1?\na) 1\nb) 2\nResposta: b\n\n2) O céu é azul?\nResposta: V\n'
        resp = self.client.post('/api/bancos/analisar/', {'texto': texto}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['total'], 2)
        self.assertEqual(resp.data['questoes'][0]['correta'], 1)
        banco = self.client.post('/api/bancos/', {'nome': 'Matemática'}, format='json').data
        resp = self.client.post(f"/api/bancos/{banco['id']}/questoes/", {'questoes': resp.data['questoes']}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(self.client.get('/api/bancos/').data[0]['total'], 2)
        self.como(self.aluno)
        self.assertEqual(self.client.get(f"/api/bancos/{banco['id']}/questoes/").status_code, 404)

    def test_analisar_sem_questoes(self):
        self.como(self.prof)
        resp = self.client.post('/api/bancos/analisar/', {'texto': '   '}, format='json')
        self.assertEqual(resp.status_code, 400)


class ComentariosAvisosTests(APITestCase):
    def setUp(self):
        from core.models import Aviso, Matricula, Turma
        U = get_user_model()
        self.prof = U.objects.create_user(email='p@x.com', password='x12345678', name='Prof')
        self.aluno = U.objects.create_user(email='a@x.com', password='x12345678', name='Aluno')
        self.outro = U.objects.create_user(email='o@x.com', password='x12345678', name='Outro')
        self.fora = U.objects.create_user(email='f@x.com', password='x12345678', name='Fora')
        self.turma = Turma.objects.create(nome='T', dono=self.prof)
        Matricula.objects.create(turma=self.turma, usuario=self.prof, papel='professor')
        Matricula.objects.create(turma=self.turma, usuario=self.aluno, papel='aluno')
        Matricula.objects.create(turma=self.turma, usuario=self.outro, papel='aluno')
        self.aviso = Aviso.objects.create(turma=self.turma, autor=self.prof, texto='Oi', imagem='https://exemplo.com/a.jpg')
        from core.models import Atividade
        self.ativ = Atividade.objects.create(turma=self.turma, autor=self.prof, tipo='tarefa', titulo='T1', status='publicada')

    def test_comentario_no_aviso(self):
        self.client.force_authenticate(self.aluno)
        r = self.client.post('/api/comentarios/', {'aviso': self.aviso.id, 'texto': 'Valeu!'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        r = self.client.get(f'/api/turmas/{self.turma.id}/avisos/')
        self.assertEqual(r.data[0]['total_comentarios'], 1)
        self.assertEqual(r.data[0]['imagem'], 'https://exemplo.com/a.jpg')
        self.client.force_authenticate(self.fora)
        r = self.client.post('/api/comentarios/', {'aviso': self.aviso.id, 'texto': 'Intruso'}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_conversa_particular(self):
        self.client.force_authenticate(self.aluno)
        r = self.client.post('/api/comentarios/', {'atividade': self.ativ.id, 'aluno': self.aluno.id, 'texto': 'Dúvida'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        r = self.client.post('/api/comentarios/', {'atividade': self.ativ.id, 'aluno': self.outro.id, 'texto': 'x'}, format='json')
        self.assertEqual(r.status_code, 403)
        self.client.force_authenticate(self.outro)
        r = self.client.get(f'/api/comentarios/?atividade={self.ativ.id}&aluno={self.aluno.id}')
        self.assertEqual(r.data, [])
        self.client.force_authenticate(self.prof)
        r = self.client.get(f'/api/comentarios/?atividade={self.ativ.id}&aluno={self.aluno.id}')
        self.assertEqual(len(r.data), 1)
        self.assertFalse(r.data[0]['autor_professor'])

    def test_rubrica_validada(self):
        self.client.force_authenticate(self.prof)
        r = self.client.patch(f'/api/atividades/{self.ativ.id}/', {'rubrica': [{'criterio': 'Clareza', 'niveis': [{'nome': 'Ótimo', 'pontos': 5}, {'nome': 'Fraco', 'pontos': '1'}]}]}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['rubrica'][0]['niveis'][1]['pontos'], 1.0)
        r = self.client.patch(f'/api/atividades/{self.ativ.id}/', {'rubrica': [{'criterio': 'X', 'niveis': []}]}, format='json')
        self.assertEqual(r.status_code, 400)
