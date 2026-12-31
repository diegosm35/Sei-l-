"""Estilo visual (QSS) moderno, limpo e legível para o CEEP Horário."""

from __future__ import annotations


APP_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #F1F5F9;
    color: #0F172A;
    font-family: "Segoe UI", "Inter", Arial, sans-serif;
    font-size: 10pt;
}

/* Cabeçalho Superior */
QFrame#TopHeader {
    background-color: #0F172A;
    border-bottom: 3px solid #2563EB;
}
QLabel#BrandTitle {
    color: #FFFFFF;
    font-size: 16pt;
    font-weight: 700;
    background: transparent;
}
QLabel#BrandSubtitle {
    color: #94A3B8;
    font-size: 9.5pt;
    background: transparent;
}
QPushButton#HeaderBtn {
    background-color: #1E293B;
    color: #E2E8F0;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 600;
    font-size: 9pt;
}
QPushButton#HeaderBtn:hover {
    background-color: #334155;
    color: #FFFFFF;
}
QPushButton#HeaderAccentBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 600;
    font-size: 9pt;
}
QPushButton#HeaderAccentBtn:hover {
    background-color: #1D4ED8;
}

/* Abas Principais */
QTabWidget#MainTabs::pane {
    border: none;
    background-color: #F1F5F9;
}
QTabWidget#MainTabs > QTabBar::tab {
    background-color: #E2E8F0;
    color: #334155;
    padding: 11px 20px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    font-weight: 600;
    font-size: 10pt;
}
QTabWidget#MainTabs > QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #1D4ED8;
    border-bottom: 3px solid #2563EB;
}
QTabWidget#MainTabs > QTabBar::tab:hover:!selected {
    background-color: #CBD5E1;
}

/* Cards */
QFrame#Card {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}
QFrame#SubCard {
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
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
    color: #0F172A;
    background: transparent;
}
QLabel#SubTitle {
    font-size: 9.5pt;
    color: #475569;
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
    background-color: #DBEAFE;
    color: #1E40AF;
    border: 1px solid #93C5FD;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: 700;
    font-size: 9pt;
}

/* Inputs */
QLineEdit, QSpinBox, QComboBox, QTimeEdit {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 6px 10px;
    min-height: 20px;
    color: #0F172A;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QTimeEdit:focus {
    border: 2px solid #2563EB;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}

/* Botões */
QPushButton {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #F8FAFC;
    border-color: #94A3B8;
}
QPushButton:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}
QPushButton#PrimaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
}
QPushButton#PrimaryBtn:hover {
    background-color: #1D4ED8;
}
QPushButton#SuccessBtn {
    background-color: #059669;
    color: #FFFFFF;
    border: none;
}
QPushButton#SuccessBtn:hover {
    background-color: #047857;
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
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 10px 22px;
    font-size: 11pt;
    font-weight: 700;
}
QPushButton#GenerateBtn:hover {
    background-color: #1D4ED8;
}

/* Listas e Tabelas */
QListWidget {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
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
    background-color: #DBEAFE;
    color: #1E3A8A;
    font-weight: 700;
}
QListWidget::item:hover:!selected {
    background-color: #F1F5F9;
}

QTableWidget {
    background-color: #FFFFFF;
    alternate-background-color: #F8FAFC;
    gridline-color: #E2E8F0;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    selection-background-color: #DBEAFE;
    selection-color: #0F172A;
}
QHeaderView::section {
    background-color: #F1F5F9;
    color: #334155;
    padding: 7px 8px;
    border: none;
    border-right: 1px solid #E2E8F0;
    border-bottom: 2px solid #CBD5E1;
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
    border: 1px solid #94A3B8;
    background-color: #FFFFFF;
}
QCheckBox::indicator:checked {
    background-color: #2563EB;
    border-color: #2563EB;
}

QGroupBox {
    font-weight: 700;
    color: #1E293B;
    border: 1px solid #E2E8F0;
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
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    background-color: #E2E8F0;
    text-align: center;
    height: 18px;
}
QProgressBar::chunk {
    background-color: #2563EB;
    border-radius: 5px;
}
"""
