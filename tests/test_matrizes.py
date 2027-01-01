from ceep_horario.database import Database
from ceep_horario.matrizes import ler_matriz


def _pdf_matriz(path):
    from pymupdf import Document

    linhas = [
        ["CATEGORIAS", "COMPONENTE CURRICULAR", "1ª SÉRIE", "", "2ª SÉRIE", ""],
        ["", "", "SEMANAL", "ANUAL", "SEMANAL", "ANUAL"],
        ["FGB", "Matematica", "2", "80", "3", "120"],
        ["FGB", "Manutencao Produtiva Total", "1", "40", "0", "0"],
        ["TOTAL FGB", "", "3", "120", "3", "120"],
    ]
    larguras = [90, 180, 60, 50, 60, 50]
    doc = Document()
    pagina = doc.new_page()
    pagina.insert_text((40, 40), "CURSO TECNICO: MEIO AMBIENTE - CH 1200")
    y = 60
    for linha in linhas:
        x = 40
        for texto, largura in zip(linha, larguras):
            pagina.draw_rect((x, y, x + largura, y + 20))
            pagina.insert_text((x + 3, y + 14), texto, fontsize=8)
            x += largura
        y += 20
    doc.save(str(path))


def test_le_matriz_guarda_e_exporta(tmp_path):
    pdf = tmp_path / "MEIO AMBIENTE - PARCIAL.pdf"
    _pdf_matriz(pdf)

    matriz = ler_matriz(pdf)
    assert matriz.nome == "Meio Ambiente (Tempo Parcial)"
    assert matriz.series == ["1ª Série", "2ª Série"]
    assert matriz.disciplinas_da_serie("1ª Série") == [("Matematica", 2), ("Manutencao Produtiva Total", 1)]
    assert matriz.disciplinas_da_serie("2ª Série") == [("Matematica", 3)]
    assert matriz.avisos == []

    db = Database(tmp_path / "a.db")
    db.salvar_matriz(matriz)
    db.salvar_matriz(matriz)  # reenviar substitui
    db.reset_project()
    assert db.list_matrizes() == [matriz]

    db.export_backup_json(tmp_path / "a.json")
    outro = Database(tmp_path / "b.db")
    outro.import_backup_json(tmp_path / "a.json")
    assert outro.list_matrizes() == [matriz]
