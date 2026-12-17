from .token import (
    CustomTokenObtainPairView,
    CustomTokenRefreshView,
    CustomTokenVerifyView,
)
from .user import UserRegistrationView, UserViewSet
from .turma import AvisoViewSet, TurmaViewSet
from .atividade import AtividadeViewSet, EntregaViewSet
from .arquivo import ArquivoViewSet
from .comentario import ComentarioViewSet
from .busca import BuscaView
from .acesso import EsqueciSenhaView, GoogleLoginView, RedefinirSenhaView
from .banco import BancoViewSet, BoletimView, QuestaoViewSet
from .trilha import LeituraViewSet, TrilhaViewSet, VerificarCertificadoView
from .aovivo import AoVivoViewSet
from .notificacao import AgendaIcsView, NotificacaoViewSet
from .comunicacao import ChamadaViewSet, ConversaViewSet, convidar_por_email
