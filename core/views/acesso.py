"""
Entrar com o Google e recuperar a senha.

Google: o front recebe um ID token do Google Identity Services e manda aqui. O token é conferido
no endpoint oficial do Google (assinatura, validade e público = GOOGLE_CLIENT_ID). Se a conta não
existe, ela é criada sem senha.

Senha: o pedido sempre responde igual (não revela se o e-mail tem conta). O link leva ao front em
/redefinir-senha/<uid>/<token> e vale pelo tempo de PASSWORD_RESET_TIMEOUT do Django.
"""

import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from core.models import User

logger = logging.getLogger(__name__)

GOOGLE_TOKENINFO = 'https://oauth2.googleapis.com/tokeninfo'
GOOGLE_EMISSORES = {'accounts.google.com', 'https://accounts.google.com'}


def tokens_para(user):
    refresh = RefreshToken.for_user(user)
    return {'refresh': str(refresh), 'access': str(refresh.access_token)}


def conferir_token_google(credencial):
    """Devolve os dados do token se ele for válido para este app; senão, None."""
    url = f'{GOOGLE_TOKENINFO}?{urllib.parse.urlencode({"id_token": credencial})}'
    try:
        with urllib.request.urlopen(url, timeout=8) as resp:  # noqa: S310 (URL fixa do Google)
            dados = json.loads(resp.read())
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None
    if dados.get('aud') != settings.GOOGLE_CLIENT_ID or dados.get('iss') not in GOOGLE_EMISSORES:
        return None
    if str(dados.get('email_verified')).lower() != 'true' or not dados.get('email'):
        return None
    return dados


class GoogleSerializer(serializers.Serializer):
    credencial = serializers.CharField()


class GoogleLoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'acesso'

    @extend_schema(summary='Entrar com o Google', request=GoogleSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        if not settings.GOOGLE_CLIENT_ID:
            return Response(
                {'detail': 'Entrar com o Google ainda não foi configurado.'}, status=status.HTTP_501_NOT_IMPLEMENTED
            )
        dados_req = GoogleSerializer(data=request.data)
        dados_req.is_valid(raise_exception=True)
        dados = conferir_token_google(dados_req.validated_data['credencial'])
        if dados is None:
            return Response(
                {'detail': 'Não deu para confirmar sua conta Google. Tente de novo.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = User.objects.normalize_email(dados['email']).lower()
        user = User.objects.filter(email__iexact=email).first()
        criado = user is None
        if criado:
            # Entrar com o Google pela primeira vez cria a conta; a tela avisa que isso aceita os termos
            user = User.objects.create_user(
                email=email,
                password=None,
                name=dados.get('name') or email.split('@')[0],
                termos_aceitos_em=timezone.now(),
            )
        if not user.is_active:
            return Response({'detail': 'Esta conta está desativada.'}, status=status.HTTP_403_FORBIDDEN)
        return Response({**tokens_para(user), 'novo': criado})


class EsqueciSenhaSerializer(serializers.Serializer):
    email = serializers.EmailField()


class EsqueciSenhaView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'acesso'

    @extend_schema(
        summary='Pedir link para trocar a senha', request=EsqueciSenhaSerializer, responses={200: OpenApiTypes.OBJECT}
    )
    def post(self, request):
        dados = EsqueciSenhaSerializer(data=request.data)
        dados.is_valid(raise_exception=True)
        user = User.objects.filter(email__iexact=dados.validated_data['email'], is_active=True).first()
        if user is not None:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            link = f'{settings.FRONTEND_URLS[0]}/redefinir-senha/{uid}/{token}'
            nome = user.name or 'tudo bem'
            try:
                send_mail(
                    subject='Trocar sua senha',
                    message=(
                        f'Oi, {nome}!\n\nPara criar uma senha nova, abra o link abaixo:\n{link}\n\n'
                        'Se não foi você que pediu, pode ignorar este e-mail. Sua senha continua a mesma.'
                    ),
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[user.email],
                )
            except Exception:
                logger.exception('Falha ao enviar o e-mail de troca de senha')
        return Response({'detail': 'Se esse e-mail tiver conta, mandamos um link para trocar a senha.'})


class RedefinirSenhaSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    senha = serializers.CharField(write_only=True)


class RedefinirSenhaView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'acesso'

    @extend_schema(
        summary='Criar a senha nova pelo link', request=RedefinirSenhaSerializer, responses={200: OpenApiTypes.OBJECT}
    )
    def post(self, request):
        dados = RedefinirSenhaSerializer(data=request.data)
        dados.is_valid(raise_exception=True)
        invalido = Response(
            {'detail': 'Esse link expirou ou já foi usado. Peça outro.'}, status=status.HTTP_400_BAD_REQUEST
        )
        try:
            pk = force_str(urlsafe_base64_decode(dados.validated_data['uid']))
            user = User.objects.get(pk=pk, is_active=True)
        except (ValueError, TypeError, OverflowError, User.DoesNotExist):
            return invalido
        if not default_token_generator.check_token(user, dados.validated_data['token']):
            return invalido
        try:
            validate_password(dados.validated_data['senha'], user)
        except DjangoValidationError as exc:
            return Response({'senha': list(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        user.set_password(dados.validated_data['senha'])
        user.save(update_fields=['password'])
        return Response({**tokens_para(user), 'detail': 'Senha trocada.'})
