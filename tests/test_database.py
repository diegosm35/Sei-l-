"""Testes da camada de persistência SQLite, migrações v1->v2, sincronização de turnos e backup."""

from __future__ import annotations

from pathlib import Path
import sqlite3

from ceep_horario.constants import gerar_horarios_turno
import pytest

from ceep_horario.solver.engine import GeradorHorario
from ceep_horario.database import Database
from ceep_horario.models import Escola, Professor, Turma, TurmaDisciplina, Turno


def test_01_turnos_individualizados_ranking_e_backup(tmp_path: Path) -> None:
    db = Database(tmp_path / "escola.db")
    db.save_escola(Escola(nome="CEEP Teste Estadual", ano_letivo="2026", cidade="Curitiba - PR"))

    t_id = db.save_turno(
        Turno(
            id=None,
            nome="Integral Técnico",
            ativo=True,
            dias_semana=[0, 1, 2, 3, 4, 5],
            aulas_por_dia=6,
            aulas_por_dia_mapa={5: 3},
            horarios=gerar_horarios_turno(6, "07:30", 50, 3, 20),
            intervalo_apos_aula=3,
            duracao_intervalo=20,
        )
    )
    turno = db.get_turno(t_id)
    assert turno is not None
    assert len(turno.dias_semana) == 6
    assert turno.aulas_no_dia(0) == 6
    assert turno.aulas_no_dia(5) == 3
    assert turno.total_aulas_semana() == 33

    p_id = db.save_professor(
        Professor(
            id=None,
            nome="Prof. Teste Prioritário",
            apelido="Teste",
            carga_horaria=12,
            ranking=3,
            dias_trabalho=[0, 1, 5],
            turnos_trabalho=[t_id],
            disponibilidade={t_id: {0: [1, 2, 3, 4], 1: [1, 2, 3, 4], 5: [1, 2, 3]}},
            preferencias={t_id: {0: [1, 2]}},
        )
    )
    tm_id = db.save_turma(Turma(id=None, nome="1º Técnico", turno_id=t_id))
    db.save_disciplina(TurmaDisciplina(id=None, turma_id=tm_id, nome="Algoritmos", aulas_semanais=4, professor_id=p_id))

    backup_file = tmp_path / "backup.json"
    db.export_backup_json(backup_file)
    assert backup_file.exists()

    db2 = Database(tmp_path / "restaurado.db")
    db2.import_backup_json(backup_file)

    assert db2.get_escola().nome == "CEEP Teste Estadual"
    p2 = db2.get_professor(p_id)
    assert p2 is not None
    assert p2.ranking == 3
    assert p2.preferencias == {t_id: {0: [1, 2]}}


def test_02_migracao_automatica_banco_legado_v1(tmp_path: Path) -> None:
    """Garante que um banco SQLite criado pela v1.0 (sem ranking e preferencias_json) migra sem erros."""
    legacy_db = tmp_path / "legado_v1.db"
    conn = sqlite3.connect(str(legacy_db))
    conn.executescript(
        """
        CREATE TABLE escola (id INTEGER PRIMARY KEY CHECK (id = 1), nome TEXT NOT NULL, ano_letivo TEXT DEFAULT '2026', cidade TEXT DEFAULT '');
        INSERT INTO escola VALUES (1, 'CEEP Antigo', '2026', '');
        CREATE TABLE turnos (
            id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL UNIQUE, ativo INTEGER NOT NULL DEFAULT 1,
            dias_semana_json TEXT NOT NULL DEFAULT '[0,1,2,3,4]', aulas_por_dia INTEGER NOT NULL DEFAULT 5,
            aulas_por_dia_mapa_json TEXT NOT NULL DEFAULT '{}', horarios_json TEXT NOT NULL DEFAULT '[]',
            intervalo_apos_aula INTEGER NOT NULL DEFAULT 3, duracao_intervalo INTEGER NOT NULL DEFAULT 20, ordem INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO turnos (nome, ativo, dias_semana_json, aulas_por_dia) VALUES ('Matutino', 1, '[0,1,2,3,4]', 5);
        CREATE TABLE professores (
            id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, apelido TEXT NOT NULL DEFAULT '',
            carga_horaria INTEGER NOT NULL DEFAULT 20, cor TEXT NOT NULL DEFAULT '#2563EB',
            dias_trabalho_json TEXT NOT NULL DEFAULT '[0,1,2,3,4]',
            turnos_trabalho_json TEXT NOT NULL DEFAULT '[1]',
            disponibilidade_json TEXT NOT NULL DEFAULT '{}'
        );
        INSERT INTO professores (nome, carga_horaria) VALUES ('Prof. Legado', 16);
        """
    )
    conn.commit()
    conn.close()

    db = Database(legacy_db)
    profs = db.list_professores()
    assert len(profs) == 1
    assert profs[0].nome == "Prof. Legado"
    assert 1 <= profs[0].ranking <= 150
    assert profs[0].preferencias == {}


def test_03_sincronizacao_aulas_turno_com_professores(tmp_path: Path) -> None:
    """Alterar aulas de um turno (5 -> 6 e depois 6 -> 4) deve persistir e sincronizar os professores."""
    db = Database(tmp_path / "sync.db")
    mat = db.list_turnos()[0]
    assert mat.id is not None and mat.aulas_por_dia == 5

    p_id = db.save_professor(
        Professor(
            id=None,
            nome="Prof. Integral Dia",
            carga_horaria=20,
            ranking=1,
            dias_trabalho=[0, 1, 2, 3, 4],
            turnos_trabalho=[mat.id],
            disponibilidade={mat.id: {d: [1, 2, 3, 4, 5] for d in range(5)}},
        )
    )

    # Aumenta Matutino de 5 -> 6 aulas/dia
    mat.aulas_por_dia = 6
    db.save_turno(mat)
    mat_reloaded = db.get_turno(mat.id)
    assert mat_reloaded is not None and mat_reloaded.aulas_por_dia == 6
    p_after_grow = db.get_professor(p_id)
    assert p_after_grow is not None
    assert p_after_grow.disponibilidade[mat.id][0] == [1, 2, 3, 4, 5, 6]

    # Reduz Matutino de 6 -> 4 aulas/dia
    mat_reloaded.aulas_por_dia = 4
    db.save_turno(mat_reloaded)
    p_after_shrink = db.get_professor(p_id)
    assert p_after_shrink is not None
    assert p_after_shrink.disponibilidade[mat.id][0] == [1, 2, 3, 4]


def test_exportar_e_importar_preserva_tudo(tmp_path):
    import json

    origem = Database(tmp_path / "origem.db")
    origem.load_sample_ceep_data()
    res = GeradorHorario(tempo_limite_segundos=12.0).gerar(
        turnos=origem.list_turnos(only_active=True),
        professores=origem.list_professores(),
        turmas=origem.list_turmas(),
        disciplinas=origem.list_disciplinas(),
    )
    origem.replace_horario(res.slots)
    assert origem.list_horario()
    destino = Database(tmp_path / "destino.db")
    origem.export_backup_json(tmp_path / "a.json")
    destino.import_backup_json(tmp_path / "a.json")
    destino.export_backup_json(tmp_path / "b.json")

    ler = lambda nome: json.loads((tmp_path / nome).read_text(encoding="utf-8"))
    assert ler("a.json") == ler("b.json")


@pytest.mark.parametrize(
    "conteudo",
    [
        "nao e json",
        "{}",
        '{"escola": {}, "turnos": [{}], "professores": [], "turmas": [], '
        '"turma_disciplinas": [], "horario_gerado": []}',
    ],
)
def test_importar_arquivo_invalido_nao_apaga_dados(tmp_path, conteudo):
    db = Database(tmp_path / "x.db")
    db.load_sample_ceep_data()
    antes = (db.list_turnos(), db.list_professores(), db.list_turmas(), db.list_disciplinas())
    (tmp_path / "ruim.json").write_text(conteudo, encoding="utf-8")

    with pytest.raises((ValueError, KeyError)):
        db.import_backup_json(tmp_path / "ruim.json")

    assert (db.list_turnos(), db.list_professores(), db.list_turmas(), db.list_disciplinas()) == antes
