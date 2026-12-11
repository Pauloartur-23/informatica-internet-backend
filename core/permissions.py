"""
Regras de acesso: quem é professor ou aluno de cada turma.
"""

from rest_framework.exceptions import NotFound, PermissionDenied

from core.models import Matricula, Turma


def papel_na_turma(user, turma_id):
    if not user.is_authenticated:
        return None
    return Matricula.objects.filter(usuario=user, turma_id=turma_id).values_list('papel', flat=True).first()


def turma_do_membro(user, turma_id):
    """Busca a turma garantindo que o usuário participa dela (senão, 404 para não vazar existência)."""
    try:
        turma = Turma.objects.get(pk=turma_id)
    except (Turma.DoesNotExist, ValueError, TypeError):
        raise NotFound('Turma não encontrada.') from None
    papel = turma.papel_de(user)
    if papel is None:
        raise NotFound('Turma não encontrada.')
    return turma, papel


def exigir_professor(user, turma):
    if not turma.eh_professor(user):
        raise PermissionDenied('Só o professor da turma pode fazer isso.')
