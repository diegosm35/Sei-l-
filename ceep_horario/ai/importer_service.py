"""Orquestrador da IA de importação (Excel/PDF/CSV/Word) e gravação no banco SQLite."""

from __future__ import annotations

import os
from pathlib import Path

from ceep_horario.ai.gemini_parser import analisar_documento_gemini
from ceep_horario.ai.local_parser import _norm, analisar_documento_local, extrair_lista_dias
from ceep_horario.ai.readers import ler_documento
from ceep_horario.ai.schemas import DadosExtraidosDocumento
from ceep_horario.constants import PALETA_CORES, gerar_horarios_turno
from ceep_horario.database import Database
from ceep_horario.models import Professor, Turma, TurmaDisciplina, Turno, clamp_ranking

_SIGLA_TO_DIA_IDX = {
    "Seg": 0,
    "Ter": 1,
    "Qua": 2,
    "Qui": 3,
    "Sex": 4,
    "Sáb": 5,
    "Dom": 6,
}


def extrair_documento_com_ia(
    path: str | Path,
    turnos_existentes: list[Turno],
    api_key: str = "",
    usar_gemini: bool = True,
) -> DadosExtraidosDocumento:
    """Lê o arquivo (Excel/PDF/CSV/Word/TXT) e aplica IA Gemini (se configurada) ou IA Local Offline."""
    doc = ler_documento(path)
    chave = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()

    if usar_gemini and chave:
        try:
            resultado_gemini = analisar_documento_gemini(
                doc=doc,
                turnos_existentes=turnos_existentes,
                api_key=chave,
            )
            if resultado_gemini.professores or resultado_gemini.atribuicoes:
                return resultado_gemini
            # Se Gemini retornou vazio, complementa com análise local
            local = analisar_documento_local(doc, turnos_existentes)
            local.observacoes.insert(0, "Gemini não identificou registros estruturados; aplicada IA Local Offline.")
            return local
        except Exception as exc:
            local = analisar_documento_local(doc, turnos_existentes)
            local.observacoes.insert(
                0,
                f"Fallback automático para IA Local Offline (erro ao consultar Gemini API: {exc}).",
            )
            return local

    return analisar_documento_local(doc, turnos_existentes)


def aplicar_extracao_no_banco(
    db: Database,
    dados: DadosExtraidosDocumento,
    substituir_existentes: bool = False,
) -> dict[str, int]:
    """Grava os professores, turmas e disciplinas revisados no banco SQLite do CEEP Horário."""
    if substituir_existentes:
        db.clear_cadastros_academicos()

    turnos = db.list_turnos()
    turnos_by_norm: dict[str, Turno] = {_norm(t.nome): t for t in turnos}
    turno_padrao = next((t for t in turnos if t.ativo), turnos[0] if turnos else None)

    def ensure_turno(nome_turno: str) -> Turno:
        nonlocal turnos, turno_padrao
        nt = _norm(nome_turno)
        if nt and nt in turnos_by_norm:
            t_found = turnos_by_norm[nt]
            if not t_found.ativo:
                t_found.ativo = True
                db.save_turno(t_found, sincronizar_professores=False)
            return t_found
        if nt:
            novo_id = db.save_turno(
                Turno(
                    id=None,
                    nome=nome_turno.strip(),
                    ativo=True,
                    dias_semana=[0, 1, 2, 3, 4],
                    aulas_por_dia=5,
                    horarios=gerar_horarios_turno(5, "07:30", 50, 3, 20),
                ),
                sincronizar_professores=False,
            )
            novo = db.get_turno(novo_id)
            assert novo is not None
            turnos.append(novo)
            turnos_by_norm[nt] = novo
            return novo
        assert turno_padrao is not None
        return turno_padrao

    # 1. Professores
    profs_existentes = {_norm(p.nome): p for p in db.list_professores()}
    rankings_usados = {p.ranking for p in profs_existentes.values()}
    cor_idx = len(profs_existentes)

    def next_free_rank() -> int:
        for r in range(1, 151):
            if r not in rankings_usados:
                rankings_usados.add(r)
                return r
        return 150

    profs_criados = 0
    profs_atualizados = 0

    for pe in dados.professores:
        nome = pe.nome.strip()
        if not nome:
            continue
        pk = _norm(nome)
        turnos_objs = [ensure_turno(tn) for tn in pe.turnos if tn.strip()]
        if not turnos_objs and turno_padrao:
            turnos_objs = [turno_padrao]
        turnos_ids = sorted({t.id for t in turnos_objs if t.id is not None})

        dias_siglas: list[str] = []
        for d in pe.dias:
            dias_siglas.extend(extrair_lista_dias(d))
        dias_idx = sorted({_SIGLA_TO_DIA_IDX[s] for s in dias_siglas if s in _SIGLA_TO_DIA_IDX})
        if not dias_idx:
            dias_idx = [0, 1, 2, 3, 4]

        if pk in profs_existentes:
            ex = profs_existentes[pk]
            ex.carga_horaria = max(ex.carga_horaria, int(pe.carga_horaria or 20))
            if pe.ranking is not None:
                ex.ranking = clamp_ranking(pe.ranking)
                rankings_usados.add(ex.ranking)
            for t_obj in turnos_objs:
                assert t_obj.id is not None
                if t_obj.id not in ex.turnos_trabalho:
                    ex.turnos_trabalho.append(t_obj.id)
                    ex.disponibilidade[t_obj.id] = {
                        d: list(range(1, t_obj.aulas_no_dia(d) + 1))
                        for d in t_obj.dias_semana
                        if d in dias_idx
                    }
            ex.dias_trabalho = sorted(set(ex.dias_trabalho) | set(dias_idx))
            db.save_professor(ex)
            profs_atualizados += 1
        else:
            rank = clamp_ranking(pe.ranking) if pe.ranking is not None else next_free_rank()
            rankings_usados.add(rank)
            disp: dict[int, dict[int, list[int]]] = {}
            for t_obj in turnos_objs:
                assert t_obj.id is not None
                disp[t_obj.id] = {
                    d: list(range(1, t_obj.aulas_no_dia(d) + 1))
                    for d in t_obj.dias_semana
                    if d in dias_idx
                }
            apelido = " ".join(nome.split()[:2])
            novo_p = Professor(
                id=None,
                nome=nome,
                apelido=apelido,
                carga_horaria=max(1, int(pe.carga_horaria or 20)),
                cor=PALETA_CORES[cor_idx % len(PALETA_CORES)],
                ranking=rank,
                dias_trabalho=dias_idx,
                turnos_trabalho=turnos_ids,
                disponibilidade=disp,
            )
            novo_p.id = db.save_professor(novo_p)
            profs_existentes[pk] = novo_p
            cor_idx += 1
            profs_criados += 1

    # 2. Turmas e Disciplinas
    turmas_existentes = {_norm(tm.nome): tm for tm in db.list_turmas()}
    turmas_criadas = 0
    discs_criadas = 0

    for atr in dados.atribuicoes:
        tm_nome = atr.turma.strip()
        dc_nome = atr.disciplina.strip()
        if not tm_nome or not dc_nome:
            continue
        t_obj = ensure_turno(atr.turno)
        assert t_obj.id is not None

        tmk = _norm(tm_nome)
        if tmk in turmas_existentes:
            tm_obj = turmas_existentes[tmk]
        else:
            tm_obj = Turma(id=None, nome=tm_nome, turno_id=t_obj.id)
            tm_obj.id = db.save_turma(tm_obj)
            turmas_existentes[tmk] = tm_obj
            turmas_criadas += 1

        assert tm_obj.id is not None
        prof_id: int | None = None
        if atr.professor.strip():
            pk = _norm(atr.professor)
            if pk not in profs_existentes:
                # Garante criação automática se usuário editou o nome na prévia
                rank = next_free_rank()
                disp = {
                    t_obj.id: {d: list(range(1, t_obj.aulas_no_dia(d) + 1)) for d in t_obj.dias_semana}
                }
                np = Professor(
                    id=None,
                    nome=atr.professor.strip(),
                    apelido=" ".join(atr.professor.strip().split()[:2]),
                    carga_horaria=max(20, int(atr.aulas_semanais or 2)),
                    cor=PALETA_CORES[cor_idx % len(PALETA_CORES)],
                    ranking=rank,
                    dias_trabalho=list(t_obj.dias_semana),
                    turnos_trabalho=[t_obj.id],
                    disponibilidade=disp,
                )
                np.id = db.save_professor(np)
                profs_existentes[pk] = np
                cor_idx += 1
                profs_criados += 1
            prof_obj = profs_existentes[pk]
            prof_id = prof_obj.id
            # Garante que o professor tenha o turno da turma habilitado se não tinha
            if t_obj.id not in prof_obj.turnos_trabalho:
                prof_obj.turnos_trabalho.append(t_obj.id)
                prof_obj.disponibilidade[t_obj.id] = {
                    d: list(range(1, t_obj.aulas_no_dia(d) + 1))
                    for d in t_obj.dias_semana
                    if (not prof_obj.dias_trabalho or d in prof_obj.dias_trabalho)
                }
                db.save_professor(prof_obj)

        # Evita duplicar a mesma disciplina na mesma turma (atualiza se já existir)
        discs_turma = db.list_disciplinas(turma_id=tm_obj.id)
        existente_d = next((d for d in discs_turma if _norm(d.nome) == _norm(dc_nome)), None)
        if existente_d is not None:
            existente_d.aulas_semanais = max(1, int(atr.aulas_semanais or 2))
            if prof_id is not None:
                existente_d.professor_id = prof_id
            db.save_disciplina(existente_d)
        else:
            db.save_disciplina(
                TurmaDisciplina(
                    id=None,
                    turma_id=tm_obj.id,
                    nome=dc_nome,
                    aulas_semanais=max(1, int(atr.aulas_semanais or 2)),
                    professor_id=prof_id,
                    priorizar_geminacao=(int(atr.aulas_semanais or 2) >= 2),
                    max_aulas_dia=2,
                )
            )
            discs_criadas += 1

    return {
        "professores_criados": profs_criados,
        "professores_atualizados": profs_atualizados,
        "turmas_criadas": turmas_criadas,
        "disciplinas_criadas": discs_criadas,
    }
