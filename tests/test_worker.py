import pytest

from banco import cifra, config
from banco.coleta import ErroColeta, SenhaInvalida
from banco.worker import executar_admin, executar_entrada, executar_lote, main, resumo_erro
from tests.memoria import Memoria


@pytest.fixture(autouse=True)
def chave(monkeypatch):
    monkeypatch.setenv("CHAVE_CIFRA", cifra.gerar_chave())


@pytest.fixture(autouse=True)
def sem_espera(monkeypatch):
    from banco import worker
    monkeypatch.setattr(worker, "ESPERAS_REPESCAGEM_S", (0, 0, 0))


def coletor_falso(resultado=None, erro=None, erro_depois_do_login=False):
    chamadas = []

    def coletor(usuario, senha, repo, usuario_id, modo, cfg, ao_progredir=None, ao_logar=None):
        chamadas.append((usuario, senha, usuario_id, modo))
        if erro and not erro_depois_do_login:
            raise erro
        if ao_logar:
            ao_logar()
        if erro:
            raise erro
        if ao_progredir:
            ao_progredir(1, 1, 2026, 9)
        repo.salvar_mes(usuario_id, {"ano": 2026, "mes": 9, "dias": [], "resumo": {"saldo_mes": 0}}, "<html/>")
        return resultado or [(2026, 9)]

    coletor.chamadas = chamadas
    return coletor


def cadastro(arm, nome="ana", senha="certa"):
    u = arm.criar_usuario(nome, cifra.cifrar(senha))
    return u, arm.criar_coleta(u.id, "entrada")


def test_cadastro_aceito_coleta_historico(monkeypatch):
    arm = Memoria()
    u, c = cadastro(arm)
    col = coletor_falso()
    executar_entrada(arm, c.id, config.carregar(), coletor=col)
    assert col.chamadas == [("ana", "certa", u.id, "historico")]
    assert arm.usuario(u.id).situacao == "ativo" and arm.usuario(u.id).historico_completo
    c = arm.coleta(c.id)
    assert (c.estado, c.progresso) == ("concluida", "mês 1 de 1")
    assert len(arm.meses(u.id)) == 1


def test_cadastro_com_senha_errada_apaga_usuario():
    arm = Memoria()
    u, c = cadastro(arm)
    executar_entrada(arm, c.id, config.carregar(), coletor=coletor_falso(erro=SenhaInvalida()))
    assert arm.usuario(u.id) is None
    assert arm.coleta(c.id).estado == "senha_invalida"


def test_troca_de_senha_usa_pendente_e_recentes():
    arm = Memoria()
    u, _ = cadastro(arm, senha="velha")
    arm.confirmar_senha(u.id, u.senha_cifrada)
    arm.definir_senha_pendente(u.id, cifra.cifrar("nova"))
    c = arm.criar_coleta(u.id, "entrada")
    col = coletor_falso()
    executar_entrada(arm, c.id, config.carregar(), coletor=col)
    assert col.chamadas[0][1:] == ("nova", u.id, "recentes")
    assert cifra.decifrar(arm.usuario(u.id).senha_cifrada) == "nova"


def test_troca_de_senha_recusada_mantem_a_antiga():
    arm = Memoria()
    u, _ = cadastro(arm, senha="velha")
    arm.confirmar_senha(u.id, u.senha_cifrada)
    arm.definir_senha_pendente(u.id, cifra.cifrar("errada"))
    c = arm.criar_coleta(u.id, "entrada")
    executar_entrada(arm, c.id, config.carregar(), coletor=coletor_falso(erro=SenhaInvalida()))
    u = arm.usuario(u.id)
    assert (u.situacao, u.senha_pendente) == ("ativo", None)
    assert cifra.decifrar(u.senha_cifrada) == "velha"


def test_erro_antes_do_login_no_cadastro_apaga_usuario_e_esconde_senha():
    arm = Memoria()
    u, c = cadastro(arm, senha="segredo123")
    executar_entrada(arm, c.id, config.carregar(),
                     coletor=coletor_falso(erro=RuntimeError("falhou com segredo123")))
    assert arm.usuario(u.id) is None
    c = arm.coleta(c.id)
    assert c.estado == "erro" and "segredo123" not in c.erro and "***" in c.erro


def test_erro_depois_do_login_no_cadastro_apaga_usuario():
    # Sem isso, o usuário ficaria ativo sem histórico, e o lote só coleta os dois últimos meses
    arm = Memoria()
    u, c = cadastro(arm)
    executar_entrada(arm, c.id, config.carregar(),
                     coletor=coletor_falso(erro=ErroColeta("mes", "sumiu"), erro_depois_do_login=True))
    assert arm.usuario(u.id) is None and arm.meses(u.id) == []
    assert arm.coleta(c.id).erro == "mes: sumiu"


def test_erro_depois_do_login_na_troca_de_senha_mantem_usuario_ativo():
    arm = Memoria()
    u, _ = cadastro(arm, senha="velha")
    arm.confirmar_senha(u.id, u.senha_cifrada)
    arm.definir_senha_pendente(u.id, cifra.cifrar("nova"))
    c = arm.criar_coleta(u.id, "entrada")
    executar_entrada(arm, c.id, config.carregar(),
                     coletor=coletor_falso(erro=ErroColeta("mes", "sumiu"), erro_depois_do_login=True))
    u = arm.usuario(u.id)
    assert u.situacao == "ativo" and cifra.decifrar(u.senha_cifrada) == "nova"
    assert arm.coleta(c.id).estado == "erro"


def test_lote_segue_depois_de_falhas():
    arm = Memoria()
    ids = {}
    for nome in ("ana", "bia", "caio"):
        u, _ = cadastro(arm, nome=nome, senha=nome)
        arm.confirmar_senha(u.id, u.senha_cifrada)
        arm.marcar_historico_completo(u.id)
        ids[nome] = u.id
    def coletor(usuario, senha, repo, usuario_id, modo, cfg, ao_progredir=None, ao_logar=None):
        assert modo == "recentes" and senha == usuario
        if usuario == "ana":
            raise SenhaInvalida()
        if usuario == "bia":
            raise TimeoutError("intranet lenta")
        return []
    executar_lote(arm, config.carregar(), coletor=coletor)
    assert arm.usuario(ids["ana"]).situacao == "senha_desatualizada"
    estados = {c.usuario_id: c.estado for c in arm.coletas.values() if c.tipo == "cron"}
    assert estados == {ids["ana"]: "senha_invalida", ids["bia"]: "erro", ids["caio"]: "concluida"}


def usuarios_ativos(arm, *nomes):
    ids = {}
    for nome in nomes:
        u, _ = cadastro(arm, nome=nome, senha=nome)
        arm.confirmar_senha(u.id, u.senha_cifrada)
        arm.marcar_historico_completo(u.id)
        ids[nome] = u.id
    return ids


def test_lote_tenta_de_novo_quem_falhou_depois_de_esperar():
    # Lote de 18/11/2026: ERR_SOCKET_NOT_CONNECTED e menu sem o link, ambos passageiros
    arm = Memoria()
    ids = usuarios_ativos(arm, "ana", "bia", "caio")
    chamadas, esperas = [], []

    def coletor(usuario, senha, repo, usuario_id, modo, cfg, ao_progredir=None, ao_logar=None):
        chamadas.append(usuario)
        if usuario == "caio":
            raise SenhaInvalida()
        if chamadas.count(usuario) == 1 and usuario == "ana":
            raise ErroColeta("frequencia", "não achei o link")
        return []

    executar_lote(arm, config.carregar(), coletor=coletor, dormir=esperas.append)
    # Senha recusada não é repetida; uma coleta por usuário, mesmo com a repescagem
    assert chamadas == ["ana", "bia", "caio", "ana"] and len(esperas) == 1
    estados = {c.usuario_id: c.estado for c in arm.coletas.values() if c.tipo == "cron"}
    assert estados == {ids["ana"]: "concluida", ids["bia"]: "concluida", ids["caio"]: "senha_invalida"}


def test_lote_sem_falhas_nao_espera():
    arm = Memoria()
    usuarios_ativos(arm, "ana")
    esperas = []
    executar_lote(arm, config.carregar(), coletor=coletor_falso(), dormir=esperas.append)
    assert esperas == []


def test_repescagem_que_falha_de_novo_guarda_o_ultimo_erro():
    arm = Memoria()
    ids = usuarios_ativos(arm, "ana")
    erros = iter([TimeoutError("primeira"), TimeoutError("segunda"), TimeoutError("terceira"),
                  TimeoutError("quarta")])

    def coletor(*a, **k):
        raise next(erros)

    executar_lote(arm, config.carregar(), coletor=coletor, dormir=lambda s: None)
    (c,) = [c for c in arm.coletas.values() if c.usuario_id == ids["ana"] and c.tipo == "cron"]
    assert c.estado == "erro" and "quarta" in c.erro


def test_repescagem_em_rodadas_com_espera_crescente(monkeypatch):
    # Lote de 05/12/2026: ERR_SOCKET_NOT_CONNECTED durou mais que os 60 s da repescagem
    from banco import worker
    monkeypatch.setattr(worker, "ESPERAS_REPESCAGEM_S", (60, 300, 600))
    arm = Memoria()
    ids = usuarios_ativos(arm, "ana", "bia")
    chamadas, esperas = [], []

    def coletor(usuario, *a, **k):
        chamadas.append(usuario)
        # bia falha na primeira volta e nas duas primeiras rodadas; ana não falha
        if usuario == "bia" and chamadas.count("bia") <= 3:
            raise RuntimeError("Page.goto: net::ERR_SOCKET_NOT_CONNECTED")
        return []

    executar_lote(arm, config.carregar(), coletor=coletor, dormir=esperas.append)
    assert esperas == [60, 300, 600]
    assert chamadas == ["ana", "bia", "bia", "bia", "bia"]
    estados = {c.usuario_id: c.estado for c in arm.coletas.values() if c.tipo == "cron"}
    assert estados == {ids["ana"]: "concluida", ids["bia"]: "concluida"}


def test_repescagem_fecha_a_conexao_antes_de_cada_espera():
    # Lote de 07/12/2026: o Neon derrubou a conexão durante os 10 min e o worker caiu ao acordar
    arm = Memoria()
    usuarios_ativos(arm, "ana")
    fechadas_ao_dormir = []

    def coletor(*a, **k):
        raise RuntimeError("Page.goto: net::ERR_SOCKET_NOT_CONNECTED")

    executar_lote(arm, config.carregar(), coletor=coletor,
                  dormir=lambda s: fechadas_ao_dormir.append(arm.fechamentos))
    assert fechadas_ao_dormir == [1, 2, 3]


def test_repescagem_nao_comeca_rodada_que_passaria_do_limite(monkeypatch):
    from banco import worker
    monkeypatch.setattr(worker, "ESPERAS_REPESCAGEM_S", (60, 300, 600))
    arm = Memoria()
    usuarios_ativos(arm, "ana")
    esperas = []
    agora = [0]

    def dormir(s):
        esperas.append(s)
        agora[0] += s

    def coletor(*a, **k):
        # Cada tentativa leva 20 minutos: depois da primeira rodada não cabe outra espera
        agora[0] += 20 * 60
        raise TimeoutError("lenta")

    executar_lote(arm, config.carregar(), coletor=coletor, dormir=dormir, relogio=lambda: agora[0])
    assert esperas == [60]


def test_repescagem_pula_conta_bloqueada_e_respeita_o_limite_de_tempo():
    from banco import worker
    arm = Memoria()
    ids = usuarios_ativos(arm, "ana", "bia")
    chamadas = []

    def coletor(usuario, *a, **k):
        chamadas.append(usuario)
        if usuario == "ana":
            arm.definir_situacao(ids["ana"], "bloqueado")
        raise TimeoutError("lenta")

    executar_lote(arm, config.carregar(), coletor=coletor, dormir=lambda s: None)
    assert chamadas == ["ana", "bia"] + ["bia"] * len(worker.ESPERAS_REPESCAGEM_S)
    chamadas.clear()
    arm.definir_situacao(ids["ana"], "ativo")
    tempos = iter([0, worker.LIMITE_REPESCAGEM_S + 1])
    executar_lote(arm, config.carregar(), coletor=coletor, dormir=lambda s: None,
                  relogio=lambda: next(tempos))
    assert chamadas == ["ana", "bia"]


def test_lote_termina_historico_de_entrada_que_morreu_depois_do_login():
    arm = Memoria()
    u, c = cadastro(arm)
    # O login confirmou a senha e a Sandbox morreu no meio do histórico
    arm.confirmar_senha(u.id, u.senha_cifrada)
    arm.atualizar_coleta(c.id, "erro", erro="a coleta parou de responder")
    assert not arm.usuario(u.id).historico_completo
    col = coletor_falso()
    executar_lote(arm, config.carregar(), coletor=col)
    assert col.chamadas == [("ana", "certa", u.id, "historico")]
    assert arm.usuario(u.id).historico_completo
    executar_lote(arm, config.carregar(), coletor=col)
    assert col.chamadas[1][3] == "recentes"


def test_lote_com_erro_nao_marca_historico_completo():
    arm = Memoria()
    u, _ = cadastro(arm)
    arm.confirmar_senha(u.id, u.senha_cifrada)
    executar_lote(arm, config.carregar(), coletor=coletor_falso(erro=TimeoutError("lenta")))
    assert not arm.usuario(u.id).historico_completo


def test_troca_de_senha_nao_marca_historico_completo():
    arm = Memoria()
    u, _ = cadastro(arm, senha="velha")
    arm.confirmar_senha(u.id, u.senha_cifrada)
    arm.definir_senha_pendente(u.id, cifra.cifrar("nova"))
    c = arm.criar_coleta(u.id, "entrada")
    executar_entrada(arm, c.id, config.carregar(), coletor=coletor_falso())
    assert not arm.usuario(u.id).historico_completo


def test_login_atrasado_nao_confirma_senha_de_entrada_mais_nova():
    arm = Memoria()
    u, _ = cadastro(arm, senha="velha")
    arm.confirmar_senha(u.id, u.senha_cifrada)
    arm.definir_senha_pendente(u.id, cifra.cifrar("nova"))
    c = arm.criar_coleta(u.id, "entrada")
    mais_nova = cifra.cifrar("chute")

    def coletor(usuario, senha, repo, usuario_id, modo, cfg, ao_progredir=None, ao_logar=None):
        # Enquanto este worker demorava a logar, outra entrada pôs outra senha pendente
        arm.definir_senha_pendente(usuario_id, mais_nova)
        ao_logar()
        return []
    executar_entrada(arm, c.id, config.carregar(), coletor=coletor)
    u = arm.usuario(u.id)
    assert cifra.decifrar(u.senha_cifrada) == "nova" and u.senha_pendente == mais_nova


def test_cadastro_ativado_por_outra_entrada_nao_e_apagado():
    arm = Memoria()
    u, c = cadastro(arm, senha="certa")
    arm.definir_senha_pendente(u.id, cifra.cifrar("chute"))

    def coletor(usuario, senha, repo, usuario_id, modo, cfg, ao_progredir=None, ao_logar=None):
        # A entrada anterior, com a senha certa, fez login enquanto esta conferia o chute
        arm.confirmar_senha(usuario_id, arm.usuario(usuario_id).senha_cifrada)
        raise SenhaInvalida()
    executar_entrada(arm, c.id, config.carregar(), coletor=coletor)
    u = arm.usuario(u.id)
    assert u is not None and u.situacao == "ativo" and u.senha_pendente is None
    assert cifra.decifrar(u.senha_cifrada) == "certa"


def test_lote_em_partes_divide_pelo_id():
    arm = Memoria()
    for i in range(7):
        u, _ = cadastro(arm, nome=f"u{i}", senha="s")
        arm.confirmar_senha(u.id, u.senha_cifrada)
        arm.marcar_historico_completo(u.id)
    vistos = []
    for parte in range(3):
        col = coletor_falso()
        executar_lote(arm, config.carregar(), coletor=col, parte=parte, partes=3)
        ids = [c[2] for c in col.chamadas]
        assert all(i % 3 == parte for i in ids)
        vistos += ids
    assert sorted(vistos) == [u.id for u in arm.usuarios_ativos()]


@pytest.mark.parametrize("parte", ["3/3", "x", "-1/2", "0/0"])
def test_main_recusa_parte_invalida(parte):
    with pytest.raises(SystemExit) as e:
        main(["--todos", "--parte", parte])
    assert e.value.code == 2


def test_resumo_erro_limita_tamanho():
    assert len(resumo_erro(RuntimeError("x" * 1000), None)) == 300


def test_main_sem_chave_encerra_antes_de_coletar(monkeypatch):
    monkeypatch.delenv("CHAVE_CIFRA")
    assert main(["--todos"]) == 2


def usuario_ativo(arm, nome="ana", senha="certa", historico=True):
    u = arm.criar_usuario(nome, cifra.cifrar(senha))
    arm.confirmar_senha(u.id, u.senha_cifrada)
    if historico:
        arm.marcar_historico_completo(u.id)
    return arm.usuario(u.id)


@pytest.mark.parametrize("modo", ["recentes", "historico"])
def test_recoleta_do_admin_usa_a_senha_guardada_e_o_modo_pedido(modo):
    arm = Memoria()
    u = usuario_ativo(arm, historico=False)
    c = arm.criar_coleta(u.id, "admin")
    col = coletor_falso()
    executar_admin(arm, c.id, modo, config.carregar(), coletor=col)
    assert col.chamadas == [("ana", "certa", u.id, modo)]
    c = arm.coleta(c.id)
    assert (c.estado, c.progresso) == ("concluida", "mês 1 de 1")
    # Só o histórico inteiro completa o histórico
    assert arm.usuario(u.id).historico_completo is (modo == "historico")


def test_recoleta_do_admin_com_senha_recusada_marca_senha_desatualizada():
    arm = Memoria()
    u = usuario_ativo(arm)
    c = arm.criar_coleta(u.id, "admin")
    executar_admin(arm, c.id, "recentes", config.carregar(), coletor=coletor_falso(erro=SenhaInvalida()))
    assert arm.usuario(u.id).situacao == "senha_desatualizada"
    c = arm.coleta(c.id)
    assert (c.estado, c.erro) == ("erro", "a intranet recusou a senha guardada")


def test_recoleta_do_admin_que_da_certo_reativa_senha_desatualizada():
    arm = Memoria()
    u = usuario_ativo(arm)
    arm.definir_situacao(u.id, "senha_desatualizada")
    c = arm.criar_coleta(u.id, "admin")
    executar_admin(arm, c.id, "recentes", config.carregar(), coletor=coletor_falso())
    assert arm.usuario(u.id).situacao == "ativo"


def test_recoleta_do_admin_com_erro_esconde_a_senha():
    arm = Memoria()
    u = usuario_ativo(arm)
    c = arm.criar_coleta(u.id, "admin")
    executar_admin(arm, c.id, "recentes", config.carregar(),
                   coletor=coletor_falso(erro=ErroColeta("mes", "falhou com certa")))
    c = arm.coleta(c.id)
    assert c.estado == "erro" and "certa" not in c.erro and "***" in c.erro
    assert arm.usuario(u.id).situacao == "ativo"


def test_recoleta_do_admin_de_usuario_apagado_encerra_com_erro():
    arm = Memoria()
    u = usuario_ativo(arm)
    c = arm.criar_coleta(u.id, "admin")
    arm.apagar_usuario(u.id)
    col = coletor_falso()
    executar_admin(arm, c.id, "recentes", config.carregar(), coletor=col)
    assert col.chamadas == []
    assert (arm.coleta(c.id).estado, arm.coleta(c.id).erro) == ("erro", "usuário não encontrado")


def test_recoleta_do_admin_de_conta_bloqueada_depois_do_disparo_nao_coleta():
    arm = Memoria()
    u = usuario_ativo(arm)
    c = arm.criar_coleta(u.id, "admin")
    arm.definir_situacao(u.id, "bloqueado")
    col = coletor_falso()
    executar_admin(arm, c.id, "recentes", config.carregar(), coletor=col)
    assert col.chamadas == [] and arm.meses(u.id) == []
    assert (arm.coleta(c.id).estado, arm.coleta(c.id).erro) == ("erro", "conta bloqueada")
    assert arm.usuario(u.id).situacao == "bloqueado"


def test_recoleta_do_admin_de_coleta_inexistente_nao_quebra():
    executar_admin(Memoria(), "00000000-0000-0000-0000-000000000000", "recentes", config.carregar(),
                   coletor=coletor_falso())


@pytest.mark.parametrize("argv", [["--admin", "x"], ["--admin", "x", "--modo", "tudo"], ["--todos", "--modo", "recentes"]])
def test_main_recusa_admin_sem_modo_valido(argv):
    with pytest.raises(SystemExit) as e:
        main(argv)
    assert e.value.code == 2


def test_cadastro_ponta_a_ponta_com_intranet_simulada(monkeypatch, tmp_path):
    pytest.importorskip("playwright")
    from datetime import datetime
    from banco import coleta, tempo
    from tests.intranet_simulada import iniciar
    srv = iniciar()
    base = f"http://127.0.0.1:{srv.server_port}"
    monkeypatch.setenv("INTRANET_LOGIN_URL", base + "/")
    monkeypatch.setenv("INTRANET_FREQUENCIA_URL", base + "/frequencia")
    monkeypatch.setattr(tempo, "agora", lambda: datetime(2026, 9, 30, 12, 0, tzinfo=tempo.FUSO))
    monkeypatch.setattr(coleta, "ESPERA_LOGIN_MS", 1500)
    monkeypatch.setattr(coleta, "ESPERA_MES_MS", 1500)
    try:
        arm = Memoria()
        u, c = cadastro(arm, nome="fulano", senha="segredo")
        executar_entrada(arm, c.id, config.carregar())
        assert arm.coleta(c.id).estado == "concluida"
        assert len(arm.meses(u.id)) == 5  # 2025: ago, set, nov; 2026: ago, set
        errado, c2 = cadastro(arm, nome="beltrano", senha="segredo")
        executar_entrada(arm, c2.id, config.carregar())
        assert arm.coleta(c2.id).estado == "senha_invalida" and arm.usuario(errado.id) is None
    finally:
        srv.shutdown()
