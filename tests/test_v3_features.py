"""Testes das 4 novas funcionalidades da v3.0: Limites Dias/Turnos, Horários Obrigatórios, BNCC e Aulas Extras."""

from __future__ import annotations

from collections import defaultdict
import os
from pathlib import Path
import sqlite3

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ceep_horario.constants import gerar_horarios_turno
from ceep_horario.database import Database
from ceep_horario.models import Escola, Professor, Turma, TurmaDisciplina, Turno
from ceep_horario.reports import (
    calcular_relatorio_carga_aulas,
    exportar_relatorio_carga_csv,
    exportar_relatorio_carga_excel,
)
from ceep_horario.solver.engine import GeradorHorario
from ceep_horario.solver.validator import validar_horario, validar_troca_manual
from ceep_horario.ui.dialogs.horarios_especificos_dialog import HorariosEspecificosDialog
from ceep_horario.ui.dialogs.relatorio_aulas_dialog import RelatorioAulasDialog
from ceep_horario.ui.main_window import MainWindow
from ceep_horario.ui.theme import APP_STYLESHEET


def _get_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
        app.setStyle("Fusion")
        app.setStyleSheet(APP_STYLESHEET)
    return app  # type: ignore[return-value]


def test_18_limite_rigoroso_joao_2_dias_perfil_3_e_2_turnos() -> None:
    """Caso exato do usuário: Prof. João tem todos os 5 dias e 3 turnos livres, mas só pode atuar em 2 dias,
    com no máximo 3 turnos em um dos dias e no máximo 2 turnos no outro!"""
    t_mat = Turno(id=1, nome="Matutino", ativo=True, dias_semana=[0, 1, 2, 3, 4], aulas_por_dia=5, horarios=gerar_horarios_turno(5, "07:30", 50, 3, 20))
    t_ves = Turno(id=2, nome="Vespertino", ativo=True, dias_semana=[0, 1, 2, 3, 4], aulas_por_dia=5, horarios=gerar_horarios_turno(5, "13:00", 50, 3, 20))
    t_not = Turno(id=3, nome="Noturno", ativo=True, dias_semana=[0, 1, 2, 3, 4], aulas_por_dia=4, horarios=gerar_horarios_turno(4, "19:00", 45, 2, 15))

    disp_joao = {
        1: {d: [1, 2, 3, 4, 5] for d in range(5)},
        2: {d: [1, 2, 3, 4, 5] for d in range(5)},
        3: {d: [1, 2, 3, 4] for d in range(5)},
    }
    joao = Professor(
        id=1,
        nome="João Silva",
        ranking=1,
        carga_horaria=20,
        dias_trabalho=[0, 1, 2, 3, 4],
        turnos_trabalho=[1, 2, 3],
        disponibilidade=disp_joao,
        max_dias_atuacao=2,
        perfil_turnos_dia=[3, 2],  # 3 turnos em um dia, no máximo 2 turnos no outro!
        turnos_atuacao_permitidos=[1, 2, 3],
    )
    outro = Professor(
        id=2,
        nome="Maria Auxiliar",
        ranking=10,
        carga_horaria=25,
        dias_trabalho=[0, 1, 2, 3, 4],
        turnos_trabalho=[1, 2, 3],
        disponibilidade=disp_joao,
    )

    turmas = [
        Turma(id=1, nome="1º M-A", turno_id=1),
        Turma(id=2, nome="2º M-B", turno_id=1),
        Turma(id=3, nome="1º V-A", turno_id=2),
        Turma(id=4, nome="2º V-B", turno_id=2),
        Turma(id=5, nome="1º N-A", turno_id=3),
    ]
    # João tem 20 aulas espalhadas nos 3 turnos: 8 no Matutino (4+4), 8 no Vespertino (4+4), 4 no Noturno!
    # Com limite [3, 2] em 2 dias: só cabe fazendo 3 turnos em 1 dia (ex.: M+V+N) e 2 turnos no outro (M+V)!
    discs = [
        TurmaDisciplina(id=1, turma_id=1, nome="Mat", aulas_semanais=4, professor_id=1),
        TurmaDisciplina(id=2, turma_id=2, nome="Mat", aulas_semanais=4, professor_id=1),
        TurmaDisciplina(id=3, turma_id=3, nome="Mat", aulas_semanais=4, professor_id=1),
        TurmaDisciplina(id=4, turma_id=4, nome="Mat", aulas_semanais=4, professor_id=1),
        TurmaDisciplina(id=5, turma_id=5, nome="Mat", aulas_semanais=4, professor_id=1),
        TurmaDisciplina(id=6, turma_id=1, nome="Port", aulas_semanais=4, professor_id=2),
        TurmaDisciplina(id=7, turma_id=3, nome="Port", aulas_semanais=4, professor_id=2),
        TurmaDisciplina(id=8, turma_id=5, nome="Port", aulas_semanais=4, professor_id=2),
    ]

    res = GeradorHorario(tempo_limite_segundos=12.0).gerar([t_mat, t_ves, t_not], [joao, outro], turmas, discs)
    assert res.sucesso_completo is True
    assert res.qualidade.total_choques == 0

    turnos_por_dia_joao: dict[int, set[int]] = defaultdict(set)
    for s in res.slots:
        if s.professor_id == 1:
            turnos_por_dia_joao[s.dia].add(s.turno_id)

    assert len(turnos_por_dia_joao) <= 2, f"João deveria atuar em no máximo 2 dias, atuou em {len(turnos_por_dia_joao)}"
    perfil_real = sorted((len(ts) for ts in turnos_por_dia_joao.values()), reverse=True)
    for idx, qtd in enumerate(perfil_real):
        assert qtd <= [3, 2][idx], f"Perfil de turnos violado: real={perfil_real}, limite=[3, 2]"

    erros, _ = validar_horario(res.slots, [t_mat, t_ves, t_not], [joao, outro], turmas, discs)
    assert erros == []


def test_19_limite_rigoroso_dias_turnos_inviavel_diagnostico_e_parcial_valido() -> None:
    """Se o limite rigoroso (1 dia, 1 turno = 5 aulas) for menor que as 8 aulas atribuídas, bloqueia com diagnóstico."""
    t_mat = Turno(id=1, nome="Matutino", ativo=True, dias_semana=[0, 1, 2, 3, 4], aulas_por_dia=5)
    disp = {1: {d: [1, 2, 3, 4, 5] for d in range(5)}}
    prof = Professor(
        id=1, nome="Prof. Restrito", ranking=5, carga_horaria=10,
        turnos_trabalho=[1], disponibilidade=disp,
        max_dias_atuacao=1, perfil_turnos_dia=[1],
    )
    turmas = [Turma(id=1, nome="1º A", turno_id=1), Turma(id=2, nome="2º A", turno_id=1)]
    discs = [
        TurmaDisciplina(id=1, turma_id=1, nome="Física", aulas_semanais=4, professor_id=1),
        TurmaDisciplina(id=2, turma_id=2, nome="Física", aulas_semanais=4, professor_id=1),
    ]

    res = GeradorHorario(tempo_limite_segundos=6.0).gerar([t_mat], [prof], turmas, discs)
    assert res.sucesso_completo is False
    assert res.qualidade.total_choques == 0
    # Mesmo no horário parcial, só pode alocar em no máximo 1 dia (5 aulas)!
    dias_usados = {s.dia for s in res.slots if s.professor_id == 1}
    assert len(dias_usados) <= 1
    assert any(s.categoria == "limite_dias_turnos" for s in res.sugestoes)


def test_20_horario_especifico_obrigatorio_por_disciplina_e_bloqueio_troca() -> None:
    """Disciplinas com horário específico obrigatório DEVEM cair exatamente nos slots marcados e bloquear troca indevida."""
    turno = Turno(id=1, nome="Matutino", ativo=True, dias_semana=[0, 1, 2, 3, 4], aulas_por_dia=5)
    disp = {1: {d: [1, 2, 3, 4, 5] for d in range(5)}}
    p1 = Professor(id=1, nome="Prof EdFis", ranking=1, carga_horaria=10, turnos_trabalho=[1], disponibilidade=disp)
    p2 = Professor(id=2, nome="Prof Quim", ranking=2, carga_horaria=10, turnos_trabalho=[1], disponibilidade=disp)
    p3 = Professor(id=3, nome="Prof Mat", ranking=3, carga_horaria=10, turnos_trabalho=[1], disponibilidade=disp)
    tm = Turma(id=1, nome="1º A", turno_id=1)

    d_edfis = TurmaDisciplina(
        id=1, turma_id=1, nome="Educação Física", aulas_semanais=2, professor_id=1,
        tem_horarios_especificos=True, horarios_especificos={2: [4, 5]},  # Quarta 4ª e 5ª
    )
    d_quim = TurmaDisciplina(
        id=2, turma_id=1, nome="Lab. Química", aulas_semanais=2, professor_id=2,
        tem_horarios_especificos=True, horarios_especificos={4: [1, 2]},  # Sexta 1ª e 2ª
    )
    d_mat = TurmaDisciplina(id=3, turma_id=1, nome="Matemática", aulas_semanais=4, professor_id=3)

    res = GeradorHorario(tempo_limite_segundos=8.0).gerar([turno], [p1, p2, p3], [tm], [d_edfis, d_quim, d_mat])
    assert res.sucesso_completo is True
    assert res.qualidade.total_choques == 0

    slots_edfis = {(s.dia, s.aula) for s in res.slots if s.disciplina_id == 1}
    slots_quim = {(s.dia, s.aula) for s in res.slots if s.disciplina_id == 2}
    assert slots_edfis == {(2, 4), (2, 5)}
    assert slots_quim == {(4, 1), (4, 2)}

    # Tentar mover Educação Física da Quarta 4ª para Segunda 1ª deve ser BLOQUEADO!
    ok, msg, _ = validar_troca_manual(
        res.slots, turno, 1, (2, 4), (0, 1),
        {1: turno}, {1: p1, 2: p2, 3: p3}, {1: tm}, {1: d_edfis, 2: d_quim, 3: d_mat},
    )
    assert ok is False
    assert "OBRIGATÓRIO" in msg.upper()


def test_21_horario_especifico_conflitante_com_professor_emite_diagnostico() -> None:
    turno = Turno(id=1, nome="Matutino", ativo=True, dias_semana=[0, 1], aulas_por_dia=4)
    # Professor só pode na Terça (dia 1), mas disciplina exige Segunda (dia 0) 1ª e 2ª!
    prof = Professor(
        id=1, nome="Prof. Terça", ranking=1, carga_horaria=10,
        turnos_trabalho=[1], dias_trabalho=[1], disponibilidade={1: {1: [1, 2, 3, 4]}},
    )
    tm = Turma(id=1, nome="1º A", turno_id=1)
    disc = TurmaDisciplina(
        id=1, turma_id=1, nome="Projeto", aulas_semanais=2, professor_id=1,
        tem_horarios_especificos=True, horarios_especificos={0: [1, 2]},
    )

    res = GeradorHorario(tempo_limite_segundos=5.0).gerar([turno], [prof], [tm], [disc])
    assert res.sucesso_completo is False
    assert any(s.categoria == "horario_especifico" for s in res.sugestoes)


def test_22_nivel_escola_e_pre_preenchimento_bncc_sem_duplicar(tmp_path: Path) -> None:
    _get_app()
    db = Database(tmp_path / "bncc.db")
    win = MainWindow(db)
    turno_id = db.list_turnos(only_active=True)[0].id
    assert turno_id is not None

    # 1. Fundamental I
    db.save_escola(Escola(nome="Escola Fund I", nivel_ensino="Fundamental I"))
    t1 = db.save_turma(Turma(id=None, nome="3º Ano A", turno_id=turno_id))
    qtd1 = win.tab_turmas._inserir_bncc_na_turma(t1)
    nomes1 = {d.nome for d in db.list_disciplinas(t1)}
    assert qtd1 >= 7
    assert "Língua Portuguesa" in nomes1 and "Ciências" in nomes1
    assert "Física" not in nomes1 and "Filosofia" not in nomes1
    # Chamar novamente não duplica!
    assert win.tab_turmas._inserir_bncc_na_turma(t1) == 0

    # 2. Fundamental II
    db.save_escola(Escola(nome="Escola Fund II", nivel_ensino="Fundamental II"))
    t2 = db.save_turma(Turma(id=None, nome="7º Ano A", turno_id=turno_id))
    win.tab_turmas._inserir_bncc_na_turma(t2)
    nomes2 = {d.nome for d in db.list_disciplinas(t2)}
    assert "Língua Inglesa" in nomes2 and "Ciências" in nomes2 and "Física" not in nomes2

    # 3. Ensino Médio
    db.save_escola(Escola(nome="CEEP Médio", nivel_ensino="Ensino Médio"))
    t3 = db.save_turma(Turma(id=None, nome="1º Ano EM", turno_id=turno_id))
    win.tab_turmas._inserir_bncc_na_turma(t3)
    nomes3 = {d.nome for d in db.list_disciplinas(t3)}
    assert {"Língua Portuguesa", "Matemática", "Física", "Química", "Biologia", "Filosofia", "Sociologia"} <= nomes3
    win.close()


def test_23_relatorio_aulas_normais_e_extras_exato_e_exports(tmp_path: Path) -> None:
    db = Database(tmp_path / "extras.db")
    t_mat = db.list_turnos(only_active=True)[0]
    assert t_mat.id is not None
    disp = {t_mat.id: {d: [1, 2, 3, 4, 5] for d in range(5)}}

    p_a = db.save_professor(Professor(id=None, nome="Prof. Extra", ranking=1, carga_horaria=10, turnos_trabalho=[t_mat.id], disponibilidade=disp))
    p_b = db.save_professor(Professor(id=None, nome="Prof. Limite", ranking=2, carga_horaria=12, turnos_trabalho=[t_mat.id], disponibilidade=disp))
    p_c = db.save_professor(Professor(id=None, nome="Prof. Folga", ranking=3, carga_horaria=16, turnos_trabalho=[t_mat.id], disponibilidade=disp))

    tm1 = db.save_turma(Turma(id=None, nome="1º A", turno_id=t_mat.id))
    tm2 = db.save_turma(Turma(id=None, nome="2º A", turno_id=t_mat.id))

    # Prof A (limite 10): 4 + 4 + 4 + 2 = 14 aulas -> 10 normais + 4 extras!
    db.save_disciplina(TurmaDisciplina(id=None, turma_id=tm1, nome="Mat 1", aulas_semanais=4, professor_id=p_a))
    db.save_disciplina(TurmaDisciplina(id=None, turma_id=tm1, nome="Geo 1", aulas_semanais=4, professor_id=p_a))
    db.save_disciplina(TurmaDisciplina(id=None, turma_id=tm2, nome="Mat 2", aulas_semanais=4, professor_id=p_a, eh_aula_extra=True))
    db.save_disciplina(TurmaDisciplina(id=None, turma_id=tm2, nome="Est 2", aulas_semanais=2, professor_id=p_a, eh_aula_extra=True))
    # Prof B (limite 12): 12 aulas -> limite atingido (0 extras)
    db.save_disciplina(TurmaDisciplina(id=None, turma_id=tm1, nome="Port 1", aulas_semanais=6, professor_id=p_b))
    db.save_disciplina(TurmaDisciplina(id=None, turma_id=tm2, nome="Port 2", aulas_semanais=6, professor_id=p_b))
    # Prof C (limite 16): 8 aulas -> com folga
    db.save_disciplina(TurmaDisciplina(id=None, turma_id=tm1, nome="Bio 1", aulas_semanais=4, professor_id=p_c))
    db.save_disciplina(TurmaDisciplina(id=None, turma_id=tm2, nome="Bio 2", aulas_semanais=4, professor_id=p_c))
    # Sem professor: 2 aulas
    db.save_disciplina(TurmaDisciplina(id=None, turma_id=tm1, nome="Arte", aulas_semanais=2, professor_id=None))

    rel = calcular_relatorio_carga_aulas(db)
    assert rel.total_aulas_escola == 36
    assert rel.total_aulas_normais == 30
    assert rel.total_aulas_extras == 4
    assert rel.total_aulas_sem_professor == 2
    assert rel.total_aulas_escola == rel.total_aulas_normais + rel.total_aulas_extras + rel.total_aulas_sem_professor

    res_a = next(p for p in rel.professores if p.professor_id == p_a)
    res_b = next(p for p in rel.professores if p.professor_id == p_b)
    res_c = next(p for p in rel.professores if p.professor_id == p_c)
    assert res_a.aulas_extras == 4 and res_a.status == "COM AULA EXTRA"
    assert res_b.aulas_extras == 0 and res_b.status == "Limite atingido"
    assert res_c.aulas_extras == 0 and res_c.status == "Com folga"

    # Detalhamento das 4 aulas extras: 2 de Mat 2 (2 normais + 2 extras) e 2 de Est 2 (2 extras)
    assert sum(it.aulas_extras for it in rel.itens_extras) == 4
    nomes_extras = {it.disciplina_nome for it in rel.itens_extras}
    assert {"Mat 2", "Est 2"} <= nomes_extras

    xlsx = tmp_path / "rel_extras.xlsx"
    csv_f = tmp_path / "rel_extras.csv"
    exportar_relatorio_carga_excel(xlsx, "CEEP Teste", rel)
    exportar_relatorio_carga_csv(csv_f, rel)
    assert xlsx.exists() and xlsx.stat().st_size > 4000
    assert csv_f.exists() and "Aulas Extras" in csv_f.read_text(encoding="utf-8-sig")


def test_24_migracao_banco_v2_para_v3_sem_perda_dados(tmp_path: Path) -> None:
    """Garante migração automática de banco v2.0 para v3.0 sem perder nenhum dado existente."""
    v2_db = tmp_path / "legado_v2.db"
    conn = sqlite3.connect(str(v2_db))
    conn.executescript(
        """
        CREATE TABLE escola (id INTEGER PRIMARY KEY CHECK (id = 1), nome TEXT NOT NULL, ano_letivo TEXT DEFAULT '2026', cidade TEXT DEFAULT '');
        INSERT INTO escola VALUES (1, 'CEEP v2', '2026', 'Salvador');
        CREATE TABLE turnos (
            id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL UNIQUE, ativo INTEGER NOT NULL DEFAULT 1,
            dias_semana_json TEXT NOT NULL DEFAULT '[0,1,2,3,4]', aulas_por_dia INTEGER NOT NULL DEFAULT 5,
            aulas_por_dia_mapa_json TEXT NOT NULL DEFAULT '{}', horarios_json TEXT NOT NULL DEFAULT '[]',
            intervalo_apos_aula INTEGER NOT NULL DEFAULT 3, duracao_intervalo INTEGER NOT NULL DEFAULT 20, ordem INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO turnos (nome, ativo, dias_semana_json, aulas_por_dia) VALUES ('Matutino', 1, '[0,1,2,3,4]', 6);
        CREATE TABLE professores (
            id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, apelido TEXT NOT NULL DEFAULT '',
            carga_horaria INTEGER NOT NULL DEFAULT 20, cor TEXT NOT NULL DEFAULT '#2563EB', ranking INTEGER NOT NULL DEFAULT 10,
            dias_trabalho_json TEXT NOT NULL DEFAULT '[0,1,2,3,4]', turnos_trabalho_json TEXT NOT NULL DEFAULT '[1]',
            disponibilidade_json TEXT NOT NULL DEFAULT '{}', preferencias_json TEXT NOT NULL DEFAULT '{}'
        );
        INSERT INTO professores (nome, carga_horaria, ranking) VALUES ('Prof. v2', 18, 4);
        CREATE TABLE turmas (id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, turno_id INTEGER NOT NULL, ordem INTEGER DEFAULT 0);
        INSERT INTO turmas (nome, turno_id) VALUES ('1º A', 1);
        CREATE TABLE turma_disciplinas (
            id INTEGER PRIMARY KEY AUTOINCREMENT, turma_id INTEGER NOT NULL, nome TEXT NOT NULL,
            aulas_semanais INTEGER NOT NULL DEFAULT 2, professor_id INTEGER,
            priorizar_geminacao INTEGER NOT NULL DEFAULT 1, max_aulas_dia INTEGER NOT NULL DEFAULT 2, cor TEXT NOT NULL DEFAULT ''
        );
        INSERT INTO turma_disciplinas (turma_id, nome, aulas_semanais, professor_id) VALUES (1, 'Matemática', 4, 1);
        """
    )
    conn.commit()
    conn.close()

    db = Database(v2_db)
    assert db.get_escola().nivel_ensino == "Ensino Médio"
    profs = db.list_professores()
    assert len(profs) == 1 and profs[0].max_dias_atuacao is None and profs[0].ranking == 4
    discs = db.list_disciplinas()
    assert len(discs) == 1 and discs[0].tem_horarios_especificos is False and discs[0].eh_aula_extra is False


def test_25_ui_v3_questionario_horarios_obrigatorios_e_relatorio(tmp_path: Path) -> None:
    app = _get_app()
    db = Database(tmp_path / "ui_v3.db")
    db.load_sample_ceep_data()

    win = MainWindow(db)
    win.show()
    app.processEvents()

    # 1. Altera nível na Aba 1 e salva
    win.tab_escola.cmb_nivel_escola.setCurrentIndex(1)  # Fundamental II
    assert win.tab_escola.atualizar_escola_e_turnos(show_feedback=False) is True
    assert db.get_escola().nivel_ensino == "Fundamental II"

    # 2. Ativa Questionário de Limite de Dias/Turnos na Aba 2 para o primeiro professor e salva
    win.tabs.setCurrentIndex(1)
    app.processEvents()
    win.tab_professores.chk_limite_rigoroso.setChecked(True)
    win.tab_professores.sp_max_dias.setValue(2)
    app.processEvents()
    win.tab_professores._perfil_spins[0].setValue(3)
    win.tab_professores._perfil_spins[1].setValue(2)
    win.tab_professores._save_professor()
    p0 = db.list_professores()[0]
    assert p0.max_dias_atuacao == 2
    assert p0.perfil_turnos_dia == [3, 2]

    # 3. Abre diálogo de Horários Específicos e Relatório de Aulas Extras
    turno = db.list_turnos(only_active=True)[0]
    dlg_hor = HorariosEspecificosDialog(turno, "Educação Física", 2, {2: [4, 5]}, parent=win)
    dlg_hor.show()
    app.processEvents()
    assert dlg_hor.horarios_selecionados() == {2: [4, 5]}
    dlg_hor.close()

    dlg_rel = RelatorioAulasDialog(db, parent=win)
    dlg_rel.show()
    app.processEvents()
    assert dlg_rel.rel.total_aulas_escola == 120
    dlg_rel.close()
    win.close()
