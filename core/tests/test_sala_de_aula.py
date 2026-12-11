from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from core.models import Atividade, Bloco, Entrega, Matricula, Turma, User


def questao_me(correta=1, pontos=1):
    return {
        'tipo': 'question',
        'dados': {
            'enunciado': 'Quanto é 1 + 1?',
            'modo': 'multipla_escolha',
            'alternativas': [{'texto': '1'}, {'texto': '2'}, {'texto': '3'}],
            'correta': correta,
            'pontos': pontos,
        },
    }


def questao_vf(resposta=True):
    return {
        'tipo': 'question',
        'dados': {'enunciado': 'O céu é azul?', 'modo': 'verdadeiro_falso', 'respostaVf': resposta},
    }


class Base(APITestCase):
    def setUp(self):
        self.prof = User.objects.create_user('prof@exemplo.com', 'senha-segura-1', name='Prof')
        self.aluno = User.objects.create_user('aluno@exemplo.com', 'senha-segura-1', name='Aluno')
        self.outro = User.objects.create_user('outro@exemplo.com', 'senha-segura-1', name='Outro')

    def como(self, user):
        self.client.force_authenticate(user)

    def criar_turma(self, nome='Web II'):
        self.como(self.prof)
        resp = self.client.post('/api/turmas/', {'nome': nome}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        return Turma.objects.get(pk=resp.data['id'])

    def entrar(self, user, turma):
        self.como(user)
        return self.client.post('/api/turmas/entrar/', {'codigo': turma.codigo}, format='json')

    def criar_atividade(self, turma, **extra):
        self.como(self.prof)
        dados = {'turma': turma.id, 'titulo': 'Atividade', 'status': 'publicada', **extra}
        resp = self.client.post('/api/atividades/', dados, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        return Atividade.objects.get(pk=resp.data['id'])


class TurmaTests(Base):
    def test_criar_turma_gera_codigo_e_matricula_professor(self):
        turma = self.criar_turma()
        self.assertRegex(turma.codigo, r'^[A-Z2-9]{3}-[A-Z2-9]{3}$')
        self.assertTrue(turma.eh_professor(self.prof))

    def test_aluno_entra_pelo_codigo_com_ou_sem_hifen(self):
        turma = self.criar_turma()
        self.como(self.aluno)
        resp = self.client.post('/api/turmas/entrar/', {'codigo': turma.codigo.replace('-', '').lower()}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['papel'], 'aluno')
        self.assertEqual(turma.papel_de(self.aluno), 'aluno')

    def test_total_de_alunos_conta_todos_os_membros(self):
        turma = self.criar_turma()
        self.entrar(self.aluno, turma)
        self.entrar(self.outro, turma)
        for user in (self.prof, self.aluno):
            self.como(user)
            resp = self.client.get(f'/api/turmas/{turma.id}/')
            self.assertEqual(resp.data['total_alunos'], 2)

    def test_codigo_invalido(self):
        self.como(self.aluno)
        resp = self.client.post('/api/turmas/entrar/', {'codigo': 'ZZZ-999'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_turma_fechada_nao_aceita_novos(self):
        turma = self.criar_turma()
        turma.aceita_novos = False
        turma.save()
        self.assertEqual(self.entrar(self.aluno, turma).status_code, 400)

    def test_quem_nao_participa_nao_ve_a_turma(self):
        turma = self.criar_turma()
        self.como(self.outro)
        self.assertEqual(self.client.get(f'/api/turmas/{turma.id}/').status_code, 404)
        self.assertEqual(self.client.get('/api/turmas/').data, [])

    def test_aluno_nao_edita_turma_nem_publica_aviso(self):
        turma = self.criar_turma()
        self.entrar(self.aluno, turma)
        self.assertEqual(self.client.patch(f'/api/turmas/{turma.id}/', {'nome': 'X'}, format='json').status_code, 403)
        self.assertEqual(
            self.client.post(f'/api/turmas/{turma.id}/avisos/', {'texto': 'oi'}, format='json').status_code, 403
        )
        self.assertEqual(self.client.post(f'/api/turmas/{turma.id}/novo-codigo/').status_code, 403)

    def test_professor_remove_aluno(self):
        turma = self.criar_turma()
        self.entrar(self.aluno, turma)
        self.como(self.prof)
        resp = self.client.post(f'/api/turmas/{turma.id}/pessoas/{self.aluno.id}/', {'acao': 'remover'}, format='json')
        self.assertEqual(resp.status_code, 204)
        self.assertIsNone(turma.papel_de(self.aluno))

    def test_usuario_so_ve_os_proprios_dados(self):
        self.como(self.aluno)
        self.assertEqual(self.client.get('/api/usuarios/').status_code, 404)
        self.assertEqual(self.client.get('/api/usuarios/me/').data['email'], 'aluno@exemplo.com')


class AtividadeTests(Base):
    def setUp(self):
        super().setUp()
        self.turma = self.criar_turma()
        self.entrar(self.aluno, self.turma)

    def test_aluno_nao_cria_atividade(self):
        self.como(self.aluno)
        resp = self.client.post('/api/atividades/', {'turma': self.turma.id, 'titulo': 'X'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_aluno_nao_ve_rascunho_nem_publicacao_futura(self):
        self.criar_atividade(self.turma, titulo='Rascunho', status='rascunho')
        self.criar_atividade(self.turma, titulo='Futura', publicar_em=(timezone.now() + timedelta(days=1)).isoformat())
        self.criar_atividade(self.turma, titulo='Publicada')
        self.como(self.aluno)
        titulos = [a['titulo'] for a in self.client.get('/api/atividades/').data['results']]
        self.assertEqual(titulos, ['Publicada'])

    def test_quem_nao_esta_na_turma_nao_ve_atividade(self):
        atividade = self.criar_atividade(self.turma)
        self.como(self.outro)
        self.assertEqual(self.client.get(f'/api/atividades/{atividade.id}/').status_code, 404)

    def test_aluno_nao_edita_nem_apaga(self):
        atividade = self.criar_atividade(self.turma)
        self.como(self.aluno)
        self.assertEqual(
            self.client.patch(f'/api/atividades/{atividade.id}/', {'titulo': 'X'}, format='json').status_code, 403
        )
        self.assertEqual(self.client.delete(f'/api/atividades/{atividade.id}/').status_code, 403)

    def test_material_nao_mostra_gabarito_ao_aluno(self):
        atividade = self.criar_atividade(self.turma, tipo='material', blocos=[questao_me()])
        self.como(self.aluno)
        dados = self.client.get(f'/api/atividades/{atividade.id}/').data['blocos'][0]['dados']
        self.assertNotIn('correta', dados)
        self.como(self.prof)
        dados = self.client.get(f'/api/atividades/{atividade.id}/').data['blocos'][0]['dados']
        self.assertEqual(dados['correta'], 1)

    def test_editar_mantem_id_dos_blocos(self):
        atividade = self.criar_atividade(self.turma, blocos=[questao_me(), questao_vf()])
        self.como(self.prof)
        blocos = self.client.get(f'/api/atividades/{atividade.id}/').data['blocos']
        ids = [b['id'] for b in blocos]
        resp = self.client.patch(
            f'/api/atividades/{atividade.id}/',
            {'blocos': [blocos[1], {'tipo': 'text', 'dados': {'content': 'oi'}}]},
            format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['blocos'][0]['id'], ids[1])
        self.assertFalse(Bloco.objects.filter(id=ids[0]).exists())


class ProvaTests(Base):
    def setUp(self):
        super().setUp()
        self.turma = self.criar_turma()
        self.entrar(self.aluno, self.turma)
        self.prova = self.criar_atividade(
            self.turma, tipo='prova', mostrar_resultado='manual', blocos=[questao_me(correta=1), questao_vf(True)]
        )
        self.q1, self.q2 = self.prova.blocos.order_by('ordem').values_list('id', flat=True)

    def test_aluno_nao_ve_questoes_antes_de_comecar(self):
        self.como(self.aluno)
        self.assertEqual(self.client.get(f'/api/atividades/{self.prova.id}/').data['blocos'], [])
        lista = self.client.get('/api/atividades/').data['results']
        self.assertEqual(lista[0]['blocos'], [])

    def test_fluxo_completo_sem_vazar_gabarito(self):
        self.como(self.aluno)
        resp = self.client.post(f'/api/atividades/{self.prova.id}/iniciar/')
        self.assertEqual(resp.status_code, 201, resp.data)
        entrega_id = resp.data['id']

        blocos = self.client.get(f'/api/atividades/{self.prova.id}/').data['blocos']
        self.assertEqual(len(blocos), 2)
        for bloco in blocos:
            self.assertNotIn('correta', bloco['dados'])
            self.assertNotIn('respostaVf', bloco['dados'])

        # autosave
        resp = self.client.patch(f'/api/entregas/{entrega_id}/', {'respostas': {str(self.q1): 1}}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)

        resp = self.client.post(
            f'/api/entregas/{entrega_id}/enviar/', {'respostas': {str(self.q1): 1, str(self.q2): False}}, format='json'
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['status'], 'devolvida')
        # Resultado manual: aluno ainda não vê nota nem gabarito
        self.assertIsNone(resp.data['nota'])
        self.assertIsNone(resp.data['correcao'])
        blocos = self.client.get(f'/api/atividades/{self.prova.id}/').data['blocos']
        self.assertNotIn('correta', blocos[0]['dados'])

        # Não dá para editar depois de enviar
        resp = self.client.patch(f'/api/entregas/{entrega_id}/', {'respostas': {}}, format='json')
        self.assertEqual(resp.status_code, 400)

        # Professor vê a nota automática
        self.como(self.prof)
        entregas = self.client.get(f'/api/atividades/{self.prova.id}/entregas/').data
        self.assertEqual(entregas[0]['nota'], '1.00')
        self.assertEqual(self.client.post(f'/api/atividades/{self.prova.id}/liberar-resultado/').status_code, 200)

        # Depois de liberar, o aluno vê nota e gabarito
        self.como(self.aluno)
        minhas = self.client.get(f'/api/atividades/{self.prova.id}/minhas-entregas/').data
        self.assertEqual(minhas[0]['nota'], '1.00')
        blocos = self.client.get(f'/api/atividades/{self.prova.id}/').data['blocos']
        self.assertIn('correta', blocos[0]['dados'])

    def test_aluno_nao_ve_entrega_de_outro(self):
        Matricula.objects.create(turma=self.turma, usuario=self.outro)
        self.como(self.aluno)
        entrega_id = self.client.post(f'/api/atividades/{self.prova.id}/iniciar/').data['id']
        self.como(self.outro)
        self.assertEqual(self.client.get(f'/api/entregas/{entrega_id}/').status_code, 404)
        self.assertEqual(self.client.get(f'/api/atividades/{self.prova.id}/entregas/').status_code, 403)

    def test_limite_de_tentativas(self):
        self.como(self.aluno)
        entrega_id = self.client.post(f'/api/atividades/{self.prova.id}/iniciar/').data['id']
        self.client.post(f'/api/entregas/{entrega_id}/enviar/', {}, format='json')
        self.assertEqual(self.client.post(f'/api/atividades/{self.prova.id}/iniciar/').status_code, 400)

    def test_iniciar_de_novo_retoma_a_mesma_tentativa(self):
        self.como(self.aluno)
        a = self.client.post(f'/api/atividades/{self.prova.id}/iniciar/').data['id']
        b = self.client.post(f'/api/atividades/{self.prova.id}/iniciar/').data['id']
        self.assertEqual(a, b)

    def test_tempo_esgotado_envia_automaticamente(self):
        self.prova.tempo_limite = 10
        self.prova.save()
        self.como(self.aluno)
        entrega_id = self.client.post(f'/api/atividades/{self.prova.id}/iniciar/').data['id']
        Entrega.objects.filter(pk=entrega_id).update(
            iniciada_em=timezone.now() - timedelta(minutes=11), respostas={str(self.q1): 1}
        )
        resp = self.client.patch(f'/api/entregas/{entrega_id}/', {'respostas': {str(self.q1): 0}}, format='json')
        self.assertEqual(resp.status_code, 400)
        entrega = Entrega.objects.get(pk=entrega_id)
        self.assertEqual(entrega.status, Entrega.Status.DEVOLVIDA)
        self.assertEqual(entrega.respostas, {str(self.q1): 1})

    def test_prova_com_prazo_encerrado_nao_inicia(self):
        self.prova.prazo = timezone.now() - timedelta(minutes=1)
        self.prova.save()
        self.como(self.aluno)
        self.assertEqual(self.client.post(f'/api/atividades/{self.prova.id}/iniciar/').status_code, 400)

    def test_embaralhar_mantem_as_mesmas_questoes(self):
        self.prova.embaralhar = True
        self.prova.save()
        self.como(self.aluno)
        self.client.post(f'/api/atividades/{self.prova.id}/iniciar/')
        ids = {b['id'] for b in self.client.get(f'/api/atividades/{self.prova.id}/').data['blocos']}
        self.assertEqual(ids, {self.q1, self.q2})

    def test_nota_escalada_para_o_valor_da_prova(self):
        self.prova.pontos = 10
        self.prova.save()
        self.como(self.aluno)
        entrega_id = self.client.post(f'/api/atividades/{self.prova.id}/iniciar/').data['id']
        self.client.post(f'/api/entregas/{entrega_id}/enviar/', {'respostas': {str(self.q1): 1}}, format='json')
        self.assertEqual(Entrega.objects.get(pk=entrega_id).nota, 5)


class TarefaTests(Base):
    def test_discursiva_espera_correcao_do_professor(self):
        turma = self.criar_turma()
        self.entrar(self.aluno, turma)
        tarefa = self.criar_atividade(
            turma,
            tipo='tarefa',
            blocos=[{'tipo': 'question', 'dados': {'enunciado': 'Explique', 'modo': 'discursiva'}}],
        )
        self.como(self.aluno)
        entrega_id = self.client.post(f'/api/atividades/{tarefa.id}/iniciar/').data['id']
        resp = self.client.post(f'/api/entregas/{entrega_id}/enviar/', {'texto': 'Minha resposta'}, format='json')
        self.assertEqual(resp.data['status'], 'enviada')
        self.assertFalse(resp.data['resultado_visivel'])

        self.como(self.prof)
        resp = self.client.post(
            f'/api/entregas/{entrega_id}/corrigir/', {'nota': '8.5', 'comentario': 'Bom'}, format='json'
        )
        self.assertEqual(resp.status_code, 200, resp.data)

        self.como(self.aluno)
        resp = self.client.get(f'/api/entregas/{entrega_id}/')
        self.assertEqual(resp.data['nota'], '8.50')
        self.assertEqual(resp.data['comentario'], 'Bom')

    def test_aluno_nao_corrige(self):
        turma = self.criar_turma()
        self.entrar(self.aluno, turma)
        tarefa = self.criar_atividade(turma, tipo='tarefa')
        self.como(self.aluno)
        entrega_id = self.client.post(f'/api/atividades/{tarefa.id}/iniciar/').data['id']
        resp = self.client.post(f'/api/entregas/{entrega_id}/corrigir/', {'nota': 10}, format='json')
        self.assertEqual(resp.status_code, 403)

    def test_nota_fora_do_valor_da_tarefa(self):
        turma = self.criar_turma()
        self.entrar(self.aluno, turma)
        tarefa = self.criar_atividade(turma, tipo='tarefa')
        tarefa.pontos = 10
        tarefa.save()
        self.como(self.aluno)
        entrega_id = self.client.post(f'/api/atividades/{tarefa.id}/iniciar/').data['id']
        self.como(self.prof)
        for nota in ('11', '-1'):
            resp = self.client.post(f'/api/entregas/{entrega_id}/corrigir/', {'nota': nota}, format='json')
            self.assertEqual(resp.status_code, 400, nota)


class ExportarTests(Base):
    def test_markdown_com_gabarito(self):
        turma = self.criar_turma()
        atividade = self.criar_atividade(
            turma,
            blocos=[
                {'tipo': 'heading', 'dados': {'content': 'Tópico', 'level': 2}},
                {
                    'tipo': 'question',
                    'dados': {
                        'enunciado': 'Qual?',
                        'modo': 'multipla_escolha',
                        'alternativas': [{'texto': 'a'}, {'texto': 'b'}],
                        'correta': 1,
                    },
                },
            ],
        )
        self.como(self.prof)
        texto = self.client.get(f'/api/atividades/{atividade.id}/exportar/').content.decode()
        self.assertIn('## Tópico', texto)
        self.assertIn('- (x) b', texto)
