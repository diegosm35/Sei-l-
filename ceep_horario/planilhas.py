"""Planilhas-modelo de Excel (professores e turmas) e sua importação.

Ao contrário da importação por IA, aqui as colunas são fixas. A planilha inteira é
conferida antes de gravar: havendo qualquer erro, nada é alterado.
"""

from __future__ import annotations

import unicodedata
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from ceep_horario.constants import DIAS_SEMANA, bncc_por_nivel, proxima_cor
from ceep_horario.database import Database
from ceep_horario.formulario import P_APELIDO, P_AULAS, P_DIAS, P_NOME, P_PREFERIDOS, P_TURNOS
from ceep_horario.models import RANKING_MAX, RANKING_MIN, Professor, Turma, TurmaDisciplina, Turno

ABA_PROFESSORES = "Professores"
ABA_TURMAS = "Turmas"

# Depois destas vêm uma coluna para cada turno e para cada dia, marcadas com X.
COLUNAS_PROFESSORES = ["Nome", "Apelido", "Aulas por semana", "Ranking"]
# Depois destas vem uma coluna por disciplina; a célula é o número de aulas na semana.
COLUNAS_TURMAS = ["Turma", "Turno"]
_COLUNAS_LIVRES = 25  # colunas sem nome, para o usuário digitar outras disciplinas

_LINHAS_COM_LISTA = 500


class ErroPlanilha(ValueError):
    """Problemas encontrados na planilha; a mensagem é mostrada ao usuário."""


# ----------------------------------------------------------------------
# GERAÇÃO DOS MODELOS
# ----------------------------------------------------------------------
def _novo_modelo(aba: str, colunas: list[str], larguras: list[int], instrucoes: list[str]) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = aba
    for i, (titulo, largura) in enumerate(zip(colunas, larguras), start=1):
        celula = ws.cell(row=1, column=i, value=titulo)
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor="1E3A8A")
        celula.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[celula.column_letter].width = largura
    ws.freeze_panes = "A2"

    ajuda = wb.create_sheet("Instruções")
    ajuda.column_dimensions["A"].width = 110
    for linha, texto in enumerate(instrucoes, start=1):
        celula = ajuda.cell(row=linha, column=1, value=texto)
        celula.alignment = Alignment(wrap_text=True, vertical="top")
    return wb


def _lista_suspensa(wb: Workbook, aba: str, coluna: str, opcoes: list[str]) -> None:
    """Lista suspensa lida de uma aba oculta (sem o limite de 255 caracteres do Excel)."""
    if not opcoes:
        return
    listas = wb["Listas"] if "Listas" in wb.sheetnames else wb.create_sheet("Listas")
    listas.sheet_state = "hidden"
    indice = 1 if listas["A1"].value is None else listas.max_column + 1
    for linha, opcao in enumerate(opcoes, start=1):
        listas.cell(row=linha, column=indice, value=opcao)
    letra = get_column_letter(indice)
    dv = DataValidation(type="list", formula1=f"Listas!${letra}$1:${letra}${len(opcoes)}", allow_blank=True)
    dv.add(f"{coluna}2:{coluna}{_LINHAS_COM_LISTA}")
    wb[aba].add_data_validation(dv)


def _nomes_turnos(db: Database) -> list[str]:
    return [t.nome for t in db.list_turnos(only_active=True)]


def gerar_modelo_professores(db: Database, path: str | Path) -> None:
    ativos = db.list_turnos(only_active=True)
    turnos = [t.nome for t in ativos]
    dias = [curto for i, _, curto in DIAS_SEMANA if any(i in t.dias_semana for t in ativos)]
    wb = _novo_modelo(
        ABA_PROFESSORES,
        COLUNAS_PROFESSORES + turnos + dias,
        [38, 18, 20, 12] + [14] * len(turnos) + [7] * len(dias),
        [
            "Preencha a aba 'Professores', um professor por linha.",
            "Para enviar: aba 2. Professores > Importar Excel / PDF com IA > Enviar Planilha Preenchida.",
            "Nome: obrigatório. É por ele que o programa reconhece um professor já cadastrado.",
            "Apelido: nome curto que aparece no horário.",
            "Aulas por semana: número inteiro. Obrigatório para professor novo.",
            f"Ranking: de {RANKING_MIN} (maior prioridade) a {RANKING_MAX}. Vazio = próximo livre.",
            f"Turnos ({', '.join(turnos)}): marque X em cada turno em que o professor trabalha.",
            f"Dias ({', '.join(dias)}): marque X em cada dia em que o professor pode vir.",
            "Professor novo sem nenhum X: todos os turnos ativos e Seg a Sex.",
            "Professor já cadastrado: só o que for preenchido é alterado. Se marcar turnos ou dias, marque todos os dele.",
        ],
    )
    ws = wb[ABA_PROFESSORES]
    for i in range(len(COLUNAS_PROFESSORES) + 1, len(COLUNAS_PROFESSORES) + len(turnos) + len(dias) + 1):
        _lista_suspensa_marcar(ws, get_column_letter(i))
    wb.save(str(path))


def _lista_suspensa_marcar(ws, letra: str) -> None:
    dv = DataValidation(type="list", formula1='"X"', allow_blank=True)
    dv.add(f"{letra}2:{letra}{_LINHAS_COM_LISTA}")
    ws.add_data_validation(dv)
    ws.column_dimensions[letra].alignment = Alignment(horizontal="center")


def gerar_modelo_turmas(db: Database, path: str | Path) -> None:
    turnos = _nomes_turnos(db)

    # Disciplinas já cadastradas e as da BNCC do nível da escola, sem repetir.
    disciplinas: dict[str, str] = {}
    cadastradas = [d.nome for d in db.list_disciplinas()]
    bncc = [nome for nome, _ in bncc_por_nivel(db.get_escola().nivel_ensino)]
    for nome in bncc + cadastradas:
        disciplinas.setdefault(_norm(nome), nome)
    nomes = list(disciplinas.values())

    wb = _novo_modelo(
        ABA_TURMAS,
        COLUNAS_TURMAS + nomes + [""] * _COLUNAS_LIVRES,
        [22, 16] + [18] * (len(nomes) + _COLUNAS_LIVRES),
        [
            "Preencha a aba 'Turmas': UMA LINHA POR TURMA.",
            "Turma e Turno: o nome da turma e o turno em que ela estuda.",
            "Para enviar: aba 3. Turmas e Disciplinas > Importar Excel / PDF com IA > Enviar Planilha Preenchida.",
            "Em cada coluna de disciplina, digite quantas aulas por semana a turma tem. Deixe vazio se não tiver.",
            "Falta uma disciplina? Escreva o nome dela na primeira linha, numa das colunas vazias à direita.",
            "Colunas que você não usar podem ficar como estão.",
            "O professor de cada disciplina é escolhido no programa, na aba 3. Turmas e Disciplinas.",
            "Disciplina que já existe na turma é atualizada; nada é apagado.",
            f"Turnos ativos hoje: {', '.join(turnos)}.",
        ],
    )
    ws = wb[ABA_TURMAS]
    ws.freeze_panes = "C2"
    _lista_suspensa(wb, ABA_TURMAS, "B", turnos)
    ultima = get_column_letter(len(COLUNAS_TURMAS) + len(nomes) + _COLUNAS_LIVRES)
    numeros = DataValidation(
        type="whole", operator="between", formula1="1", formula2="40", allow_blank=True,
        showErrorMessage=True, error="Digite o número de aulas por semana (1 a 40).",
    )
    numeros.add(f"C2:{ultima}{_LINHAS_COM_LISTA}")
    ws.add_data_validation(numeros)
    wb.save(str(path))


# ----------------------------------------------------------------------
# LEITURA
# ----------------------------------------------------------------------
def _norm(texto: object) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    return " ".join("".join(c for c in base if not unicodedata.combining(c)).lower().split())


def _texto(valor: object) -> str:
    return " ".join(str(valor).split()) if valor is not None else ""


def _inteiro(valor: str, linha: int, coluna: str, minimo: int, maximo: int, erros: list[str]) -> int | None:
    if not valor:
        return None
    try:
        numero = float(valor.replace(",", "."))
    except ValueError:
        numero = None
    if numero is None or not numero.is_integer() or not minimo <= numero <= maximo:
        erros.append(f"Linha {linha}: '{coluna}' deve ser um número inteiro de {minimo} a {maximo}.")
        return None
    return int(numero)


def eh_modelo(path: str | Path) -> bool:
    """Indica se o arquivo é uma planilha-modelo do CEEP Horário."""
    if Path(path).suffix.lower() != ".xlsx":
        return False
    try:
        wb = load_workbook(str(path), read_only=True)
    except Exception:
        return False
    try:
        abas = set(wb.sheetnames)
        respostas = any(
            _eh_respostas([_texto(v) for v in next(ws.iter_rows(values_only=True), ())]) for ws in wb.worksheets
        )
    finally:
        wb.close()
    return respostas or "Instruções" in abas and bool(abas & {ABA_PROFESSORES, ABA_TURMAS})


def _eh_respostas(cabecalho: list[str]) -> bool:
    """Planilha de respostas do Formulário do Google."""
    titulos = {_norm(c) for c in cabecalho}
    return {_norm(P_NOME), _norm(P_APELIDO), _norm(P_TURNOS), _norm(P_DIAS)} <= titulos


def _ler_respostas(path: str | Path) -> tuple[list[str], list[tuple[int, list[str]]], dict[str, set[int]]] | None:
    """Converte as respostas do formulário nas linhas do modelo de professores."""
    try:
        wb = load_workbook(str(path), data_only=True)
    except Exception:
        return None
    for ws in wb.worksheets:
        linhas = ws.iter_rows(values_only=True)
        cabecalho = [_texto(v) for v in next(linhas, ())]
        if not _eh_respostas(cabecalho):
            continue
        posicao = {_norm(c): i for i, c in enumerate(cabecalho)}
        dias_por_nome = _mapa_dias()
        respostas: dict[str, tuple[int, dict[str, str]]] = {}
        for numero, linha in enumerate(linhas, start=2):
            r = {
                p: _texto(linha[posicao[_norm(p)]]) if posicao.get(_norm(p), len(linha)) < len(linha) else ""
                for p in (P_NOME, P_APELIDO, P_AULAS, P_TURNOS, P_DIAS, P_PREFERIDOS)
            }
            if any(r.values()):
                # Quem respondeu duas vezes vale a resposta mais nova.
                respostas[_norm(r[P_NOME]) or f"linha {numero}"] = (numero, r)
        if not respostas:
            raise ErroPlanilha("O formulário ainda não tem respostas.")

        def lista(texto: str) -> list[str]:
            return [parte.strip() for parte in texto.split(",") if parte.strip()]

        colunas: dict[str, str] = {}
        for _, r in respostas.values():
            for nome in lista(r[P_TURNOS]) + lista(r[P_DIAS]):
                colunas.setdefault(_norm(nome), nome)
        dados = []
        preferidos: dict[str, set[int]] = {}
        for chave, (numero, r) in respostas.items():
            marcados = {_norm(n) for n in lista(r[P_TURNOS]) + lista(r[P_DIAS])}
            dados.append((numero, [r[P_NOME], r[P_APELIDO], r[P_AULAS], ""] + ["X" if c in marcados else "" for c in colunas]))
            preferidos[chave] = {dias_por_nome[_norm(d)] for d in lista(r[P_PREFERIDOS]) if _norm(d) in dias_por_nome}
        return COLUNAS_PROFESSORES + list(colunas.values()), dados, preferidos
    return None


def _marcar_preferencias(db: Database, preferidos: dict[str, set[int]]) -> None:
    for prof in db.list_professores():
        dias = preferidos.get(_norm(prof.nome))
        if dias:
            prof.preferencias = {
                turno: {d: list(aulas) for d, aulas in mapa.items() if d in dias and aulas}
                for turno, mapa in prof.disponibilidade.items()
            }
            db.save_professor(prof)


def _ler_linhas(path: str | Path) -> tuple[str, list[str], list[tuple[int, list[str]]]]:
    try:
        wb = load_workbook(str(path), data_only=True)
    except Exception as exc:
        raise ErroPlanilha("Não foi possível abrir o arquivo. Use uma planilha .xlsx gerada pelo modelo.") from exc

    for aba, colunas in ((ABA_PROFESSORES, COLUNAS_PROFESSORES), (ABA_TURMAS, COLUNAS_TURMAS)):
        if aba not in wb.sheetnames:
            continue
        linhas = wb[aba].iter_rows(values_only=True)
        cabecalho = [_texto(v) for v in next(linhas, ())]
        antigo = aba == ABA_TURMAS and [_norm(c) for c in cabecalho[2:3]] == ["disciplina"]
        if antigo or [_norm(c) for c in cabecalho[: len(colunas)]] != [_norm(c) for c in colunas]:
            raise ErroPlanilha(
                f"As colunas da aba '{aba}' não conferem. Salve um modelo novo, que começa com: {', '.join(colunas)}."
            )
        # Em turmas, mantém as colunas sem nome para acusar números digitados nelas.
        if aba == ABA_PROFESSORES:
            while cabecalho and not cabecalho[-1]:
                cabecalho.pop()
        total = len(cabecalho)
        dados = []
        for numero, linha in enumerate(linhas, start=2):
            valores = [_texto(v) for v in linha[:total]]
            valores += [""] * (total - len(valores))
            if any(valores):
                dados.append((numero, valores))
        if not dados:
            raise ErroPlanilha(f"A aba '{aba}' está vazia.")
        return aba, cabecalho[:total], dados

    raise ErroPlanilha(
        "Esta planilha não é um dos modelos do CEEP Horário. "
        "Para arquivos em outros formatos, use o botão 'Importar Excel / PDF (IA)'."
    )


# ----------------------------------------------------------------------
# PROFESSORES
# ----------------------------------------------------------------------
def _mapa_dias() -> dict[str, int]:
    mapa: dict[str, int] = {}
    for indice, nome, curto in DIAS_SEMANA:
        for chave in (curto, nome, nome.split("-")[0]):
            mapa[_norm(chave)] = indice
    return mapa


def _disponibilidade_total(turno: Turno, dias: list[int]) -> dict[int, list[int]]:
    return {d: list(range(1, turno.aulas_no_dia(d) + 1)) for d in turno.dias_semana if d in dias}


def _importar_professores(db: Database, cabecalho: list[str], linhas: list[tuple[int, list[str]]]) -> str:
    turnos = {_norm(t.nome): t for t in db.list_turnos(only_active=True)}
    turnos_por_id = {t.id: t for t in db.list_turnos()}
    dias_por_nome = _mapa_dias()
    existentes = {_norm(p.nome): p for p in db.list_professores()}

    erros: list[str] = []
    registros = []
    vistos: set[str] = set()

    # Cada coluna extra é um turno ou um dia da semana.
    inicio = len(COLUNAS_PROFESSORES)
    colunas_turno: dict[int, int] = {}
    colunas_dia: dict[int, int] = {}
    for i, titulo in enumerate(cabecalho[inicio:], start=inicio):
        if _norm(titulo) in turnos:
            colunas_turno[i] = turnos[_norm(titulo)].id
        elif _norm(titulo) in dias_por_nome:
            colunas_dia[i] = dias_por_nome[_norm(titulo)]
        else:
            erros.append(f"Coluna '{titulo}' não é um turno ativo nem um dia. Salve um modelo novo.")
    _levantar(erros)

    for numero, valores in linhas:
        nome, apelido, aulas, ranking = valores[:inicio]
        chave = _norm(nome)
        if not nome:
            erros.append(f"Linha {numero}: falta o nome.")
            continue
        if chave in vistos:
            erros.append(f"Linha {numero}: '{nome}' está repetido na planilha.")
        vistos.add(chave)

        carga = _inteiro(aulas, numero, "Aulas por semana", 1, 80, erros)
        if not aulas and chave not in existentes:
            erros.append(f"Linha {numero}: informe as aulas por semana de '{nome}'.")
        posicao = _inteiro(ranking, numero, "Ranking", RANKING_MIN, RANKING_MAX, erros)

        marcadas = set()
        for i in (*colunas_turno, *colunas_dia):
            marca = _norm(valores[i])
            if marca in ("x", "sim", "s", "1"):
                marcadas.add(i)
            elif marca not in ("", "nao", "n", "0", "-"):
                erros.append(f"Linha {numero}: em '{cabecalho[i]}', marque X ou deixe vazio.")
        ids_turnos = [t for i, t in colunas_turno.items() if i in marcadas]
        dias = [d for i, d in colunas_dia.items() if i in marcadas]
        registros.append((chave, nome, apelido, carga, sorted(set(ids_turnos)), sorted(set(dias)), posicao))

    _levantar(erros)

    rankings = {p.ranking for p in existentes.values()} | {r[6] for r in registros if r[6] is not None}
    cores = [p.cor for p in existentes.values()]
    novos = atualizados = 0
    for chave, nome, apelido, carga, ids_turnos, dias, posicao in registros:
        prof = existentes.get(chave)
        if prof is None:
            if posicao is None:
                posicao = next((r for r in range(RANKING_MIN, RANKING_MAX + 1) if r not in rankings), RANKING_MAX)
                rankings.add(posicao)
            ids_turnos = ids_turnos or [t.id for t in turnos.values()]
            dias = dias or [0, 1, 2, 3, 4]
            cores.append(proxima_cor(cores))
            db.save_professor(
                Professor(
                    id=None,
                    nome=nome,
                    apelido=apelido or " ".join(nome.split()[:2]),
                    carga_horaria=carga,
                    cor=cores[-1],
                    ranking=posicao,
                    dias_trabalho=dias,
                    turnos_trabalho=ids_turnos,
                    disponibilidade={i: _disponibilidade_total(turnos_por_id[i], dias) for i in ids_turnos},
                )
            )
            novos += 1
            continue

        prof.apelido = apelido or prof.apelido
        prof.carga_horaria = carga or prof.carga_horaria
        prof.ranking = posicao or prof.ranking
        novos_turnos = ids_turnos or prof.turnos_trabalho
        novos_dias = dias or prof.dias_trabalho
        if novos_turnos != prof.turnos_trabalho or novos_dias != prof.dias_trabalho:
            _ajustar_disponibilidade(prof, turnos_por_id, novos_turnos, novos_dias)
        db.save_professor(prof)
        atualizados += 1

    return f"Professores novos: {novos}\nProfessores atualizados: {atualizados}"


def _ajustar_disponibilidade(
    prof: Professor, turnos: dict[int, Turno], novos_turnos: list[int], novos_dias: list[int]
) -> None:
    """Troca turnos/dias preservando o que já estava marcado na matriz do professor."""
    disponibilidade = {}
    for turno_id in novos_turnos:
        completa = _disponibilidade_total(turnos[turno_id], novos_dias)
        atual = prof.disponibilidade.get(turno_id)
        if atual is not None and turno_id in prof.turnos_trabalho:
            for dia in completa:
                if dia in prof.dias_trabalho:
                    completa[dia] = atual.get(dia, [])
        disponibilidade[turno_id] = completa
    prof.disponibilidade = disponibilidade
    prof.preferencias = {
        t: {d: [a for a in aulas if a in disponibilidade[t].get(d, [])] for d, aulas in mapa.items()}
        for t, mapa in prof.preferencias.items()
        if t in disponibilidade
    }
    if prof.turnos_atuacao_permitidos:
        prof.turnos_atuacao_permitidos = list(novos_turnos)
    prof.turnos_trabalho = list(novos_turnos)
    prof.dias_trabalho = list(novos_dias)


# ----------------------------------------------------------------------
# TURMAS E DISCIPLINAS
# ----------------------------------------------------------------------
def _importar_turmas(db: Database, cabecalho: list[str], linhas: list[tuple[int, list[str]]]) -> str:
    turnos = {_norm(t.nome): t for t in db.list_turnos(only_active=True)}
    turnos_por_id = {t.id: t for t in db.list_turnos()}
    turmas = {_norm(t.nome): t for t in db.list_turmas()}
    inicio = len(COLUNAS_TURMAS)

    erros: list[str] = []
    vistas: set[str] = set()
    colunas: set[str] = set()
    for i, titulo in enumerate(cabecalho[inicio:], start=inicio):
        if not titulo:
            if any(valores[i] for _, valores in linhas):
                erros.append(f"Coluna {get_column_letter(i + 1)}: há números, mas falta o nome da disciplina.")
        elif _norm(titulo) in colunas:
            erros.append(f"A disciplina '{titulo}' aparece em duas colunas.")
        colunas.add(_norm(titulo))

    registros = []
    for numero, valores in linhas:
        nome_turma, turno_txt = valores[:inicio]
        if not nome_turma:
            erros.append(f"Linha {numero}: falta o nome da turma.")
            continue
        if _norm(nome_turma) in vistas:
            erros.append(f"Linha {numero}: a turma '{nome_turma}' está repetida. Use uma linha por turma.")
        vistas.add(_norm(nome_turma))

        existente = turmas.get(_norm(nome_turma))
        turno = turnos.get(_norm(turno_txt))
        if not turno_txt and existente:
            turno = turnos_por_id[existente.turno_id]
        if turno is None:
            erros.append(f"Linha {numero}: informe um turno ativo para a turma '{nome_turma}'.")
        elif existente and existente.turno_id != turno.id:
            erros.append(f"Linha {numero}: a turma '{nome_turma}' já está cadastrada em outro turno.")

        disciplinas = []
        for i, titulo in enumerate(cabecalho[inicio:], start=inicio):
            if titulo and valores[i] not in ("", "0", "-"):
                quantidade = _inteiro(valores[i], numero, titulo, 1, 40, erros)
                disciplinas.append((titulo, quantidade))
        registros.append((nome_turma, turno, disciplinas))

    _levantar(erros)

    turmas_novas = discs_novas = discs_atualizadas = 0
    aulas_a_refazer: set[int] = set()
    for nome_turma, turno, disciplinas in registros:
        turma = turmas.get(_norm(nome_turma))
        if turma is None:
            turma = Turma(id=None, nome=nome_turma, turno_id=turno.id)
            turma.id = db.save_turma(turma)
            turmas_novas += 1

        atuais = {_norm(d.nome): d for d in db.list_disciplinas(turma_id=turma.id)}
        for disciplina, quantidade in disciplinas:
            existente = atuais.get(_norm(disciplina))
            if existente is None:
                db.save_disciplina(
                    TurmaDisciplina(
                        id=None,
                        turma_id=turma.id,
                        nome=disciplina,
                        aulas_semanais=quantidade,
                        professor_id=None,
                        priorizar_geminacao=quantidade >= 2,
                        max_aulas_dia=2,
                    )
                )
                discs_novas += 1
            elif existente.aulas_semanais != quantidade:
                if quantidade < existente.aulas_semanais:
                    aulas_a_refazer.add(existente.id)
                existente.aulas_semanais = quantidade
                db.save_disciplina(existente)
                discs_atualizadas += 1

    resumo = (
        f"Turmas novas: {turmas_novas}\nDisciplinas novas: {discs_novas}\n"
        f"Disciplinas atualizadas: {discs_atualizadas}"
    )
    if discs_novas:
        resumo += "\n\nEscolha os professores na aba 3. Turmas e Disciplinas."
    horario = db.list_horario()
    mantidas = [s for s in horario if s.disciplina_id not in aulas_a_refazer]
    if len(mantidas) != len(horario):
        db.replace_horario(mantidas)
        resumo += "\n\nAlgumas aulas saíram do horário porque mudaram. Gere o horário novamente."
    return resumo


# ----------------------------------------------------------------------
# ENTRADA PRINCIPAL
# ----------------------------------------------------------------------
def _levantar(erros: list[str]) -> None:
    if not erros:
        return
    mostrados = erros[:15]
    if len(erros) > len(mostrados):
        mostrados.append(f"... e mais {len(erros) - len(mostrados)} problema(s).")
    raise ErroPlanilha("\n".join(mostrados))


def importar_planilha(db: Database, path: str | Path) -> tuple[str, Path | None]:
    """Importa um modelo preenchido. Retorna (resumo, cópia dos dados anteriores, se havia algum)."""
    respostas = _ler_respostas(path)
    if respostas is None:
        aba, cabecalho, linhas = _ler_linhas(path)
        preferidos: dict[str, set[int]] = {}
    else:
        aba = ABA_PROFESSORES
        cabecalho, linhas, preferidos = respostas
    copia = db.salvar_copia_seguranca("antes_da_planilha")
    try:
        if aba == ABA_PROFESSORES:
            resumo = _importar_professores(db, cabecalho, linhas)
            _marcar_preferencias(db, preferidos)
            return resumo, copia
        return _importar_turmas(db, cabecalho, linhas), copia
    except ErroPlanilha:
        raise
    except Exception:
        if copia is not None:
            db.import_backup_json(copia)  # falha no meio da gravação: volta ao estado anterior
        raise
