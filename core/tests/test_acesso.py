import re
from unittest.mock import patch

from django.core import mail
from django.test import override_settings
from rest_framework.test import APITestCase

from core.models import User


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class SenhaTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user('ana@exemplo.com', 'senha-antiga-1', name='Ana')

    def pedir(self, email):
        return self.client.post('/api/acesso/esqueci-senha/', {'email': email}, format='json')

    def test_resposta_igual_com_ou_sem_conta(self):
        a = self.pedir('ana@exemplo.com')
        b = self.pedir('ninguem@exemplo.com')
        self.assertEqual(a.status_code, 200)
        self.assertEqual(a.data, b.data)
        self.assertEqual(len(mail.outbox), 1)

    def test_troca_a_senha_pelo_link_uma_vez(self):
        self.pedir('ana@exemplo.com')
        uid, token = re.search(r'/redefinir-senha/([^/]+)/(\S+)', mail.outbox[0].body).groups()
        resp = self.client.post(
            '/api/acesso/redefinir-senha/', {'uid': uid, 'token': token, 'senha': 'Nova-senha-boa-9'}, format='json'
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIn('access', resp.data)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Nova-senha-boa-9'))
        de_novo = self.client.post(
            '/api/acesso/redefinir-senha/', {'uid': uid, 'token': token, 'senha': 'Outra-senha-9x'}, format='json'
        )
        self.assertEqual(de_novo.status_code, 400)

    def test_senha_fraca_e_recusada(self):
        self.pedir('ana@exemplo.com')
        uid, token = re.search(r'/redefinir-senha/([^/]+)/(\S+)', mail.outbox[0].body).groups()
        resp = self.client.post(
            '/api/acesso/redefinir-senha/', {'uid': uid, 'token': token, 'senha': '123'}, format='json'
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn('senha', resp.data)

    def test_token_invalido(self):
        resp = self.client.post(
            '/api/acesso/redefinir-senha/', {'uid': 'xx', 'token': 'yy', 'senha': 'Nova-senha-boa-9'}, format='json'
        )
        self.assertEqual(resp.status_code, 400)


@override_settings(GOOGLE_CLIENT_ID='cliente-teste')
class GoogleTests(APITestCase):
    def test_sem_configuracao(self):
        with override_settings(GOOGLE_CLIENT_ID=''):
            resp = self.client.post('/api/acesso/google/', {'credencial': 'x'}, format='json')
        self.assertEqual(resp.status_code, 501)

    def test_token_recusado(self):
        with patch('core.views.acesso.conferir_token_google', return_value=None):
            resp = self.client.post('/api/acesso/google/', {'credencial': 'x'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_cria_conta_e_depois_reaproveita(self):
        dados = {'email': 'Bia@Gmail.com', 'name': 'Bia Souza', 'email_verified': 'true'}
        with patch('core.views.acesso.conferir_token_google', return_value=dados):
            primeira = self.client.post('/api/acesso/google/', {'credencial': 'x'}, format='json')
            segunda = self.client.post('/api/acesso/google/', {'credencial': 'x'}, format='json')
        self.assertEqual(primeira.status_code, 200)
        self.assertTrue(primeira.data['novo'])
        self.assertFalse(segunda.data['novo'])
        self.assertEqual(User.objects.filter(email__iexact='bia@gmail.com').count(), 1)
        self.assertFalse(User.objects.get(email__iexact='bia@gmail.com').has_usable_password())
        self.assertIsNotNone(User.objects.get(email__iexact='bia@gmail.com').termos_aceitos_em)


class RegistroTests(APITestCase):
    dados = {'email': 'caio@exemplo.com', 'name': 'Caio', 'password': 'senha-boa-123'}

    def test_sem_aceitar_os_termos_nao_cria(self):
        resp = self.client.post('/api/registro/', {**self.dados, 'aceito_termos': False}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('aceito_termos', resp.data)
        resp = self.client.post('/api/registro/', self.dados, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(User.objects.filter(email='caio@exemplo.com').exists())

    def test_aceitando_guarda_a_data(self):
        resp = self.client.post('/api/registro/', {**self.dados, 'aceito_termos': True}, format='json')
        self.assertEqual(resp.status_code, 201)
        self.assertNotIn('aceito_termos', resp.data)
        self.assertIsNotNone(User.objects.get(email='caio@exemplo.com').termos_aceitos_em)
