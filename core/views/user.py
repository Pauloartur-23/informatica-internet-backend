from drf_spectacular.utils import extend_schema
from rest_framework.decorators import action
from rest_framework.generics import CreateAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from core.models import User
from core.serializers import UserRegistrationSerializer, UserSerializer


class UserViewSet(GenericViewSet):
    """Só os dados do próprio usuário. Ninguém lista ou altera outras contas pela API."""

    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return User.objects.filter(pk=self.request.user.pk)

    @extend_schema(methods=['GET'], summary='Dados do usuário logado', responses={200: UserSerializer})
    @extend_schema(
        methods=['PATCH'], summary='Atualizar meu nome', request=UserSerializer, responses={200: UserSerializer}
    )
    @action(detail=False, methods=['get', 'patch'])
    def me(self, request):
        if request.method == 'PATCH':
            serializer = UserSerializer(request.user, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data)
        return Response(UserSerializer(request.user).data)


@extend_schema(
    summary='Criar conta',
    description='Cria um novo usuário. Não requer autenticação.',
    request=UserRegistrationSerializer,
    responses={201: UserRegistrationSerializer, 400: None},
)
class UserRegistrationView(CreateAPIView):
    queryset = User.objects.all()
    serializer_class = UserRegistrationSerializer
    permission_classes = [AllowAny]
