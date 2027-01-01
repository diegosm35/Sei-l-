"""Camada de persistência SQLite do CEEP Horário v3.0 (migrações automáticas, BNCC, limites e aulas extras)."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime
import os
import sys
from pathlib import Path
import sqlite3

from ceep_horario.constants import PALETA_CORES, TURNOS_PADRAO, gerar_horarios_turno
from ceep_horario.matrizes import Matriz
from ceep_horario.models import (
    RANKING_PADRAO,
    Escola,
    HorarioSlot,
    Professor,
    Turma,
    TurmaDisciplina,
    Turno,
    clamp_ranking,
)


def default_db_path() -> Path:
    """Retorna o caminho padrão persistente do banco SQLite no perfil do usuário."""
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        base = Path(local_app) / "CEEP_Horario"
    else:
        base = Path.home() / ".ceep_horario"
    base.mkdir(parents=True, exist_ok=True)
    return base / "ceep_horario.db"


def pasta_do_programa() -> Path:
    """Pasta onde o programa está instalado (ou onde fica o executável)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


class Database:
    """Gerencia a persistência completa do CEEP Horário em SQLite."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._run_migrations()
        self._ensure_defaults()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS escola (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    nome TEXT NOT NULL,
                    ano_letivo TEXT NOT NULL DEFAULT '2026',
                    cidade TEXT NOT NULL DEFAULT '',
                    nivel_ensino TEXT NOT NULL DEFAULT 'Ensino Médio'
                );

                CREATE TABLE IF NOT EXISTS turnos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL UNIQUE,
                    ativo INTEGER NOT NULL DEFAULT 1,
                    dias_semana_json TEXT NOT NULL DEFAULT '[0,1,2,3,4]',
                    aulas_por_dia INTEGER NOT NULL DEFAULT 5,
                    aulas_por_dia_mapa_json TEXT NOT NULL DEFAULT '{}',
                    horarios_json TEXT NOT NULL DEFAULT '[]',
                    intervalo_apos_aula INTEGER NOT NULL DEFAULT 3,
                    duracao_intervalo INTEGER NOT NULL DEFAULT 20,
                    ordem INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS professores (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    apelido TEXT NOT NULL DEFAULT '',
                    carga_horaria INTEGER NOT NULL DEFAULT 20,
                    cor TEXT NOT NULL DEFAULT '#2563EB',
                    ranking INTEGER NOT NULL DEFAULT 75,
                    dias_trabalho_json TEXT NOT NULL DEFAULT '[0,1,2,3,4]',
                    turnos_trabalho_json TEXT NOT NULL DEFAULT '[]',
                    disponibilidade_json TEXT NOT NULL DEFAULT '{}',
                    preferencias_json TEXT NOT NULL DEFAULT '{}',
                    max_dias_atuacao INTEGER DEFAULT NULL,
                    perfil_turnos_dia_json TEXT NOT NULL DEFAULT '[]',
                    turnos_atuacao_permitidos_json TEXT NOT NULL DEFAULT '[]'
                );

                CREATE TABLE IF NOT EXISTS turmas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    turno_id INTEGER NOT NULL REFERENCES turnos(id) ON DELETE CASCADE,
                    ordem INTEGER NOT NULL DEFAULT 0,
                    contraturno_id INTEGER DEFAULT NULL
                );

                CREATE TABLE IF NOT EXISTS turma_disciplinas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    turma_id INTEGER NOT NULL REFERENCES turmas(id) ON DELETE CASCADE,
                    nome TEXT NOT NULL,
                    aulas_semanais INTEGER NOT NULL DEFAULT 2,
                    professor_id INTEGER REFERENCES professores(id) ON DELETE SET NULL,
                    priorizar_geminacao INTEGER NOT NULL DEFAULT 1,
                    max_aulas_dia INTEGER NOT NULL DEFAULT 2,
                    cor TEXT NOT NULL DEFAULT '',
                    tem_horarios_especificos INTEGER NOT NULL DEFAULT 0,
                    horarios_especificos_json TEXT NOT NULL DEFAULT '{}',
                    eh_aula_extra INTEGER NOT NULL DEFAULT 0,
                    aulas_fora INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS horario_gerado (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    turno_id INTEGER NOT NULL REFERENCES turnos(id) ON DELETE CASCADE,
                    turma_id INTEGER NOT NULL REFERENCES turmas(id) ON DELETE CASCADE,
                    disciplina_id INTEGER NOT NULL REFERENCES turma_disciplinas(id) ON DELETE CASCADE,
                    professor_id INTEGER REFERENCES professores(id) ON DELETE SET NULL,
                    dia INTEGER NOT NULL,
                    aula INTEGER NOT NULL,
                    fixo INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(turno_id, turma_id, dia, aula)
                );

                CREATE TABLE IF NOT EXISTS matrizes (
                    nome TEXT PRIMARY KEY,
                    dados_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS app_config (
                    chave TEXT PRIMARY KEY,
                    valor TEXT NOT NULL DEFAULT ''
                );
                """
            )

    def _run_migrations(self) -> None:
        """Migração automática segura para bancos já existentes das versões v1.0 e v2.0."""
        with self._connect() as conn:
            esc_cols = {r["name"] for r in conn.execute("PRAGMA table_info(escola)").fetchall()}
            if "nivel_ensino" not in esc_cols:
                conn.execute("ALTER TABLE escola ADD COLUMN nivel_ensino TEXT NOT NULL DEFAULT 'Ensino Médio';")

            prof_cols = {r["name"] for r in conn.execute("PRAGMA table_info(professores)").fetchall()}
            if "ranking" not in prof_cols:
                conn.execute(f"ALTER TABLE professores ADD COLUMN ranking INTEGER NOT NULL DEFAULT {RANKING_PADRAO};")
            if "preferencias_json" not in prof_cols:
                conn.execute("ALTER TABLE professores ADD COLUMN preferencias_json TEXT NOT NULL DEFAULT '{}';")
            if "max_dias_atuacao" not in prof_cols:
                conn.execute("ALTER TABLE professores ADD COLUMN max_dias_atuacao INTEGER DEFAULT NULL;")
            if "perfil_turnos_dia_json" not in prof_cols:
                conn.execute("ALTER TABLE professores ADD COLUMN perfil_turnos_dia_json TEXT NOT NULL DEFAULT '[]';")
            if "turnos_atuacao_permitidos_json" not in prof_cols:
                conn.execute(
                    "ALTER TABLE professores ADD COLUMN turnos_atuacao_permitidos_json TEXT NOT NULL DEFAULT '[]';"
                )

            turma_cols = {r["name"] for r in conn.execute("PRAGMA table_info(turmas)").fetchall()}
            if "contraturno_id" not in turma_cols:
                conn.execute("ALTER TABLE turmas ADD COLUMN contraturno_id INTEGER DEFAULT NULL;")

            disc_cols = {r["name"] for r in conn.execute("PRAGMA table_info(turma_disciplinas)").fetchall()}
            if "tem_horarios_especificos" not in disc_cols:
                conn.execute(
                    "ALTER TABLE turma_disciplinas ADD COLUMN tem_horarios_especificos INTEGER NOT NULL DEFAULT 0;"
                )
            if "horarios_especificos_json" not in disc_cols:
                conn.execute(
                    "ALTER TABLE turma_disciplinas ADD COLUMN horarios_especificos_json TEXT NOT NULL DEFAULT '{}';"
                )
            if "eh_aula_extra" not in disc_cols:
                conn.execute("ALTER TABLE turma_disciplinas ADD COLUMN eh_aula_extra INTEGER NOT NULL DEFAULT 0;")
            if "aulas_fora" not in disc_cols:
                conn.execute("ALTER TABLE turma_disciplinas ADD COLUMN aulas_fora INTEGER NOT NULL DEFAULT 0;")

        self._permitir_choque_de_professor()
        self._permitir_aula_sem_professor()
        with self._connect() as conn:
            # Corrige horários em que o professor foi trocado depois da geração.
            self._sincronizar_professores_do_horario(conn)

    def _permitir_choque_de_professor(self) -> None:
        """Bancos antigos recusavam o mesmo professor em duas turmas; o choque agora é mostrado na tela."""
        with self._connect() as conn:
            sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'horario_gerado'").fetchone()[0]
            trava = "UNIQUE(turno_id, professor_id, dia, aula)"
            if trava not in sql:
                return
            novo = sql[: sql.index(trava)].rstrip().rstrip(",") + sql[sql.index(trava) + len(trava) :]
            conn.execute("BEGIN")
            conn.execute("ALTER TABLE horario_gerado RENAME TO horario_antigo")
            conn.execute(novo)
            conn.execute("INSERT INTO horario_gerado SELECT * FROM horario_antigo")
            conn.execute("DROP TABLE horario_antigo")

    def _permitir_aula_sem_professor(self) -> None:
        """Bancos antigos exigiam professor em toda aula da grade."""
        with self._connect() as conn:
            sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'horario_gerado'").fetchone()[0]
            velho = "professor_id INTEGER NOT NULL REFERENCES professores(id) ON DELETE CASCADE"
            if velho not in sql:
                return
            conn.execute("BEGIN")
            conn.execute("ALTER TABLE horario_gerado RENAME TO horario_antigo")
            conn.execute(sql.replace(velho, "professor_id INTEGER REFERENCES professores(id) ON DELETE SET NULL"))
            conn.execute("INSERT INTO horario_gerado SELECT * FROM horario_antigo")
            conn.execute("DROP TABLE horario_antigo")

    @staticmethod
    def _sincronizar_professores_do_horario(conn, disciplina_id: int | None = None) -> None:
        """O horário segue o professor atual da disciplina, inclusive quando ela fica sem nenhum."""
        filtro = "" if disciplina_id is None else " AND id = ?"
        args = () if disciplina_id is None else (disciplina_id,)
        conn.execute(
            "UPDATE horario_gerado SET professor_id = "
            "(SELECT professor_id FROM turma_disciplinas d WHERE d.id = horario_gerado.disciplina_id) "
            "WHERE disciplina_id IN "
            f"(SELECT id FROM turma_disciplinas WHERE 1{filtro})",
            args,
        )

    def _ensure_defaults(self) -> None:
        with self._connect() as conn:
            row = conn.execute("SELECT id FROM escola WHERE id = 1").fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO escola (id, nome, ano_letivo, cidade, nivel_ensino) VALUES (1, ?, ?, ?, ?)",
                    ("CEEP — Centro Estadual de Educação Profissional", "2026", "", "Ensino Médio"),
                )
            count_turnos = conn.execute("SELECT COUNT(*) FROM turnos").fetchone()[0]
            if count_turnos == 0:
                for idx, cfg in enumerate(TURNOS_PADRAO):
                    horarios = gerar_horarios_turno(
                        qtd_aulas=cfg["aulas_por_dia"],
                        hora_inicio=cfg["inicio"],
                        duracao_aula_min=cfg["duracao_aula"],
                        intervalo_apos_aula=cfg["intervalo_apos_aula"],
                        duracao_intervalo_min=cfg["duracao_intervalo"],
                    )
                    conn.execute(
                        """
                        INSERT INTO turnos
                        (nome, ativo, dias_semana_json, aulas_por_dia, aulas_por_dia_mapa_json,
                         horarios_json, intervalo_apos_aula, duracao_intervalo, ordem)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            cfg["nome"],
                            1 if cfg["ativo"] else 0,
                            json.dumps(cfg["dias_semana"]),
                            cfg["aulas_por_dia"],
                            "{}",
                            json.dumps(horarios),
                            cfg["intervalo_apos_aula"],
                            cfg["duracao_intervalo"],
                            idx,
                        ),
                    )

    # ------------------------------------------------------------------
    # CONFIGURAÇÕES LOCAIS
    # ------------------------------------------------------------------
    def get_config(self, chave: str, padrao: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT valor FROM app_config WHERE chave = ?", (chave,)).fetchone()
            return str(row["valor"]) if row else padrao

    def set_config(self, chave: str, valor: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO app_config (chave, valor) VALUES (?, ?)
                ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor
                """,
                (chave, str(valor)),
            )

    # ------------------------------------------------------------------
    # ESCOLA
    # ------------------------------------------------------------------
    def get_escola(self) -> Escola:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT nome, ano_letivo, cidade, nivel_ensino FROM escola WHERE id = 1"
            ).fetchone()
            if not row:
                return Escola()
            return Escola(
                nome=row["nome"],
                ano_letivo=row["ano_letivo"],
                cidade=row["cidade"],
                nivel_ensino=row["nivel_ensino"] or "Ensino Médio",
            )

    def save_escola(self, escola: Escola) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO escola (id, nome, ano_letivo, cidade, nivel_ensino)
                VALUES (1, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    nome = excluded.nome,
                    ano_letivo = excluded.ano_letivo,
                    cidade = excluded.cidade,
                    nivel_ensino = excluded.nivel_ensino
                """,
                (
                    escola.nome.strip() or "CEEP",
                    escola.ano_letivo.strip(),
                    escola.cidade.strip(),
                    escola.nivel_ensino.strip() or "Ensino Médio",
                ),
            )

    # ------------------------------------------------------------------
    # TURNOS (Individualizados)
    # ------------------------------------------------------------------
    def list_turnos(self, only_active: bool = False) -> list[Turno]:
        sql = "SELECT * FROM turnos"
        if only_active:
            sql += " WHERE ativo = 1"
        sql += " ORDER BY ordem ASC, id ASC"
        with self._connect() as conn:
            rows = conn.execute(sql).fetchall()
            return [self._row_to_turno(r) for r in rows]

    def get_turno(self, turno_id: int) -> Turno | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM turnos WHERE id = ?", (turno_id,)).fetchone()
            return self._row_to_turno(row) if row else None

    @staticmethod
    def _row_to_turno(row: sqlite3.Row) -> Turno:
        dias = [int(d) for d in json.loads(row["dias_semana_json"] or "[]")]
        raw_mapa = json.loads(row["aulas_por_dia_mapa_json"] or "{}")
        mapa = {int(k): int(v) for k, v in raw_mapa.items()}
        horarios = json.loads(row["horarios_json"] or "[]")
        return Turno(
            id=int(row["id"]),
            nome=str(row["nome"]),
            ativo=bool(row["ativo"]),
            dias_semana=sorted(set(dias)),
            aulas_por_dia=int(row["aulas_por_dia"]),
            aulas_por_dia_mapa=mapa,
            horarios=horarios,
            intervalo_apos_aula=int(row["intervalo_apos_aula"]),
            duracao_intervalo=int(row["duracao_intervalo"]),
            ordem=int(row["ordem"]),
        )

    def save_turno(self, turno: Turno, sincronizar_professores: bool = True) -> int:
        dias_sorted = sorted(set(int(d) for d in turno.dias_semana))
        mapa_str = {str(int(k)): int(v) for k, v in turno.aulas_por_dia_mapa.items() if int(k) in dias_sorted}
        anterior = self.get_turno(turno.id) if turno.id is not None else None

        with self._connect() as conn:
            if turno.id is None:
                max_ord = conn.execute("SELECT COALESCE(MAX(ordem), -1) FROM turnos").fetchone()[0]
                cur = conn.execute(
                    """
                    INSERT INTO turnos
                    (nome, ativo, dias_semana_json, aulas_por_dia, aulas_por_dia_mapa_json,
                     horarios_json, intervalo_apos_aula, duracao_intervalo, ordem)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        turno.nome.strip(),
                        1 if turno.ativo else 0,
                        json.dumps(dias_sorted),
                        int(turno.aulas_por_dia),
                        json.dumps(mapa_str),
                        json.dumps(turno.horarios),
                        int(turno.intervalo_apos_aula),
                        int(turno.duracao_intervalo),
                        max_ord + 1,
                    ),
                )
                saved_id = int(cur.lastrowid)
            else:
                conn.execute(
                    """
                    UPDATE turnos SET
                        nome = ?,
                        ativo = ?,
                        dias_semana_json = ?,
                        aulas_por_dia = ?,
                        aulas_por_dia_mapa_json = ?,
                        horarios_json = ?,
                        intervalo_apos_aula = ?,
                        duracao_intervalo = ?,
                        ordem = ?
                    WHERE id = ?
                    """,
                    (
                        turno.nome.strip(),
                        1 if turno.ativo else 0,
                        json.dumps(dias_sorted),
                        int(turno.aulas_por_dia),
                        json.dumps(mapa_str),
                        json.dumps(turno.horarios),
                        int(turno.intervalo_apos_aula),
                        int(turno.duracao_intervalo),
                        int(turno.ordem),
                        int(turno.id),
                    ),
                )
                saved_id = int(turno.id)

        if sincronizar_professores and anterior is not None:
            atualizado = self.get_turno(saved_id)
            if atualizado is not None:
                self._sync_professores_com_turno(anterior, atualizado)

        return saved_id

    def _sync_professores_com_turno(self, anterior: Turno, atualizado: Turno) -> None:
        if atualizado.id is None:
            return
        tid = atualizado.id
        profs = self.list_professores()
        for prof in profs:
            if tid not in prof.turnos_trabalho:
                continue
            disp_t = prof.disponibilidade.get(tid, {})
            pref_t = prof.preferencias.get(tid, {})
            novo_disp_t: dict[int, list[int]] = {}
            novo_pref_t: dict[int, list[int]] = {}
            mudou = False

            for dia in atualizado.dias_semana:
                novo_max = atualizado.aulas_no_dia(dia)
                antigo_max = anterior.aulas_no_dia(dia)
                aulas_atuais = [a for a in disp_t.get(dia, []) if 1 <= a <= novo_max]
                prefs_atuais = [a for a in pref_t.get(dia, []) if 1 <= a <= novo_max]

                if novo_max > antigo_max > 0 and len(disp_t.get(dia, [])) >= antigo_max:
                    extras = list(range(antigo_max + 1, novo_max + 1))
                    aulas_atuais = sorted(set(aulas_atuais + extras))
                    if len(pref_t.get(dia, [])) >= antigo_max:
                        prefs_atuais = sorted(set(prefs_atuais + extras))
                    mudou = True
                elif len(aulas_atuais) != len(disp_t.get(dia, [])) or len(prefs_atuais) != len(pref_t.get(dia, [])):
                    mudou = True

                if aulas_atuais:
                    novo_disp_t[dia] = aulas_atuais
                if prefs_atuais:
                    novo_pref_t[dia] = [a for a in prefs_atuais if a in aulas_atuais]

            if set(disp_t.keys()) != set(novo_disp_t.keys()):
                mudou = True
            if mudou:
                prof.disponibilidade[tid] = novo_disp_t
                if novo_pref_t:
                    prof.preferencias[tid] = novo_pref_t
                else:
                    prof.preferencias.pop(tid, None)
                self.save_professor(prof)

    def delete_turno(self, turno_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM turnos WHERE id = ?", (turno_id,))
            conn.execute("UPDATE turmas SET contraturno_id = NULL WHERE contraturno_id = ?", (turno_id,))
            profs = conn.execute(
                "SELECT id, turnos_trabalho_json, disponibilidade_json, preferencias_json, turnos_atuacao_permitidos_json FROM professores"
            ).fetchall()
            for row in profs:
                t_list = [int(t) for t in json.loads(row["turnos_trabalho_json"] or "[]") if int(t) != turno_id]
                t_perm = [int(t) for t in json.loads(row["turnos_atuacao_permitidos_json"] or "[]") if int(t) != turno_id]
                disp = json.loads(row["disponibilidade_json"] or "{}")
                disp.pop(str(turno_id), None)
                pref = json.loads(row["preferencias_json"] or "{}")
                pref.pop(str(turno_id), None)
                conn.execute(
                    """
                    UPDATE professores
                    SET turnos_trabalho_json = ?, disponibilidade_json = ?, preferencias_json = ?,
                        turnos_atuacao_permitidos_json = ?
                    WHERE id = ?
                    """,
                    (json.dumps(t_list), json.dumps(disp), json.dumps(pref), json.dumps(t_perm), row["id"]),
                )

    # ------------------------------------------------------------------
    # PROFESSORES
    # ------------------------------------------------------------------
    def list_professores(self, order_by: str = "ranking") -> list[Professor]:
        order_sql = (
            "ORDER BY ranking ASC, LOWER(nome) ASC, id ASC"
            if order_by == "ranking"
            else "ORDER BY LOWER(nome) ASC, ranking ASC, id ASC"
        )
        with self._connect() as conn:
            rows = conn.execute(f"SELECT * FROM professores {order_sql}").fetchall()
            return [self._row_to_professor(r) for r in rows]

    def get_professor(self, prof_id: int) -> Professor | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM professores WHERE id = ?", (prof_id,)).fetchone()
            return self._row_to_professor(row) if row else None

    @staticmethod
    def _parse_nested_slots(raw_json: str | None) -> dict[int, dict[int, list[int]]]:
        raw = json.loads(raw_json or "{}")
        out: dict[int, dict[int, list[int]]] = {}
        for t_key, d_map in raw.items():
            out[int(t_key)] = {
                int(d_k): sorted(set(int(a) for a in a_list))
                for d_k, a_list in d_map.items()
                if a_list
            }
        return out

    @staticmethod
    def _serialize_nested_slots(data: dict[int, dict[int, list[int]]]) -> str:
        serial: dict[str, dict[str, list[int]]] = {}
        for t_id, d_map in data.items():
            clean_days = {
                str(int(d)): sorted(set(int(a) for a in aulas))
                for d, aulas in d_map.items()
                if aulas
            }
            if clean_days:
                serial[str(int(t_id))] = clean_days
        return json.dumps(serial)

    @staticmethod
    def _parse_day_slots(raw_json: str | None) -> dict[int, list[int]]:
        raw = json.loads(raw_json or "{}")
        return {
            int(d_k): sorted(set(int(a) for a in a_list))
            for d_k, a_list in raw.items()
            if a_list
        }

    @staticmethod
    def _serialize_day_slots(data: dict[int, list[int]]) -> str:
        clean = {
            str(int(d)): sorted(set(int(a) for a in aulas))
            for d, aulas in data.items()
            if aulas
        }
        return json.dumps(clean)

    @classmethod
    def _row_to_professor(cls, row: sqlite3.Row) -> Professor:
        keys = set(row.keys())
        dias = [int(d) for d in json.loads(row["dias_trabalho_json"] or "[]")]
        turnos = [int(t) for t in json.loads(row["turnos_trabalho_json"] or "[]")]
        disp = cls._parse_nested_slots(row["disponibilidade_json"])
        pref = cls._parse_nested_slots(row["preferencias_json"] if "preferencias_json" in keys else "{}")
        ranking = clamp_ranking(row["ranking"] if "ranking" in keys else RANKING_PADRAO)
        max_dias = row["max_dias_atuacao"] if "max_dias_atuacao" in keys else None
        perfil = [int(x) for x in json.loads((row["perfil_turnos_dia_json"] if "perfil_turnos_dia_json" in keys else "[]") or "[]")]
        t_perm = [int(x) for x in json.loads((row["turnos_atuacao_permitidos_json"] if "turnos_atuacao_permitidos_json" in keys else "[]") or "[]")]
        return Professor(
            id=int(row["id"]),
            nome=str(row["nome"]),
            apelido=str(row["apelido"] or ""),
            carga_horaria=int(row["carga_horaria"]),
            cor=str(row["cor"] or "#2563EB"),
            ranking=ranking,
            dias_trabalho=sorted(set(dias)),
            turnos_trabalho=sorted(set(turnos)),
            disponibilidade=disp,
            preferencias=pref,
            max_dias_atuacao=int(max_dias) if max_dias is not None else None,
            perfil_turnos_dia=perfil,
            turnos_atuacao_permitidos=t_perm,
        )

    def save_professor(self, prof: Professor) -> int:
        dias_sorted = sorted(set(int(d) for d in prof.dias_trabalho))
        turnos_sorted = sorted(set(int(t) for t in prof.turnos_trabalho))
        disp_str = self._serialize_nested_slots(prof.disponibilidade)
        pref_str = self._serialize_nested_slots(prof.preferencias)
        rank = clamp_ranking(prof.ranking)
        max_dias = prof.max_dias_atuacao if (prof.max_dias_atuacao and 1 <= prof.max_dias_atuacao <= 7) else None
        perfil_str = json.dumps([max(1, int(x)) for x in prof.perfil_turnos_dia])
        t_perm_str = json.dumps(sorted(set(int(t) for t in prof.turnos_atuacao_permitidos)))

        with self._connect() as conn:
            if prof.id is None:
                cur = conn.execute(
                    """
                    INSERT INTO professores
                    (nome, apelido, carga_horaria, cor, ranking, dias_trabalho_json,
                     turnos_trabalho_json, disponibilidade_json, preferencias_json,
                     max_dias_atuacao, perfil_turnos_dia_json, turnos_atuacao_permitidos_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        prof.nome.strip(),
                        prof.apelido.strip(),
                        int(prof.carga_horaria),
                        prof.cor or "#2563EB",
                        rank,
                        json.dumps(dias_sorted),
                        json.dumps(turnos_sorted),
                        disp_str,
                        pref_str,
                        max_dias,
                        perfil_str,
                        t_perm_str,
                    ),
                )
                return int(cur.lastrowid)
            conn.execute(
                """
                UPDATE professores SET
                    nome = ?,
                    apelido = ?,
                    carga_horaria = ?,
                    cor = ?,
                    ranking = ?,
                    dias_trabalho_json = ?,
                    turnos_trabalho_json = ?,
                    disponibilidade_json = ?,
                    preferencias_json = ?,
                    max_dias_atuacao = ?,
                    perfil_turnos_dia_json = ?,
                    turnos_atuacao_permitidos_json = ?
                WHERE id = ?
                """,
                (
                    prof.nome.strip(),
                    prof.apelido.strip(),
                    int(prof.carga_horaria),
                    prof.cor or "#2563EB",
                    rank,
                    json.dumps(dias_sorted),
                    json.dumps(turnos_sorted),
                    disp_str,
                    pref_str,
                    max_dias,
                    perfil_str,
                    t_perm_str,
                    int(prof.id),
                ),
            )
            return int(prof.id)

    def delete_professor(self, prof_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM professores WHERE id = ?", (prof_id,))

    def aulas_atribuidas_por_professor(self, excluir_disc_id: int | None = None) -> dict[int, int]:
        with self._connect() as conn:
            if excluir_disc_id is not None:
                rows = conn.execute(
                    """
                    SELECT professor_id, COALESCE(SUM(aulas_semanais), 0) AS total
                    FROM turma_disciplinas
                    WHERE professor_id IS NOT NULL AND id != ?
                    GROUP BY professor_id
                    """,
                    (excluir_disc_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT professor_id, COALESCE(SUM(aulas_semanais), 0) AS total
                    FROM turma_disciplinas
                    WHERE professor_id IS NOT NULL
                    GROUP BY professor_id
                    """
                ).fetchall()
            return {int(r["professor_id"]): int(r["total"]) for r in rows}

    def proximo_ranking_livre(self) -> int:
        usados = {p.ranking for p in self.list_professores()}
        for r in range(1, 151):
            if r not in usados:
                return r
        return 150

    # ------------------------------------------------------------------
    # TURMAS & DISCIPLINAS
    # ------------------------------------------------------------------
    def list_turmas(self, turno_id: int | None = None) -> list[Turma]:
        with self._connect() as conn:
            if turno_id is not None:
                rows = conn.execute(
                    "SELECT * FROM turmas WHERE turno_id = ? ORDER BY ordem ASC, LOWER(nome) ASC",
                    (turno_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM turmas ORDER BY turno_id ASC, ordem ASC, LOWER(nome) ASC").fetchall()
            return [
                Turma(
                    id=int(r["id"]), nome=str(r["nome"]), turno_id=int(r["turno_id"]), ordem=int(r["ordem"]),
                    contraturno_id=r["contraturno_id"],
                )
                for r in rows
            ]

    def save_turma(self, turma: Turma) -> int:
        with self._connect() as conn:
            if turma.id is None:
                max_ord = conn.execute("SELECT COALESCE(MAX(ordem), -1) FROM turmas").fetchone()[0]
                cur = conn.execute(
                    "INSERT INTO turmas (nome, turno_id, ordem, contraturno_id) VALUES (?, ?, ?, ?)",
                    (turma.nome.strip(), int(turma.turno_id), max_ord + 1, turma.contraturno_id),
                )
                return int(cur.lastrowid)
            conn.execute(
                "UPDATE turmas SET nome = ?, turno_id = ?, ordem = ?, contraturno_id = ? WHERE id = ?",
                (turma.nome.strip(), int(turma.turno_id), int(turma.ordem), turma.contraturno_id, int(turma.id)),
            )
            # Aulas em um turno que a turma deixou de usar saem da grade.
            turnos = turma.turnos_ids()
            conn.execute(
                f"DELETE FROM horario_gerado WHERE turma_id = ? AND turno_id NOT IN ({','.join('?' * len(turnos))})",
                (int(turma.id), *turnos),
            )
            return int(turma.id)

    def delete_turma(self, turma_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM turmas WHERE id = ?", (turma_id,))

    def list_disciplinas(self, turma_id: int | None = None) -> list[TurmaDisciplina]:
        with self._connect() as conn:
            if turma_id is not None:
                rows = conn.execute(
                    "SELECT * FROM turma_disciplinas WHERE turma_id = ? ORDER BY LOWER(nome) ASC, id ASC",
                    (turma_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM turma_disciplinas ORDER BY turma_id ASC, id ASC").fetchall()
            return [self._row_to_disciplina(r) for r in rows]

    @classmethod
    def _row_to_disciplina(cls, r: sqlite3.Row) -> TurmaDisciplina:
        keys = set(r.keys())
        return TurmaDisciplina(
            id=int(r["id"]),
            turma_id=int(r["turma_id"]),
            nome=str(r["nome"]),
            aulas_semanais=int(r["aulas_semanais"]),
            professor_id=int(r["professor_id"]) if r["professor_id"] is not None else None,
            priorizar_geminacao=bool(r["priorizar_geminacao"]),
            max_aulas_dia=int(r["max_aulas_dia"]),
            cor=str(r["cor"] or ""),
            tem_horarios_especificos=bool(r["tem_horarios_especificos"]) if "tem_horarios_especificos" in keys else False,
            horarios_especificos=cls._parse_day_slots(
                r["horarios_especificos_json"] if "horarios_especificos_json" in keys else "{}"
            ),
            eh_aula_extra=bool(r["eh_aula_extra"]) if "eh_aula_extra" in keys else False,
            aulas_fora=int(r["aulas_fora"]) if "aulas_fora" in keys else 0,
        )

    def save_disciplina(self, disc: TurmaDisciplina) -> int:
        fora = max(0, min(int(disc.aulas_fora), int(disc.aulas_semanais)))
        hor_str = self._serialize_day_slots(disc.horarios_especificos)
        with self._connect() as conn:
            if disc.id is None:
                cur = conn.execute(
                    """
                    INSERT INTO turma_disciplinas
                    (turma_id, nome, aulas_semanais, professor_id, priorizar_geminacao, max_aulas_dia, cor,
                     tem_horarios_especificos, horarios_especificos_json, eh_aula_extra, aulas_fora)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(disc.turma_id),
                        disc.nome.strip(),
                        int(disc.aulas_semanais),
                        int(disc.professor_id) if disc.professor_id is not None else None,
                        1 if disc.priorizar_geminacao else 0,
                        int(disc.max_aulas_dia),
                        disc.cor or "",
                        1 if disc.tem_horarios_especificos else 0,
                        hor_str,
                        1 if disc.eh_aula_extra else 0,
                        fora,
                    ),
                )
                return int(cur.lastrowid)
            conn.execute(
                """
                UPDATE turma_disciplinas SET
                    turma_id = ?,
                    nome = ?,
                    aulas_semanais = ?,
                    professor_id = ?,
                    priorizar_geminacao = ?,
                    max_aulas_dia = ?,
                    cor = ?,
                    tem_horarios_especificos = ?,
                    horarios_especificos_json = ?,
                    eh_aula_extra = ?,
                    aulas_fora = ?
                WHERE id = ?
                """,
                (
                    int(disc.turma_id),
                    disc.nome.strip(),
                    int(disc.aulas_semanais),
                    int(disc.professor_id) if disc.professor_id is not None else None,
                    1 if disc.priorizar_geminacao else 0,
                    int(disc.max_aulas_dia),
                    disc.cor or "",
                    1 if disc.tem_horarios_especificos else 0,
                    hor_str,
                    1 if disc.eh_aula_extra else 0,
                    fora,
                    int(disc.id),
                ),
            )
            if fora:
                # Tira da grade já montada as aulas que passaram a ficar de fora (as fixadas por último).
                conn.execute(
                    "DELETE FROM horario_gerado WHERE id IN (SELECT id FROM horario_gerado WHERE disciplina_id = ? "
                    "ORDER BY fixo DESC, dia, aula LIMIT -1 OFFSET ?)",
                    (int(disc.id), int(disc.aulas_semanais) - fora),
                )
            self._sincronizar_professores_do_horario(conn, int(disc.id))
            return int(disc.id)

    def delete_disciplina(self, disc_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM turma_disciplinas WHERE id = ?", (disc_id,))

    # ------------------------------------------------------------------
    # HORÁRIO GERADO
    # ------------------------------------------------------------------
    def list_horario(self, turno_id: int | None = None) -> list[HorarioSlot]:
        with self._connect() as conn:
            if turno_id is not None:
                rows = conn.execute(
                    "SELECT * FROM horario_gerado WHERE turno_id = ? ORDER BY dia, aula, turma_id",
                    (turno_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM horario_gerado ORDER BY turno_id, dia, aula, turma_id"
                ).fetchall()
            return [
                HorarioSlot(
                    turno_id=int(r["turno_id"]),
                    turma_id=int(r["turma_id"]),
                    disciplina_id=int(r["disciplina_id"]),
                    professor_id=int(r["professor_id"]) if r["professor_id"] is not None else None,
                    dia=int(r["dia"]),
                    aula=int(r["aula"]),
                    fixo=bool(r["fixo"]),
                )
                for r in rows
            ]

    def replace_horario(self, slots: list[HorarioSlot], turno_ids: list[int] | None = None) -> None:
        with self._connect() as conn:
            if turno_ids is None:
                conn.execute("DELETE FROM horario_gerado")
            else:
                for tid in turno_ids:
                    conn.execute("DELETE FROM horario_gerado WHERE turno_id = ?", (tid,))
            conn.executemany(
                """
                INSERT INTO horario_gerado
                (turno_id, turma_id, disciplina_id, professor_id, dia, aula, fixo)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (s.turno_id, s.turma_id, s.disciplina_id, s.professor_id, s.dia, s.aula, 1 if s.fixo else 0)
                    for s in slots
                ],
            )

    def clear_horario(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM horario_gerado")

    def clear_cadastros_academicos(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                DELETE FROM horario_gerado;
                DELETE FROM turma_disciplinas;
                DELETE FROM turmas;
                DELETE FROM professores;
                """
            )

    # ------------------------------------------------------------------
    # MATRIZES CURRICULARES (ficam guardadas mesmo ao criar um novo projeto)
    # ------------------------------------------------------------------
    def excluir_matriz(self, nome: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM matrizes WHERE nome = ?", (nome,))

    def cortar_aulas_excedentes(self, disc_id: int, limite: int) -> None:
        """Tira da grade as aulas além do limite, deixando as fixadas por último."""
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM horario_gerado WHERE id IN (SELECT id FROM horario_gerado WHERE disciplina_id = ? "
                "ORDER BY fixo DESC, dia, aula LIMIT -1 OFFSET ?)",
                (int(disc_id), int(limite)),
            )

    def salvar_matriz(self, matriz: Matriz) -> None:
        """Grava a matriz; enviar de novo o mesmo curso substitui a anterior."""
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO matrizes (nome, dados_json) VALUES (?, ?)",
                (matriz.nome, json.dumps(asdict(matriz), ensure_ascii=False)),
            )

    def list_matrizes(self) -> list[Matriz]:
        with self._connect() as conn:
            rows = conn.execute("SELECT dados_json FROM matrizes ORDER BY LOWER(nome)").fetchall()
        matrizes = []
        for row in rows:
            dados = json.loads(row["dados_json"])
            dados["componentes"] = [(nome, list(aulas)) for nome, aulas in dados["componentes"]]
            matrizes.append(Matriz(**dados))
        return matrizes

    # ------------------------------------------------------------------
    # BACKUP / RESTAURAÇÃO JSON E NOVO PROJETO / DADOS EXEMPLO
    # ------------------------------------------------------------------
    def reset_project(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                DELETE FROM horario_gerado;
                DELETE FROM turma_disciplinas;
                DELETE FROM turmas;
                DELETE FROM professores;
                DELETE FROM turnos;
                DELETE FROM escola;
                """
            )
        self._ensure_defaults()

    @property
    def pasta_copias(self) -> Path:
        # Só o banco real do usuário grava na pasta do programa; bancos de teste ficam isolados.
        if self.db_path == default_db_path():
            return pasta_do_programa() / "Copias de Seguranca"
        return self.db_path.parent / "copias"

    def listar_copias(self) -> list[Path]:
        """Cópias disponíveis, da mais nova para a mais antiga (inclui as dos locais antigos)."""
        antigas = self.db_path.parent
        arquivos = [
            *self.pasta_copias.glob("*.json"),
            *(antigas / "copias").glob("*.json"),
            *antigas.glob("antes_de_*.json"),
        ]
        return sorted(set(arquivos), key=lambda p: p.stat().st_mtime, reverse=True)

    def salvar_copia_seguranca(self, motivo: str) -> Path | None:
        """Guarda os dados atuais antes de uma ação que os apaga ou refaz.

        Retorna None quando ainda não há nada cadastrado para perder.
        """
        if not (self.list_professores() or self.list_turmas()):
            return None
        self.pasta_copias.mkdir(parents=True, exist_ok=True)
        destino = self.pasta_copias / f"{motivo}_{datetime.now():%Y-%m-%d_%H-%M-%S-%f}.json"
        self.export_backup_json(destino)
        return destino

    def export_backup_json(self, path: str | Path) -> None:
        escola = self.get_escola()
        payload = {
            "versao": "3.0",
            "escola": {
                "nome": escola.nome,
                "ano_letivo": escola.ano_letivo,
                "cidade": escola.cidade,
                "nivel_ensino": escola.nivel_ensino,
            },
            "turnos": [
                {
                    "id": t.id,
                    "nome": t.nome,
                    "ativo": t.ativo,
                    "dias_semana": t.dias_semana,
                    "aulas_por_dia": t.aulas_por_dia,
                    "aulas_por_dia_mapa": t.aulas_por_dia_mapa,
                    "horarios": t.horarios,
                    "intervalo_apos_aula": t.intervalo_apos_aula,
                    "duracao_intervalo": t.duracao_intervalo,
                    "ordem": t.ordem,
                }
                for t in self.list_turnos()
            ],
            "professores": [
                {
                    "id": p.id,
                    "nome": p.nome,
                    "apelido": p.apelido,
                    "carga_horaria": p.carga_horaria,
                    "cor": p.cor,
                    "ranking": p.ranking,
                    "dias_trabalho": p.dias_trabalho,
                    "turnos_trabalho": p.turnos_trabalho,
                    "disponibilidade": p.disponibilidade,
                    "preferencias": p.preferencias,
                    "max_dias_atuacao": p.max_dias_atuacao,
                    "perfil_turnos_dia": p.perfil_turnos_dia,
                    "turnos_atuacao_permitidos": p.turnos_atuacao_permitidos,
                }
                for p in self.list_professores()
            ],
            "turmas": [
                {"id": tm.id, "nome": tm.nome, "turno_id": tm.turno_id, "ordem": tm.ordem,
                 "contraturno_id": tm.contraturno_id}
                for tm in self.list_turmas()
            ],
            "turma_disciplinas": [
                {
                    "id": d.id,
                    "turma_id": d.turma_id,
                    "nome": d.nome,
                    "aulas_semanais": d.aulas_semanais,
                    "professor_id": d.professor_id,
                    "priorizar_geminacao": d.priorizar_geminacao,
                    "max_aulas_dia": d.max_aulas_dia,
                    "cor": d.cor,
                    "tem_horarios_especificos": d.tem_horarios_especificos,
                    "horarios_especificos": d.horarios_especificos,
                    "eh_aula_extra": d.eh_aula_extra,
                    "aulas_fora": d.aulas_fora,
                }
                for d in self.list_disciplinas()
            ],
            "matrizes": [asdict(m) for m in self.list_matrizes()],
            "horario_gerado": [
                {
                    "turno_id": s.turno_id,
                    "turma_id": s.turma_id,
                    "disciplina_id": s.disciplina_id,
                    "professor_id": s.professor_id,
                    "dia": s.dia,
                    "aula": s.aula,
                    "fixo": s.fixo,
                }
                for s in self.list_horario()
            ],
        }
        Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def import_backup_json(self, path: str | Path) -> None:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            raise ValueError("O arquivo está danificado ou não foi gerado pelo CEEP Horário.") from exc
        listas = ("turnos", "professores", "turmas", "turma_disciplinas", "horario_gerado")
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("escola"), dict)
            or not all(isinstance(data.get(k), list) for k in listas)
            or not data["turnos"]
        ):
            raise ValueError("O arquivo não contém os dados completos do CEEP Horário.")

        # Tudo numa única transação: se algo falhar, os dados atuais são mantidos.
        # (executescript não serve aqui, pois confirma as exclusões imediatamente.)
        with self._connect() as conn:
            for tabela in ("horario_gerado", "turma_disciplinas", "turmas", "professores", "turnos", "escola"):
                conn.execute(f"DELETE FROM {tabela}")
            # Arquivos antigos não têm matrizes: nesse caso as atuais são mantidas.
            for m in data.get("matrizes", []):
                matriz = Matriz(**m)
                conn.execute(
                    "INSERT OR REPLACE INTO matrizes (nome, dados_json) VALUES (?, ?)",
                    (matriz.nome, json.dumps(asdict(matriz), ensure_ascii=False)),
                )
            esc = data.get("escola", {})
            conn.execute(
                "INSERT INTO escola (id, nome, ano_letivo, cidade, nivel_ensino) VALUES (1, ?, ?, ?, ?)",
                (
                    esc.get("nome", "CEEP"),
                    esc.get("ano_letivo", "2026"),
                    esc.get("cidade", ""),
                    esc.get("nivel_ensino", "Ensino Médio"),
                ),
            )
            for t in data.get("turnos", []):
                conn.execute(
                    """
                    INSERT INTO turnos
                    (id, nome, ativo, dias_semana_json, aulas_por_dia, aulas_por_dia_mapa_json,
                     horarios_json, intervalo_apos_aula, duracao_intervalo, ordem)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        t["id"],
                        t["nome"],
                        1 if t.get("ativo", True) else 0,
                        json.dumps(t.get("dias_semana", [0, 1, 2, 3, 4])),
                        int(t.get("aulas_por_dia", 5)),
                        json.dumps({str(k): int(v) for k, v in t.get("aulas_por_dia_mapa", {}).items()}),
                        json.dumps(t.get("horarios", [])),
                        int(t.get("intervalo_apos_aula", 3)),
                        int(t.get("duracao_intervalo", 20)),
                        int(t.get("ordem", 0)),
                    ),
                )
            for p in data.get("professores", []):
                disp_raw = p.get("disponibilidade", {})
                disp_clean = {
                    str(tk): {str(dk): [int(a) for a in av] for dk, av in dm.items()}
                    for tk, dm in disp_raw.items()
                }
                pref_raw = p.get("preferencias", {})
                pref_clean = {
                    str(tk): {str(dk): [int(a) for a in av] for dk, av in dm.items()}
                    for tk, dm in pref_raw.items()
                }
                conn.execute(
                    """
                    INSERT INTO professores
                    (id, nome, apelido, carga_horaria, cor, ranking, dias_trabalho_json,
                     turnos_trabalho_json, disponibilidade_json, preferencias_json,
                     max_dias_atuacao, perfil_turnos_dia_json, turnos_atuacao_permitidos_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        p["id"],
                        p["nome"],
                        p.get("apelido", ""),
                        int(p.get("carga_horaria", 20)),
                        p.get("cor", "#2563EB"),
                        clamp_ranking(p.get("ranking", RANKING_PADRAO)),
                        json.dumps(p.get("dias_trabalho", [0, 1, 2, 3, 4])),
                        json.dumps(p.get("turnos_trabalho", [])),
                        json.dumps(disp_clean),
                        json.dumps(pref_clean),
                        p.get("max_dias_atuacao"),
                        json.dumps(p.get("perfil_turnos_dia", [])),
                        json.dumps(p.get("turnos_atuacao_permitidos", [])),
                    ),
                )
            for tm in data.get("turmas", []):
                conn.execute(
                    "INSERT INTO turmas (id, nome, turno_id, ordem, contraturno_id) VALUES (?, ?, ?, ?, ?)",
                    (tm["id"], tm["nome"], tm["turno_id"], int(tm.get("ordem", 0)), tm.get("contraturno_id")),
                )
            for d in data.get("turma_disciplinas", []):
                hor_raw = d.get("horarios_especificos", {})
                hor_clean = {str(k): [int(a) for a in v] for k, v in hor_raw.items()}
                conn.execute(
                    """
                    INSERT INTO turma_disciplinas
                    (id, turma_id, nome, aulas_semanais, professor_id, priorizar_geminacao, max_aulas_dia, cor,
                     tem_horarios_especificos, horarios_especificos_json, eh_aula_extra, aulas_fora)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        d["id"],
                        d["turma_id"],
                        d["nome"],
                        int(d.get("aulas_semanais", 2)),
                        d.get("professor_id"),
                        1 if d.get("priorizar_geminacao", True) else 0,
                        int(d.get("max_aulas_dia", 2)),
                        d.get("cor", ""),
                        1 if d.get("tem_horarios_especificos", False) else 0,
                        json.dumps(hor_clean),
                        1 if d.get("eh_aula_extra", False) else 0,
                        int(d.get("aulas_fora", 0)),
                    ),
                )
            for s in data.get("horario_gerado", []):
                conn.execute(
                    """
                    INSERT INTO horario_gerado
                    (turno_id, turma_id, disciplina_id, professor_id, dia, aula, fixo)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        s["turno_id"],
                        s["turma_id"],
                        s["disciplina_id"],
                        s["professor_id"],
                        s["dia"],
                        s["aula"],
                        1 if s.get("fixo", False) else 0,
                    ),
                )

    def load_sample_ceep_data(self) -> None:
        """Carrega cenário realista completo de um CEEP com 3 turnos individualizados e ranking 1..10."""
        with self._connect() as conn:
            conn.executescript(
                """
                DELETE FROM horario_gerado;
                DELETE FROM turma_disciplinas;
                DELETE FROM turmas;
                DELETE FROM professores;
                DELETE FROM turnos;
                DELETE FROM escola;
                """
            )

        self.save_escola(
            Escola(
                nome="CEEP — Centro Estadual de Educação Profissional",
                ano_letivo="2026",
                cidade="Exemplo Demonstrativo",
                nivel_ensino="Ensino Médio",
            )
        )

        t_mat_id = self.save_turno(
            Turno(
                id=None,
                nome="Matutino",
                ativo=True,
                dias_semana=[0, 1, 2, 3, 4],
                aulas_por_dia=5,
                horarios=gerar_horarios_turno(5, "07:30", 50, 3, 20),
                intervalo_apos_aula=3,
                duracao_intervalo=20,
            ),
            sincronizar_professores=False,
        )
        t_vesp_id = self.save_turno(
            Turno(
                id=None,
                nome="Vespertino",
                ativo=True,
                dias_semana=[0, 1, 2, 3, 4],
                aulas_por_dia=5,
                horarios=gerar_horarios_turno(5, "13:00", 50, 3, 20),
                intervalo_apos_aula=3,
                duracao_intervalo=20,
            ),
            sincronizar_professores=False,
        )
        t_not_id = self.save_turno(
            Turno(
                id=None,
                nome="Noturno",
                ativo=True,
                dias_semana=[0, 1, 2, 3, 4],
                aulas_por_dia=4,
                horarios=gerar_horarios_turno(4, "19:00", 45, 2, 15),
                intervalo_apos_aula=2,
                duracao_intervalo=15,
            ),
            sincronizar_professores=False,
        )

        def mk_disp(turno_specs: list[tuple[int, list[int], int]]) -> dict[int, dict[int, list[int]]]:
            res: dict[int, dict[int, list[int]]] = {}
            for tid, dias, qtd in turno_specs:
                res[tid] = {d: list(range(1, qtd + 1)) for d in dias}
            return res

        profs_spec = [
            ("Ana Paula Silva", "Ana Paula", 20, 1, [0, 1, 2, 3, 4], [t_mat_id, t_vesp_id], mk_disp([(t_mat_id, [0, 1, 2, 3, 4], 5), (t_vesp_id, [0, 1, 2, 3, 4], 5)]), mk_disp([(t_mat_id, [0, 1, 2], 5), (t_vesp_id, [0, 1, 2], 5)])),
            ("Carlos Eduardo Mendes", "Carlos Ed.", 20, 2, [0, 1, 2, 3, 4], [t_mat_id, t_vesp_id], mk_disp([(t_mat_id, [0, 1, 2, 3, 4], 5), (t_vesp_id, [0, 1, 2, 3, 4], 5)]), mk_disp([(t_mat_id, [0, 2, 4], 5), (t_vesp_id, [1, 3], 5)])),
            ("Diego Nascimento", "Diego N.", 16, 3, [0, 1, 2, 3, 4], [t_mat_id, t_not_id], mk_disp([(t_mat_id, [0, 1, 2, 3, 4], 5), (t_not_id, [0, 1, 2, 3, 4], 4)]), mk_disp([(t_mat_id, [1, 2, 3], 5), (t_not_id, [0, 1], 4)])),
            ("Marcos Vinícius", "Marcos V.", 18, 4, [0, 1, 2, 3, 4], [t_mat_id, t_vesp_id, t_not_id], mk_disp([(t_mat_id, [0, 1, 2, 3, 4], 5), (t_vesp_id, [0, 1, 2, 3, 4], 5), (t_not_id, [0, 1, 2, 3, 4], 4)]), mk_disp([(t_mat_id, [0, 1, 3], 5)])),
            ("Juliana Ferreira", "Juliana", 16, 5, [0, 1, 2, 3, 4], [t_mat_id, t_vesp_id], mk_disp([(t_mat_id, [0, 1, 2, 3, 4], 5), (t_vesp_id, [1, 2, 3, 4], 5)]), {}),
            ("Roberto Almeida", "Roberto", 18, 6, [0, 1, 2, 3, 4], [t_mat_id, t_vesp_id, t_not_id], mk_disp([(t_mat_id, [0, 1, 2, 3], 5), (t_vesp_id, [0, 1, 2, 3, 4], 5), (t_not_id, [0, 1, 2, 3, 4], 4)]), {}),
            ("Patrícia Oliveira", "Patrícia", 16, 7, [0, 1, 2, 3, 4], [t_mat_id, t_vesp_id], mk_disp([(t_mat_id, [0, 1, 2, 3, 4], 5), (t_vesp_id, [0, 1, 2, 3, 4], 5)]), {}),
            ("Luciana Ribeiro", "Luciana", 16, 8, [0, 1, 2, 3, 4], [t_vesp_id, t_not_id], mk_disp([(t_vesp_id, [0, 1, 2, 3, 4], 5), (t_not_id, [0, 1, 2, 3, 4], 4)]), {}),
            ("Fernanda Costa", "Fernanda", 16, 9, [0, 1, 2, 3, 4], [t_mat_id, t_not_id], mk_disp([(t_mat_id, [0, 1, 2, 3, 4], 5), (t_not_id, [0, 1, 2, 3, 4], 4)]), {}),
            ("Rafael Torres", "Rafael T.", 16, 10, [0, 1, 2, 3, 4], [t_mat_id, t_vesp_id, t_not_id], mk_disp([(t_mat_id, [0, 1, 2, 3, 4], 5), (t_vesp_id, [0, 1, 2, 3, 4], 5), (t_not_id, [0, 1, 2, 3, 4], 4)]), {}),
        ]

        p_ids: dict[str, int] = {}
        for idx, (nome, apelido, ch, rank, dias, trns, disp, pref) in enumerate(profs_spec):
            pid = self.save_professor(
                Professor(
                    id=None,
                    nome=nome,
                    apelido=apelido,
                    carga_horaria=ch,
                    cor=PALETA_CORES[idx % len(PALETA_CORES)],
                    ranking=rank,
                    dias_trabalho=dias,
                    turnos_trabalho=trns,
                    disponibilidade=disp,
                    preferencias=pref,
                )
            )
            p_ids[apelido] = pid

        t1a = self.save_turma(Turma(id=None, nome="1º Ano A — Informática", turno_id=t_mat_id))
        t2a = self.save_turma(Turma(id=None, nome="2º Ano A — Informática", turno_id=t_mat_id))
        t1b = self.save_turma(Turma(id=None, nome="1º Ano B — Administração", turno_id=t_vesp_id))
        t2b = self.save_turma(Turma(id=None, nome="2º Ano B — Enfermagem", turno_id=t_vesp_id))
        tn1 = self.save_turma(Turma(id=None, nome="Subsequente — Técnico em Redes", turno_id=t_not_id))

        matriz = [
            (t1a, "Língua Portuguesa", 4, "Ana Paula"),
            (t1a, "Matemática", 4, "Carlos Ed."),
            (t1a, "Lógica de Programação", 4, "Diego N."),
            (t1a, "Sistemas Operacionais", 3, "Marcos V."),
            (t1a, "Física", 2, "Roberto"),
            (t1a, "Química", 2, "Juliana"),
            (t1a, "História", 2, "Fernanda"),
            (t1a, "Inglês Técnico", 2, "Patrícia"),
            (t1a, "Educação Física", 2, "Rafael T."),
            (t2a, "Língua Portuguesa", 4, "Ana Paula"),
            (t2a, "Matemática", 4, "Carlos Ed."),
            (t2a, "Banco de Dados", 4, "Diego N."),
            (t2a, "Desenvolvimento Web", 4, "Marcos V."),
            (t2a, "Física", 2, "Roberto"),
            (t2a, "Biologia", 2, "Juliana"),
            (t2a, "Sociologia", 2, "Fernanda"),
            (t2a, "Inglês Técnico", 1, "Patrícia"),
            (t2a, "Projeto Integrador", 2, "Rafael T."),
            (t1b, "Língua Portuguesa", 4, "Ana Paula"),
            (t1b, "Matemática Financeira", 4, "Carlos Ed."),
            (t1b, "Gestão Empresarial", 4, "Luciana"),
            (t1b, "Contabilidade Básica", 3, "Roberto"),
            (t1b, "Informática Aplicada", 2, "Marcos V."),
            (t1b, "Direito Empresarial", 2, "Patrícia"),
            (t1b, "Marketing", 2, "Juliana"),
            (t1b, "Ética Profissional", 2, "Luciana"),
            (t1b, "Empreendedorismo", 2, "Rafael T."),
            (t2b, "Língua Portuguesa", 3, "Ana Paula"),
            (t2b, "Matemática Aplicada", 3, "Carlos Ed."),
            (t2b, "Anatomia e Fisiologia", 4, "Juliana"),
            (t2b, "Fundamentos de Enfermagem", 4, "Patrícia"),
            (t2b, "Saúde Coletiva", 3, "Luciana"),
            (t2b, "Farmacologia", 2, "Roberto"),
            (t2b, "Bioética", 2, "Luciana"),
            (t2b, "Informática em Saúde", 2, "Marcos V."),
            (t2b, "Primeiros Socorros", 2, "Rafael T."),
            (tn1, "Arquitetura de Redes", 4, "Diego N."),
            (tn1, "Segurança da Informação", 4, "Marcos V."),
            (tn1, "Servidores Linux", 4, "Roberto"),
            (tn1, "Cabeamento Estruturado", 4, "Rafael T."),
            (tn1, "Gestão de Projetos de TI", 2, "Luciana"),
            (tn1, "Comunicação Técnica", 2, "Fernanda"),
        ]

        for turma_id, disc_nome, aulas, prof_apelido in matriz:
            self.save_disciplina(
                TurmaDisciplina(
                    id=None,
                    turma_id=turma_id,
                    nome=disc_nome,
                    aulas_semanais=aulas,
                    professor_id=p_ids[prof_apelido],
                    priorizar_geminacao=(aulas >= 2),
                    max_aulas_dia=2,
                )
            )
