"""
Database models.
"""

from django.contrib.auth.models import (
    AbstractBaseUser,
    BaseUserManager,
    PermissionsMixin,
)
from django.db import models
from django.utils.translation import gettext_lazy as _


class UserManager(BaseUserManager):
    """Manager for users."""

    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        """Create, save and return a new user."""
        if not email:
            raise ValueError('Users must have an email address.')

        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)

        return user

    def create_superuser(self, email, password):
        """Create, save and return a new superuser."""
        user = self.create_user(email, password)
        user.is_staff = True
        user.is_superuser = True
        user.save(using=self._db)

        return user


class User(AbstractBaseUser, PermissionsMixin):
    """User model in the system."""

    email = models.EmailField(max_length=255, unique=True, verbose_name=_('email'), help_text=_('Email'))
    name = models.CharField(max_length=255, blank=True, null=True, verbose_name=_('name'), help_text=_('Username'))
    is_active = models.BooleanField(
        default=True, verbose_name=_('Usuário está ativo'), help_text=_('Indica que este usuário está ativo.')
    )
    is_staff = models.BooleanField(
        default=False,
        verbose_name=_('Usuário é da equipe'),
        help_text=_('Indica que este usuário pode acessar o Admin.'),
    )

    foto = models.URLField(max_length=500, blank=True, default='', verbose_name=_('Foto de perfil'))
    capa = models.URLField(max_length=500, blank=True, default='', verbose_name=_('Capa do perfil'))
    bio = models.CharField(max_length=280, blank=True, default='', verbose_name=_('Sobre mim'))
    # Endereço secreto do calendário (.ics) para assinar no Google Agenda; vazio até a pessoa pedir.
    token_agenda = models.CharField(max_length=40, blank=True, default='', db_index=True)
    # {tipo: false} desliga aquele tipo de notificação; o que não está aqui fica ligado.
    notificacoes_off = models.JSONField(default=dict, blank=True)
    lembretes_email = models.BooleanField(default=True, verbose_name=_('Receber lembretes de prazo por e-mail'))

    termos_aceitos_em = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_('Termos aceitos em'),
        help_text=_('Quando a pessoa aceitou os Termos de uso e a Política de privacidade.'),
    )

    objects = UserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    class Meta:
        """Meta options for the model."""

        verbose_name = 'Usuário'
        verbose_name_plural = 'Usuários'
