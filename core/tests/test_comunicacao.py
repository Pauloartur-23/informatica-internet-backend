from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from core.models import Atividade, Chamada, Entrega, Notificacao, SinalChamada

from .test_trilhas_aovivo import Base


class GrupoTests(Base):
    def test_mensagens_e_nao_lidas(self):
        self.client.force_authenticate(self.aluno)
        r = self.client.post('/api/conversas/', {'turma': self.turma.id, 'texto': 'Oi, gente'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.client.post('/api/conversas/', {'turma': self.turma.id, 'texto': 'Alguém?'}, format='json')
        # Uma notificação só por turma até abrir o grupo
        self.assertEqual(Notificacao.objects.filter(usuario=self.outro, tipo='mensagem').count(), 1)

        self.client.force_authenticate(self.outro)
        self.assertEqual(self.client.get('/api/conversas/nao-lidas/').data, {self.turma.id: 2})
        r = self.client.get(f'/api/conversas/?turma={self.turma.id}')
        self.assertEqual([m['texto'] for m in r.data], ['Oi, gente', 'Alguém?'])
        self.assertEqual(self.client.get('/api/conversas/nao-lidas/').data, {})
        self.assertFalse(Notificacao.objects.filter(usuario=self.outro, tipo='mensagem', lida=False).exists())
        r = self.client.get(f'/api/conversas/?turma={self.turma.id}&depois={r.data[0]["id"]}')
        self.assertEqual(len(r.data), 1)

        # Não pode apagar a de outra pessoa; o professor pode
        mid = r.data[0]['id']
        self.assertEqual(self.client.delete(f'/api/conversas/{mid}/').status_code, 403)
        self.client.force_authenticate(self.prof)
        self.assertEqual(self.client.delete(f'/api/conversas/{mid}/').status_code, 204)

        self.client.force_authenticate(self.fora)
        self.assertEqual(self.client.get(f'/api/conversas/?turma={self.turma.id}').status_code, 404)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class ConviteTests(Base):
    def test_convite_so_para_cadastrados(self):
        self.client.force_authenticate(self.prof)
        r = self.client.post(
            f'/api/turmas/{self.turma.id}/convidar/',
            {'emails': 'f@x.com, ninguem@x.com; a@x.com'},
            format='json',
        )
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['enviados'], ['f@x.com'])
        self.assertEqual(r.data['nao_cadastrados'], ['ninguem@x.com'])
        self.assertEqual(r.data['ja_na_turma'], ['a@x.com'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.turma.codigo, mail.outbox[0].body)
        self.assertTrue(Notificacao.objects.filter(usuario=self.fora, tipo='convite').exists())

        self.client.force_authenticate(self.aluno)
        r = self.client.post(f'/api/turmas/{self.turma.id}/convidar/', {'emails': ['f@x.com']}, format='json')
        self.assertEqual(r.status_code, 403)


class ChamadaTests(Base):
    def test_chamada_com_sinais_mao_e_chat(self):
        self.client.force_authenticate(self.aluno)
        self.assertEqual(self.client.post('/api/chamadas/', {'turma': self.turma.id}, format='json').status_code, 403)

        self.client.force_authenticate(self.prof)
        r = self.client.post('/api/chamadas/', {'turma': self.turma.id, 'titulo': 'Revisão'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        cid = r.data['id']
        self.assertTrue(Notificacao.objects.filter(usuario=self.aluno, tipo='aovivo').exists())
        self.client.post(f'/api/chamadas/{cid}/sinal/', {}, format='json')

        self.client.force_authenticate(self.aluno)
        r = self.client.post(f'/api/chamadas/{cid}/sinal/', {'mao': True}, format='json')
        self.assertEqual(len(r.data['pessoas']), 2)
        self.client.post(
            f'/api/chamadas/{cid}/sinal/',
            {
                'sinais': [
                    {'para': self.prof.id, 'tipo': 'offer', 'dados': {'sdp': 'x'}},
                    {'para': self.fora.id, 'tipo': 'offer'},
                ]
            },
            format='json',
        )
        self.assertEqual(SinalChamada.objects.count(), 1)
        self.client.post('/api/conversas/', {'turma': self.turma.id, 'texto': 'Dúvida', 'chamada': cid}, format='json')

        self.client.force_authenticate(self.prof)
        r = self.client.post(f'/api/chamadas/{cid}/sinal/', {}, format='json')
        self.assertEqual(r.data['sinais'][0]['tipo'], 'offer')
        self.assertTrue(next(p for p in r.data['pessoas'] if p['id'] == self.aluno.id)['mao'])
        self.assertEqual(r.data['mensagens'][0]['texto'], 'Dúvida')
        # A mensagem da chamada não aparece no grupo da turma
        self.assertEqual(self.client.get(f'/api/conversas/?turma={self.turma.id}').data, [])

        self.client.post(f'/api/chamadas/{cid}/abaixar-mao/', {'usuario': self.aluno.id}, format='json')
        r = self.client.post(f'/api/chamadas/{cid}/encerrar/', format='json')
        self.assertFalse(r.data['ativa'])
        self.assertTrue(self.client.post(f'/api/chamadas/{cid}/sinal/', {}, format='json').data['encerrada'])
        self.assertFalse(Chamada.objects.get(pk=cid).ativa)

    def test_aula_ao_vivo_reaproveita_chamada(self):
        self.tar.formato = 'aula_ao_vivo'
        self.tar.save()
        self.client.force_authenticate(self.prof)
        a = self.client.post('/api/chamadas/', {'atividade': self.tar.id}, format='json').data['id']
        b = self.client.post('/api/chamadas/', {'atividade': self.tar.id}, format='json').data['id']
        self.assertEqual(a, b)


class ProvaSaidaTests(Base):
    def test_segunda_saida_anula_a_prova(self):
        prova = Atividade.objects.create(
            turma=self.turma, autor=self.prof, tipo='prova', titulo='P1', status='publicada'
        )
        self.client.force_authenticate(self.aluno)
        eid = self.client.post(f'/api/atividades/{prova.id}/iniciar/').data['id']
        r = self.client.post(f'/api/entregas/{eid}/sair/')
        self.assertEqual((r.data['saidas'], r.data['anulada'], r.data['status']), (1, False, 'em_andamento'))
        r = self.client.post(f'/api/entregas/{eid}/sair/')
        self.assertTrue(r.data['anulada'])
        self.assertEqual(r.data['status'], 'devolvida')
        self.assertEqual(Entrega.objects.get(pk=eid).nota, 0)
        self.assertTrue(Notificacao.objects.filter(usuario=self.prof, tipo='entrega').exists())
        # Outra pessoa não registra saída por ele
        self.client.force_authenticate(self.outro)
        self.assertIn(self.client.post(f'/api/entregas/{eid}/sair/').status_code, (403, 404))


class GrupoAnexoTests(Base):
    def test_foto_audio_e_reacao(self):
        self.client.force_authenticate(self.aluno)
        foto = SimpleUploadedFile('f.png', b'\x89PNG....', content_type='image/png')
        r = self.client.post('/api/conversas/', {'turma': self.turma.id, 'anexo': foto}, format='multipart')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['anexo']['tipo'], 'imagem')
        audio = SimpleUploadedFile('a.webm', b'....', content_type='audio/webm')
        r = self.client.post(
            '/api/conversas/', {'turma': self.turma.id, 'anexo': audio, 'duracao': 3.5}, format='multipart'
        )
        self.assertEqual(r.data['anexo']['tipo'], 'audio')
        self.assertEqual(r.data['anexo']['duracao'], 3.5)
        self.assertEqual(self.client.post('/api/conversas/', {'turma': self.turma.id}, format='json').status_code, 400)
        mid = r.data['id']
        self.client.force_authenticate(self.outro)
        r = self.client.post(f'/api/conversas/{mid}/reagir/', {'emoji': '👍'}, format='json')
        self.assertEqual(r.data['reacoes'], {'👍': [self.outro.id]})
        r = self.client.post(f'/api/conversas/{mid}/reagir/', {'emoji': '👍'}, format='json')
        self.assertEqual(r.data['reacoes'], {})

    def test_resumo_da_pessoa(self):
        self.client.force_authenticate(self.outro)
        r = self.client.get(f'/api/turmas/{self.turma.id}/pessoas/{self.aluno.id}/resumo/')
        self.assertEqual(r.data['nome'], 'Ana')
        self.assertEqual(r.data['email'], '')
        self.assertIsNone(r.data['numeros'])
        self.client.force_authenticate(self.prof)
        r = self.client.get(f'/api/turmas/{self.turma.id}/pessoas/{self.aluno.id}/resumo/')
        self.assertEqual(r.data['email'], 'a@x.com')
        self.assertEqual(r.data['numeros']['atividades'], 1)
