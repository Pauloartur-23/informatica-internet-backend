from django.utils import timezone
from rest_framework import serializers
from rest_framework.serializers import ModelSerializer

from core.models import User


class UserSerializer(ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'email', 'name', 'foto', 'capa', 'bio', 'lembretes_email', 'notificacoes_off']
        read_only_fields = ['id', 'email']


class MembroSerializer(ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'email', 'name', 'foto', 'capa', 'bio']


class UserRegistrationSerializer(ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    aceito_termos = serializers.BooleanField(write_only=True)

    class Meta:
        model = User
        fields = ['id', 'email', 'name', 'password', 'aceito_termos']

    def validate_aceito_termos(self, valor):
        if not valor:
            raise serializers.ValidationError('Aceite os Termos de uso e a Política de privacidade para criar a conta.')
        return valor

    def create(self, validated_data):
        validated_data.pop('aceito_termos')
        return User.objects.create_user(**validated_data, termos_aceitos_em=timezone.now())
