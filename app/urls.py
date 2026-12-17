from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)
from rest_framework.routers import DefaultRouter

from core.views import (
    ArquivoViewSet,
    ComentarioViewSet,
    BancoViewSet,
    BoletimView,
    QuestaoViewSet,
    AtividadeViewSet,
    AvisoViewSet,
    BuscaView,
    CustomTokenObtainPairView,
    CustomTokenRefreshView,
    CustomTokenVerifyView,
    EntregaViewSet,
    EsqueciSenhaView,
    GoogleLoginView,
    RedefinirSenhaView,
    TurmaViewSet,
    UserRegistrationView,
    UserViewSet,
    TrilhaViewSet,
    LeituraViewSet,
    VerificarCertificadoView,
    AoVivoViewSet,
    NotificacaoViewSet,
    AgendaIcsView,
    ChamadaViewSet,
    ConversaViewSet,
)
from uploader.router import router as uploader_router
from uploader.views import serve_stored_file

router = DefaultRouter()

router.register(r'usuarios', UserViewSet, basename='usuarios')
router.register(r'turmas', TurmaViewSet, basename='turmas')
router.register(r'avisos', AvisoViewSet, basename='avisos')
router.register(r'atividades', AtividadeViewSet, basename='atividades')
router.register(r'entregas', EntregaViewSet, basename='entregas')
router.register(r'arquivos', ArquivoViewSet, basename='arquivos')
router.register(r'comentarios', ComentarioViewSet, basename='comentarios')
router.register(r'bancos', BancoViewSet, basename='bancos')
router.register(r'questoes', QuestaoViewSet, basename='questoes')
router.register(r'trilhas', TrilhaViewSet, basename='trilhas')
router.register(r'leituras', LeituraViewSet, basename='leituras')
router.register(r'aovivo', AoVivoViewSet, basename='aovivo')
router.register(r'notificacoes', NotificacaoViewSet, basename='notificacoes')
router.register(r'conversas', ConversaViewSet, basename='conversas')
router.register(r'chamadas', ChamadaViewSet, basename='chamadas')

urlpatterns = [
    path('admin/', admin.site.urls),
    # OpenAPI 3
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path(
        'api/doc/',
        SpectacularSwaggerView.as_view(url_name='schema'),
        name='swagger-ui',
    ),
    path(
        'api/redoc/',
        SpectacularRedocView.as_view(url_name='schema'),
        name='redoc',
    ),
    # Autenticação JWT
    path('api/token/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', CustomTokenRefreshView.as_view(), name='token_refresh'),
    path('api/token/verify/', CustomTokenVerifyView.as_view(), name='token_verify'),
    # Registro de usuários
    path('api/registro/', UserRegistrationView.as_view(), name='user_registration'),
    # Busca
    path('api/acesso/google/', GoogleLoginView.as_view(), name='acesso_google'),
    path('api/acesso/esqueci-senha/', EsqueciSenhaView.as_view(), name='esqueci_senha'),
    path('api/acesso/redefinir-senha/', RedefinirSenhaView.as_view(), name='redefinir_senha'),
    path('api/busca/', BuscaView.as_view(), name='busca'),
    path('api/boletim/', BoletimView.as_view(), name='boletim'),
    path('api/agenda/<str:token>.ics', AgendaIcsView.as_view(), name='agenda_ics'),
    path('api/certificados/<str:codigo>/', VerificarCertificadoView.as_view(), name='verificar_certificado'),
    # API
    path('api/', include(router.urls)),
    path('api/media/', include(uploader_router.urls)),
    # Arquivos enviados, guardados no banco de dados
    path('media/<path:path>', serve_stored_file, name='media'),
]
