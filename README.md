# Sala de Aula · backend

API em Django + Django REST Framework de uma sala de aula virtual. Qualquer pessoa cria uma conta e uma turma; quem cria é o professor, e os alunos entram com o código da turma.

## Rodando localmente

```sh
cp .env.example .env
pdm install
pdm run migrate
pdm run dev
```

Documentação interativa: `http://127.0.0.1:8000/api/doc/`. Testes: `pdm run test`.

## Conceitos

- **Turma**: nome, matéria, capa e um código no formato `ABC-123`. Quem cria vira professor.
- **Matrícula**: liga um usuário a uma turma como `professor` ou `aluno`.
- **Aviso**: publicação no mural da turma (só professores publicam).
- **Atividade**: `material`, `tarefa` ou `prova`, montada com blocos (texto, código, vídeo, questão...).
- **Entrega**: o que o aluno respondeu ou entregou. Em provas, cada tentativa é uma entrega.

## Regras de acesso

- Só quem participa da turma vê a turma e as atividades dela.
- Só professores da turma criam, editam e apagam atividades, publicam avisos e corrigem entregas.
- Alunos não veem rascunhos nem atividades programadas para o futuro.
- O gabarito das questões (`correta`, `respostaVf`, `codigoEsperado`, `explicacao`) nunca é enviado a alunos.
  Na prova, as questões só aparecem depois que o aluno clica em começar, e o gabarito só depois que o resultado é liberado.
- Cada usuário só vê e altera os próprios dados em `/api/usuarios/me/`.

## Principais rotas

| Rota | O que faz |
|---|---|
| `POST /api/registro/` | Criar conta |
| `POST /api/token/` | Login (JWT) |
| `GET/POST /api/turmas/` | Minhas turmas / criar turma |
| `POST /api/turmas/entrar/` | Entrar com `{"codigo": "ABC-123"}` |
| `GET /api/turmas/{id}/pessoas/` | Professores e alunos |
| `POST /api/turmas/{id}/pessoas/{usuario}/` | Professor remove ou muda o papel (`{"acao": "remover"}`) |
| `POST /api/turmas/{id}/novo-codigo/` | Gera outro código |
| `GET/POST /api/turmas/{id}/avisos/` | Mural |
| `GET/POST /api/atividades/?turma={id}` | Atividades da turma |
| `POST /api/atividades/{id}/iniciar/` | Aluno começa a tarefa ou a prova |
| `PATCH /api/entregas/{id}/` | Salvar respostas (autosave) |
| `POST /api/entregas/{id}/enviar/` | Enviar; objetivas são corrigidas na hora |
| `GET /api/atividades/{id}/minhas-entregas/` | Aluno vê as próprias tentativas |
| `GET /api/atividades/{id}/entregas/` | Professor vê todas as entregas |
| `POST /api/entregas/{id}/corrigir/` | Professor dá nota e comentário |
| `POST /api/atividades/{id}/liberar-resultado/` | Professor libera o resultado da prova |
| `GET /api/busca/?q=` | Busca nas minhas turmas |

## Configurações da prova

`tempo_limite` (minutos), `prazo`, `tentativas`, `embaralhar` e `mostrar_resultado` (`imediato`, `apos_prazo` ou `manual`).
Quando o tempo acaba, a próxima ação do aluno envia automaticamente o que já estava salvo.
