"""The What's New window. Same file in AnkiReword, Animated Background and the launcher."""

from __future__ import annotations

import re

from aqt import colors
from aqt.qt import QDialog, QTextBrowser, QVBoxLayout, QWidget
from aqt.theme import theme_manager

SECTIONS = {"Features": "New", "Bug Fixes": "Fixed"}  # the rest doesn't concern users


def readable(changelog: str) -> str:
    """Keeps what is new and fixed in each release, without the links to the code."""
    text = re.sub(r"\s*\(\[(?:[^()]|\([^()]*\))*\)", "", changelog)
    text = re.sub(r"^---.*?(?=^## |\Z)", "", text, flags=re.M | re.S)
    releases = []
    for release in re.split(r"^(?=## )", text, flags=re.M)[1:]:
        title, *sections = re.split(r"^### ", release, flags=re.M)
        kept = ""
        for name, label in SECTIONS.items():
            for section in sections:
                if section.startswith(name + "\n"):
                    kept += section.replace(name, f"**{label}**", 1)
        if kept and title.startswith("## v"):
            releases.append(title + kept)
    return "".join(releases)


def show_news(parent: QWidget, name: str, changelog: str) -> None:
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"What's New in {name}")
    browser = QTextBrowser()
    browser.setOpenExternalLinks(True)
    text, background = theme_manager.var(colors.FG), theme_manager.var(colors.CANVAS_ELEVATED)
    browser.setStyleSheet(f"QTextBrowser {{ color: {text}; background: {background}; }}")  # not the parent's colors
    browser.setMarkdown(readable(changelog) or "No release notes yet.")
    layout = QVBoxLayout(dialog)
    layout.addWidget(browser)
    dialog.resize(560, 440)
    dialog.open()
