import os
from datetime import timedelta
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

# ============================================================
# Carregamento das variáveis de ambiente
# ============================================================

load_dotenv()

# ============================================================
# Caminhos do projeto
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

# ============================================================
# Configurações básicas
# ============================================================

SECRET_KEY = os.getenv('SECRET_KEY', 'django-insecure')
DEBUG = os.getenv('DEBUG', 'True').lower() == 'true'
ALLOWED_HOSTS = ['*']

# ============================================================
# Frontend autorizado
# ============================================================

FRONTEND_URLS = [
    url.strip().rstrip('/')
    for url in os.getenv('FRONTEND_URLS', 'http://localhost:5173,http://127.0.0.1:5173').split(',')
    if url.strip()
]

CLOUDINARY_URL = os.getenv('CLOUDINARY_URL')
# Por padrão os arquivos enviados são guardados no banco de dados
# (uploader.storage.DatabaseStorage) e persistem entre deploys. Defina
# USE_CLOUDINARY=true (com CLOUDINARY_URL) para usar o Cloudinary.
USE_CLOUDINARY = bool(CLOUDINARY_URL) and os.getenv('USE_CLOUDINARY', 'False').lower() == 'true'
# Só vale com USE_CLOUDINARY: ative quando a conta Cloudinary permitir a
# entrega pública de arquivos raw/PDF/ZIP (Settings > Security >
# "Restricted media types").
CLOUDINARY_RAW_ENABLED = os.getenv('CLOUDINARY_RAW_ENABLED', 'False').lower() == 'true'

CORS_ALLOWED_ORIGINS = FRONTEND_URLS
CSRF_TRUSTED_ORIGINS = FRONTEND_URLS
CORS_ALLOW_CREDENTIALS = True

# ============================================================
# Aplicações instaladas
# ============================================================

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Terceiros
    'corsheaders',
    'django_extensions',
    'django_filters',
    'drf_spectacular',
    'rest_framework',
    # Aplicações do projeto
    'core',
    'uploader',
]

# ============================================================
# Middlewares
# ============================================================

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

# ============================================================
# URLs
# ============================================================

ROOT_URLCONF = 'app.urls'
WSGI_APPLICATION = 'app.wsgi.application'

# ============================================================
# Templates
# ============================================================

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

# ============================================================
# Banco de dados
# ============================================================

DATABASES = {
    'default': dj_database_url.config(
        default='sqlite:///db.sqlite3',
        conn_max_age=600,
        conn_health_checks=True,
    )
}

# ============================================================
# Validação de senhas
# ============================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# ============================================================
# Internacionalização
# ============================================================

LANGUAGE_CODE = 'pt-br'
TIME_ZONE = 'America/Sao_Paulo'
USE_I18N = True
USE_TZ = True

# ============================================================
# Arquivos estáticos
# ============================================================

STATIC_URL = '/static/'

# ============================================================
# Arquivos enviados pelos usuários
# ============================================================

MEDIA_ENDPOINT = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
FILE_UPLOAD_PERMISSIONS = 0o640

# URL pública do próprio backend, usada para montar URLs absolutas de
# arquivos servidos localmente (MEDIA_URL). Em produção, defina
# BACKEND_URL para o domínio real (ex: https://api.seudominio.com).
BACKEND_URL = os.getenv('BACKEND_URL', 'http://127.0.0.1:8000').rstrip('/')

# O frontend acessa os arquivos de mídia sempre por uma URL absoluta do
# backend — inclusive quando o Cloudinary está configurado, já que
# alguns tipos de arquivo (ver uploader.helpers.storage) continuam
# sendo servidos localmente.
MEDIA_URL = f'{BACKEND_URL}/media/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# ============================================================
# Cloudinary (opcional)
# ============================================================

STORAGES = {
    'default': {
        'BACKEND': 'uploader.storage.DatabaseStorage',
    },
    'staticfiles': {
        'BACKEND': (
            'django.contrib.staticfiles.storage.StaticFilesStorage'
            if DEBUG
            else 'whitenoise.storage.CompressedManifestStaticFilesStorage'
        ),
    },
}

if USE_CLOUDINARY:
    # Arquivos enviados armazenados no Cloudinary.

    INSTALLED_APPS += [
        'cloudinary',
        'cloudinary_storage',
    ]

    # django-cloudinary-storage usa MEDIA_URL como prefixo de pasta dos
    # objetos por padrão. Como MEDIA_URL agora é uma URL absoluta do
    # backend (para os arquivos servidos localmente), o prefixo do
    # Cloudinary precisa ser definido explicitamente, senão a URL
    # absoluta acaba embutida no public_id do arquivo.
    CLOUDINARY_STORAGE = {
        'PREFIX': 'media/',
    }

    STORAGES = {
        'default': {
            'BACKEND': 'cloudinary_storage.storage.MediaCloudinaryStorage',
        },
        'staticfiles': {
            'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
        },
    }

# ============================================================
# Modelo padrão de chave primária
# ============================================================

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ============================================================
# Modelo de usuário
# ============================================================

AUTH_USER_MODEL = 'core.User'

# ============================================================
# Django REST Framework
# ============================================================

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ('rest_framework_simplejwt.authentication.JWTAuthentication',),
    'DEFAULT_PERMISSION_CLASSES': ('rest_framework.permissions.AllowAny',),
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_PAGINATION_CLASS': 'app.pagination.CustomPagination',
    'PAGE_SIZE': 10,
    # Login com Google e troca de senha: poucas tentativas por IP.
    'DEFAULT_THROTTLE_RATES': {'acesso': os.getenv('THROTTLE_ACESSO', '20/hour')},
}

# ============================================================
# Entrar com o Google e e-mail de troca de senha
# ============================================================

# Client ID do Google Identity Services (o mesmo que vai no VITE_GOOGLE_CLIENT_ID do front).
GOOGLE_CLIENT_ID = os.getenv('GOOGLE_CLIENT_ID', '')

# Push do navegador (notificação com a Sala fechada). Gere o par com: python manage.py gerar_chaves_push
VAPID_PUBLIC_KEY = os.getenv('VAPID_PUBLIC_KEY', '')
VAPID_PRIVATE_KEY = os.getenv('VAPID_PRIVATE_KEY', '')
VAPID_CONTATO = os.getenv('VAPID_CONTATO', 'mailto:contato@sala.dev')

# Sem EMAIL_HOST, o e-mail aparece no terminal do servidor (bom para testar localmente).
EMAIL_HOST = os.getenv('EMAIL_HOST', '')
EMAIL_BACKEND = (
    'django.core.mail.backends.smtp.EmailBackend' if EMAIL_HOST else 'django.core.mail.backends.console.EmailBackend'
)
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'true').lower() == 'true'
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'Sala <nao-responda@sala.local>')
PASSWORD_RESET_TIMEOUT = 60 * 60 * 2

# ============================================================
# OpenAPI / Swagger
# ============================================================

SPECTACULAR_SETTINGS = {
    'TITLE': 'Sala de Aula API',
    'DESCRIPTION': 'Turmas, atividades, provas e entregas.',
    'VERSION': '1.0.0',
}

# ============================================================
# Simple JWT
# ============================================================

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=3),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=1),
    'AUTH_HEADER_TYPES': ('Bearer',),
}

# ============================================================
# Informações de configuração (debug)
# ============================================================

print('=' * 70)
print('CONFIGURAÇÃO DA APLICAÇÃO')
print('=' * 70)

print(f'DEBUG....................: {DEBUG if DEBUG else "NÃO DEFINIDO"}')
_chave_ok = SECRET_KEY and SECRET_KEY != 'django-insecure'
print(f'SECRET_KEY...............: {"definida" if _chave_ok else "INSEGURA (padrão)"}')

print()

print(f'DATABASE ENGINE.............: {DATABASES["default"]["ENGINE"]}')
print(f'DATABASE NAME...............: {DATABASES["default"]["NAME"]}')

print()

print(f'FRONTEND_URLS ({len(FRONTEND_URLS)}).......: {FRONTEND_URLS}')
print(f'CORS_ALLOWED_ORIGINS....: {CORS_ALLOWED_ORIGINS}')
print(f'CSRF_TRUSTED_ORIGINS....: {CSRF_TRUSTED_ORIGINS}')

print()

print(f'MEDIA_URL...............: {MEDIA_URL}')
print(f'MEDIA_ROOT..............: {MEDIA_ROOT}')

print()

print(f'ARMAZENAMENTO DE ARQUIVOS: {"Cloudinary" if USE_CLOUDINARY else "banco de dados"}')

if USE_CLOUDINARY:
    print(f'CLOUDINARY_CLOUD........: {CLOUDINARY_URL.rsplit("@", 1)[-1]}')

print('=' * 70)
