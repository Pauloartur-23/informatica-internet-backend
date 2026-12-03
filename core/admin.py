"""
Django admin customization.
"""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.translation import gettext_lazy as _

from core import models


class UserAdmin(BaseUserAdmin):
    """Define the admin pages for users."""

    ordering = ('id',)
    list_display = ('email', 'name')
    search_fields = ('email', 'name', 'groups__name')
    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        (_('Personal Info'), {'fields': ('name',)}),
        (
            _('Permissions'),
            {
                'fields': (
                    'is_active',
                    'is_staff',
                    'is_superuser',
                )
            },
        ),
        (_('Important dates'), {'fields': ('last_login',)}),
        (_('Groups'), {'fields': ('groups',)}),
        (_('User Permissions'), {'fields': ('user_permissions',)}),
    )
    readonly_fields = ['last_login']
    add_fieldsets = (
        (
            None,
            {
                'classes': ('wide',),
                'fields': (
                    'email',
                    'password1',
                    'password2',
                    'name',
                    'is_active',
                    'is_staff',
                    'is_superuser',
                ),
            },
        ),
    )


class MatriculaInline(admin.TabularInline):
    model = models.Matricula
    extra = 0
    autocomplete_fields = ['usuario']


class BlocoInline(admin.TabularInline):
    model = models.Bloco
    extra = 0
    fields = ('tipo', 'ordem', 'dados')


@admin.register(models.Turma)
class TurmaAdmin(admin.ModelAdmin):
    list_display = ('nome', 'codigo', 'dono', 'arquivada', 'criado_em')
    list_filter = ('arquivada',)
    search_fields = ('nome', 'codigo', 'dono__email')
    readonly_fields = ('codigo',)
    inlines = [MatriculaInline]


@admin.register(models.Aviso)
class AvisoAdmin(admin.ModelAdmin):
    list_display = ('turma', 'autor', 'fixado', 'criado_em')
    search_fields = ('texto',)


@admin.register(models.Atividade)
class AtividadeAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'turma', 'tipo', 'autor', 'status', 'prazo', 'fixada', 'atualizado_em')
    list_filter = ('tipo', 'status', 'fixada')
    search_fields = ('titulo', 'descricao', 'turma__nome')
    date_hierarchy = 'criado_em'
    inlines = [BlocoInline]


@admin.register(models.Bloco)
class BlocoAdmin(admin.ModelAdmin):
    list_display = ('atividade', 'tipo', 'ordem')
    list_filter = ('tipo',)
    search_fields = ('atividade__titulo',)


@admin.register(models.Entrega)
class EntregaAdmin(admin.ModelAdmin):
    list_display = ('atividade', 'aluno', 'tentativa', 'status', 'nota', 'enviada_em')
    list_filter = ('status',)
    search_fields = ('atividade__titulo', 'aluno__email')


@admin.register(models.Arquivo)
class ArquivoAdmin(admin.ModelAdmin):
    list_display = ('nome', 'atividade', 'entrega', 'tipo_arquivo', 'tamanho', 'criado_em')
    search_fields = ('nome',)
    list_filter = ('tipo_arquivo',)


admin.site.register(models.User, UserAdmin)
