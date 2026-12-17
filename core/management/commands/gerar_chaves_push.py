"""Gera o par de chaves VAPID para o push do navegador. Copie as duas linhas para as variáveis do servidor."""

import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.core.management.base import BaseCommand


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode()


class Command(BaseCommand):
    help = 'Gera VAPID_PUBLIC_KEY e VAPID_PRIVATE_KEY.'

    def handle(self, *args, **kwargs):
        chave = ec.generate_private_key(ec.SECP256R1())
        privada = chave.private_numbers().private_value.to_bytes(32, 'big')
        publica = chave.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        self.stdout.write(f'VAPID_PUBLIC_KEY={_b64(publica)}')
        self.stdout.write(f'VAPID_PRIVATE_KEY={_b64(privada)}')
