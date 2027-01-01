"""Estilo visual (QSS) moderno, limpo e legível para o CEEP Horário."""

from __future__ import annotations


APP_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #F6F4EF;
    color: #16233A;
    font-family: "Segoe UI", "Inter", Arial, sans-serif;
    font-size: 10pt;
}

/* Menu lateral */
QFrame#Rail {
    background-color: #122033;
}
QFrame#Rail QLabel#BrandTitle {
    color: #FFFFFF;
    font-family: "Bahnschrift", "Segoe UI";
    font-size: 15pt;
    font-weight: 600;
}
QFrame#Rail QLabel#BrandSubtitle {
    color: #8D9BB3;
    font-size: 8.5pt;
}
QPushButton#NavBtn {
    background-color: transparent;
    color: #C9D3E3;
    border: none;
    border-radius: 10px;
    padding: 10px;
    text-align: left;
    font-weight: 500;
}
QPushButton#NavBtn:hover {
    background-color: #1C2E48;
}
QPushButton#NavBtn:checked {
    background-color: #FFFFFF;
    color: #16233A;
    font-weight: 700;
}
QPushButton#RailBtn {
    background-color: transparent;
    color: #DBE3F0;
    border: 1px solid #33466A;
    border-radius: 9px;
    padding: 7px 10px;
    text-align: left;
    font-size: 9pt;
}
QPushButton#RailBtn:hover {
    background-color: #1C2E48;
}
QLabel#PageTitle {
    font-family: "Bahnschrift", "Segoe UI";
    font-size: 20pt;
    font-weight: 600;
    color: #16233A;
}
QLabel#PageSubtitle {
    color: #7C879C;
}
QTabWidget#MainTabs::pane {
    border: none;
}

/* Cards */
QFrame#Card {
    background-color: #FFFFFF;
    border: 1px solid #E4E0D6;
    border-radius: 10px;
}
QFrame#SubCard {
    background-color: #FAF9F6;
    border: 1px solid #E4E0D6;
    border-radius: 8px;
}
QLabel {
    background-color: transparent;
}
QCheckBox {
    background-color: transparent;
}
QLabel#SectionTitle {
    font-size: 12pt;
    font-weight: 700;
    color: #16233A;
    background: transparent;
}
QLabel#SubTitle {
    font-size: 9.5pt;
    color: #4A5873;
    background: transparent;
}
QLabel#BadgeOk {
    background-color: #DCFCE7;
    color: #166534;
    border: 1px solid #86EFAC;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: 700;
    font-size: 9pt;
}
QLabel#BadgeWarn {
    background-color: #FEF3C7;
    color: #92400E;
    border: 1px solid #FCD34D;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: 700;
    font-size: 9pt;
}
QLabel#BadgeError {
    background-color: #FEE2E2;
    color: #991B1B;
    border: 1px solid #FCA5A5;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: 700;
    font-size: 9pt;
}
QLabel#BadgeInfo {
    background-color: #E5F1EF;
    color: #185A56;
    border: 1px solid #B9D8D4;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: 700;
    font-size: 9pt;
}

/* Inputs */
QLineEdit, QSpinBox, QComboBox, QTimeEdit {
    background-color: #FFFFFF;
    border: 1px solid #D6D1C4;
    border-radius: 6px;
    padding: 6px 10px;
    min-height: 20px;
    color: #16233A;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QTimeEdit:focus {
    border: 2px solid #1F6F6A;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}

/* Botões */
QPushButton {
    background-color: #FFFFFF;
    color: #16233A;
    border: 1px solid #D6D1C4;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #FAF9F6;
    border-color: #9AA2B1;
}
QPushButton:disabled {
    background-color: #F6F4EF;
    color: #9AA2B1;
    border-color: #E4E0D6;
}
QPushButton#PrimaryBtn {
    background-color: #1F6F6A;
    color: #FFFFFF;
    border: none;
}
QPushButton#PrimaryBtn:hover {
    background-color: #185A56;
}
QPushButton#SuccessBtn {
    background-color: #1F6F6A;
    color: #FFFFFF;
    border: none;
}
QPushButton#SuccessBtn:hover {
    background-color: #185A56;
}
QPushButton#DangerBtn {
    background-color: #FFFFFF;
    color: #DC2626;
    border: 1px solid #FCA5A5;
}
QPushButton#DangerBtn:hover {
    background-color: #FEF2F2;
}
QPushButton#GenerateBtn {
    background-color: #1F6F6A;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 10px 22px;
    font-size: 11pt;
    font-weight: 700;
}
QPushButton#GenerateBtn:hover {
    background-color: #185A56;
}

/* Listas e Tabelas */
QListWidget {
    background-color: #FFFFFF;
    border: 1px solid #D6D1C4;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}
QListWidget::item {
    padding: 8px 10px;
    border-radius: 6px;
    margin: 2px 0px;
}
QListWidget::item:selected {
    background-color: #E5F1EF;
    color: #16233A;
    font-weight: 700;
}
QListWidget::item:hover:!selected {
    background-color: #F6F4EF;
}

QTableWidget {
    background-color: #FFFFFF;
    alternate-background-color: #FAF9F6;
    gridline-color: #E4E0D6;
    border: 1px solid #D6D1C4;
    border-radius: 8px;
    selection-background-color: #E5F1EF;
    selection-color: #16233A;
}
QHeaderView::section {
    background-color: #F6F4EF;
    color: #4A5873;
    padding: 7px 8px;
    border: none;
    border-right: 1px solid #E4E0D6;
    border-bottom: 2px solid #D6D1C4;
    font-weight: 700;
    font-size: 9pt;
}

QCheckBox {
    spacing: 6px;
    font-weight: 500;
}
QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid #9AA2B1;
    background-color: #FFFFFF;
}
QCheckBox::indicator:checked {
    background-color: #1F6F6A;
    border-color: #1F6F6A;
}

QGroupBox {
    font-weight: 700;
    color: #16233A;
    border: 1px solid #E4E0D6;
    border-radius: 8px;
    margin-top: 10px;
    padding-top: 10px;
    background-color: #FFFFFF;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    background-color: #FFFFFF;
}

QProgressBar {
    border: 1px solid #D6D1C4;
    border-radius: 6px;
    background-color: #E4E0D6;
    text-align: center;
    height: 18px;
}
QProgressBar::chunk {
    background-color: #1F6F6A;
    border-radius: 5px;
}
"""
