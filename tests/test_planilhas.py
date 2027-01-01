import pytest
from openpyxl import load_workbook

from ceep_horario.database import Database
from ceep_horario.planilhas import (
    ErroPlanilha,
    gerar_modelo_professores,
    gerar_modelo_turmas,
    importar_planilha,
)


def _preencher(gerar, db, path, aba, linhas):
    gerar(db, path)
    wb = load_workbook(path)
    for linha in linhas:
        wb[aba].append(linha)
    wb.save(path)


def _retrato(db):
    return (db.list_professores(), db.list_turmas(), db.list_disciplinas(), db.list_horario())


def test_professores_e_turmas_por_planilha(tmp_path):
    db = Database(tmp_path / "p.db")
    profs, turmas = tmp_path / "p.xlsx", tmp_path / "t.xlsx"
    _preencher(gerar_modelo_professores, db, profs, "Professores", [
        ["Maria de Souza", "Maria", 20, 5, "X", "x", "X", "X", None, "X", None],
        ["João Lima", None, 12],
    ])
    resumo, copia = importar_planilha(db, profs)
    assert "Professores novos: 2" in resumo and copia is None  # nada a perder ainda
    maria = next(p for p in db.list_professores() if p.apelido == "Maria")
    assert (maria.carga_horaria, maria.ranking, maria.dias_trabalho) == (20, 5, [0, 1, 3])
    assert len(maria.turnos_trabalho) == 2

    gerar_modelo_turmas(db, turmas)
    wb = load_workbook(turmas)
    ws = wb["Turmas"]
    cabecalho = [c.value for c in ws[1]]
    livre = cabecalho.index(None) + 1
    ws.cell(1, livre, "Gestão de Pessoas")
    for linha, (nome, turno) in enumerate([("1º ADM", "Matutino"), ("2º ADM", "Vespertino")], start=2):
        ws.cell(linha, 1, nome)
        ws.cell(linha, 2, turno)
        ws.cell(linha, cabecalho.index("Matemática") + 1, 4)
        ws.cell(linha, livre, 2)
    wb.save(turmas)
    resumo, _ = importar_planilha(db, turmas)
    assert "Turmas novas: 2" in resumo and "Disciplinas novas: 4" in resumo
    assert all(d.professor_id is None for d in db.list_disciplinas())

    # Importar de novo atualiza em vez de duplicar.
    importar_planilha(db, profs)
    importar_planilha(db, turmas)
    assert (len(db.list_professores()), len(db.list_turmas()), len(db.list_disciplinas())) == (2, 2, 4)


@pytest.mark.parametrize(
    "gerar,aba,linha",
    [
        (gerar_modelo_professores, "Professores", ["Ana", None, "muitas"]),
        (gerar_modelo_professores, "Professores", ["Ana", None, 10, None, "talvez"]),
        (gerar_modelo_turmas, "Turmas", ["1º A", "Matutino", "muitas"]),
    ],
)
def test_planilha_com_erro_nao_altera_nada(tmp_path, gerar, aba, linha):
    db = Database(tmp_path / "e.db")
    db.load_sample_ceep_data()
    antes = _retrato(db)
    arquivo = tmp_path / "e.xlsx"
    valida = ["Professor Novo", None, 10] if aba == "Professores" else ["9º Z", "Matutino", 2]
    _preencher(gerar, db, arquivo, aba, [valida, linha])

    with pytest.raises(ErroPlanilha, match="Linha 3"):
        importar_planilha(db, arquivo)
    assert _retrato(db) == antes


def test_copia_de_seguranca_recupera_apos_novo_projeto(tmp_path):
    db = Database(tmp_path / "c.db")
    assert db.salvar_copia_seguranca("vazio") is None
    db.load_sample_ceep_data()
    antes = _retrato(db)

    copia = db.salvar_copia_seguranca("antes_de_novo_projeto")
    db.reset_project()
    db.import_backup_json(copia)

    assert _retrato(db) == antes


def test_copias_vao_para_a_pasta_do_programa(tmp_path, monkeypatch):
    from ceep_horario import database

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "perfil"))
    monkeypatch.setattr(database, "pasta_do_programa", lambda: tmp_path / "programa")
    db = database.Database()
    db.load_sample_ceep_data()

    copia = db.salvar_copia_seguranca("antes_de_novo_projeto")

    assert copia.parent == tmp_path / "programa" / "Copias de Seguranca"
    assert db.listar_copias() == [copia]


def test_importa_planilha_de_respostas_do_formulario_google(tmp_path) -> None:
    from openpyxl import Workbook

    from ceep_horario import formulario as f
    from ceep_horario.database import Database
    from ceep_horario.planilhas import eh_modelo, importar_planilha

    db = Database(tmp_path / "d.db")
    turno = db.list_turnos(only_active=True)[0]
    wb = Workbook()
    ws = wb.active
    ws.title = "Respostas ao formulário 1"
    ws.append(["Carimbo de data/hora", *f.PERGUNTAS])
    ws.append(["1", "Maria de Souza", "Maria", 10, turno.nome, "Segunda-feira", ""])
    # Respondeu de novo: vale esta.
    ws.append(["2", "Maria de Souza", "Mari", 12, turno.nome, "Segunda-feira, Terça-feira", "Terça-feira"])
    caminho = tmp_path / "respostas.xlsx"
    wb.save(caminho)

    assert eh_modelo(caminho)
    importar_planilha(db, caminho)

    (prof,) = db.list_professores()
    assert (prof.apelido, prof.carga_horaria, prof.dias_trabalho) == ("Mari", 12, [0, 1])
    assert prof.turnos_trabalho == [turno.id]
    assert [d for d, a in prof.preferencias[turno.id].items() if a] == [1]

    roteiro = tmp_path / "r.txt"
    roteiro.write_text(f.roteiro_formulario(db), encoding="utf-8")
    texto = roteiro.read_text(encoding="utf-8")
    assert all(p in texto for p in f.PERGUNTAS) and turno.nome in texto
