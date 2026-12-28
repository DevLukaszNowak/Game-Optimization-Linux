"""Language selection for text produced by the remaster services.

QML strings use Qt catalogs.  The remaster workers also build progress and report
text in Python, so they use this deliberately small process-wide hook.  Jobs run
serially and the application language is process-wide as well.
"""

from __future__ import annotations

import re
from typing import Any

from .remaster_english import TEMPLATES

_language = "en"


def set_language(language: str) -> None:
    global _language
    _language = "pl" if str(language).casefold().startswith("pl") else "en"


def current_language() -> str:
    return _language


def say(english: str, polish: str) -> str:
    """Return Polish only for the Polish UI; Spanish deliberately uses English."""

    return polish if _language == "pl" else english


_EXACT = {
    "Remaster tekstur tej gry nie jest jeszcze obsługiwany": "Texture remastering is not supported for this game yet.",
    "Zeskanuj grę lub przygotuj próbkę do podglądu.": "Scan the game or prepare a sample to preview it.",
    "Próbka tekstury z klasycznej mapy BSP.": "A texture sample from a classic BSP map.",
    "Próbka zostanie zapisana jako osobny mod Cyberpunka 2077.": "The sample will be saved as a separate Cyberpunk 2077 mod.",
    "Sprawdzanie instalacji…": "Checking the installation…",
    "Konfigurowanie WolvenKit…": "Setting up WolvenKit…",
    "Przygotowywanie próbki…": "Preparing the sample…",
    "Szukanie archiwów GTA IV…": "Looking for GTA IV archives…",
    "Sprawdzanie miejsca na dysku…": "Checking disk space…",
    "Odczytywanie indeksów IMG…": "Reading IMG indexes…",
    "Porównywanie plików z kopiami…": "Comparing files with backups…",
    "Weryfikowanie plików GTA IV…": "Verifying GTA IV files…",
    "Anulowanie…": "Cancelling…",
    "Przywracanie oryginału…": "Restoring the original…",
    "Instalowanie próbki…": "Installing the sample…",
    "Próbka jest zainstalowana. Możesz ją cofnąć.": "The sample is installed. You can undo it.",
    "Zakończono diagnostykę IMG bez zmiany plików gry.": "IMG diagnostics finished without changing game files.",
    "Skan zakończony. Pliki gry pozostały bez zmian.": "The scan finished. Game files were not changed.",
    "Próbka jest gotowa do podglądu.": "The sample is ready to preview.",
    "Próbka jest zainstalowana.": "The sample is installed.",
    "Oryginalna tekstura została przywrócona.": "The original texture was restored.",
    "Operacja została anulowana.": "The operation was cancelled.",
    "Operacja remasteringu nie powiodła się.": "The remaster operation failed.",
    "Wynik jest gotowy.": "The result is ready.",
    "Remaster jest zainstalowany.": "The remaster is installed.",
    "Instalację przerwano. Cofnij remaster, aby odtworzyć pliki.": "Installation was interrupted. Undo the remaster to restore the files.",
    "Dokończ cofanie remasteru.": "Finish undoing the remaster.",
    "Wybierz skalę 2× lub 4×.": "Choose 2× or 4× scale.",
    "Przed skanem cofnij poprzednią instalację.": "Undo the previous installation before scanning.",
    "Zeskanuj instalację GTA IV ponownie.": "Scan the GTA IV installation again.",
    "Stan instalacji zmienił się. Odśwież widok gry.": "The installation state changed. Refresh the game view.",
    "Inna operacja GTA IV jest w toku.": "Another GTA IV operation is in progress.",
    "Cofnięto cały remaster GTA IV.": "The full GTA IV remaster was undone.",
    "Nie znaleziono archiwów map.": "No map archives were found.",
    "Podgląd filtra CPU powstał w pamięci. Pliki gry pozostają bez zmian.": "The CPU filter preview was created in memory. Game files remain unchanged.",
    "Nie potwierdzono fasady pralni w brook_s3.img. Brak podglądu z tej instalacji.": "The laundromat facade was not confirmed in brook_s3.img. This installation has no preview.",
    "Brak czytelnego indeksu IMG3.": "No readable IMG3 index.",
    "Najpierw cofnij zainstalowaną próbkę.": "Undo the installed sample first.",
    "Najpierw przygotuj próbkę Cyberpunka.": "Prepare a Cyberpunk sample first.",
    "Cofnij zainstalowaną próbkę przed przygotowaniem kolejnej.": "Undo the installed sample before preparing another one.",
    "Podnieś limit rozmiaru. Tekstura już osiąga wybrany limit.": "Raise the size limit. The texture already reaches the selected limit.",
    "Skalowanie tekstury…": "Scaling the texture…",
    "Odczyt tekstury z mapy BSP…": "Reading the texture from the BSP map…",
    "Sprawdzanie WolvenKit i archiwów Cyberpunka…": "Checking WolvenKit and Cyberpunk archives…",
    "Skalowanie tekstury koloru…": "Scaling the color texture…",
    "Kodowanie pliku XBM…": "Encoding the XBM file…",
    "Pakowanie osobnego moda Cyberpunka…": "Packing a separate Cyberpunk mod…",
    "Pobieranie WolvenKit CLI…": "Downloading WolvenKit CLI…",
    "Pobieranie środowiska .NET…": "Downloading the .NET runtime…",
    "Rozpakowywanie narzędzia…": "Unpacking the tool…",
    "Sprawdzanie wersji WolvenKit CLI…": "Checking the WolvenKit CLI version…",
    "mapy normalnych i wypukłości": "normal and bump maps",
    "maski i mapy pomocnicze": "masks and auxiliary maps",
    "nierozpoznane przeznaczenie": "unrecognized purpose",
    "powtórzony wpis": "duplicate entry",
    "osiągnięty limit 4096 px": "4096 px limit reached",
    "przekroczony limit stron RSC5": "RSC5 page limit exceeded",
    "różne zastosowania w materiałach": "different material uses",
    "błąd podglądu": "preview error",
    "błąd odczytu": "read error",
    "konflikt ścieżki lub dowiązania": "path or symlink conflict",
    "niedostępny": "unavailable",
    "Księżyc nad Hove Beach. Po pierwszej misji wyjdź z mieszkania Romana na Mohawk Avenue i spójrz w niebo przy bezchmurnej nocy.": "The Moon above Hove Beach. After the first mission, leave Roman's apartment on Mohawk Avenue and look at the sky on a clear night.",
    "Czerwony napis PERESTROIKA nad wejściem do klubu na Tulsa Street, między Mohawk Avenue a Oneida Avenue w Hove Beach (Broker).": "The red PERESTROIKA sign above the club entrance on Tulsa Street, between Mohawk Avenue and Oneida Avenue in Hove Beach (Broker).",
    "Metalowa roleta z modelu budynku klubu Perestroika przy Tulsa Street w Hove Beach.": "The metal shutter on the Perestroika club building model on Tulsa Street in Hove Beach.",
    "Posadzka na mapie E1M1 (The Slipgate Complex).": "Floor on the E1M1 map (The Slipgate Complex).",
    "Skały na mapie LQ_E0M1 (Baseless Base Banter).": "Rocks on the LQ_E0M1 map (Baseless Base Banter).",
    "W samochodzie zmień stację radiową i porównaj jej logo z miniaturą.": "In a car, change the radio station and compare its logo with the thumbnail.",
    "Pliki nie wskazują dokładnego miejsca. Porównaj ten wzór z obrazem w grze.": "The files do not identify an exact location. Compare this pattern with the image in the game.",
}

_REPLACEMENTS = (
    ("ok. ", "approx. "), (" min ", " min "),
    ("Skanowanie plików", "Scanning files"), ("Ulepszanie tekstur", "Improving textures"),
    ("Sprawdzanie plików", "Checking files"), ("Instalowanie", "Installing"),
    ("Cofanie zmian", "Undoing changes"), ("Odczyt raportu", "Reading report"),
    ("Diagnostyka IMG", "IMG diagnostics"),
    ("Pominięte tekstury", "Skipped textures"), ("Poza licznikiem", "Outside the count"),
    ("mapy normalnych i wypukłości", "normal and bump maps"),
    ("maski i mapy pomocnicze", "masks and auxiliary maps"),
    ("nierozpoznane przeznaczenie", "unrecognized purpose"),
    ("powtórzony wpis", "duplicate entry"),
    ("osiągnięty limit 4096 px", "4096 px limit reached"),
    ("przekroczony limit stron RSC5", "RSC5 page limit exceeded"),
    ("tekstur można ulepszyć", "textures can be improved"),
    ("pliki do zmiany", "files to change"), ("Na wynik i kopie do", "Result and backups up to"),
    ("na dysku gry dodatkowo do", "additional game-disk space up to"),
    ("Archiwa map", "Map archives"), ("odczytane indeksy", "indexes read"),
    ("Tekstury do ulepszenia w IMG", "Textures to improve in IMG"),
    ("Razem do ulepszenia przy", "Total to improve at"), ("tekstur", "textures"),
    ("Grafiki radia", "Radio graphics"), ("Rozpoznane tekstury otoczenia", "Recognized environment textures"),
    ("w tym w IMG map", "including in map IMG files"),
    ("Nieznane wcześniej tekstury zakwalifikowane dzięki materiałom modeli", "Previously unknown textures selected using model materials"),
    ("Pominięte katalogi, dowiązania i błędy przejścia", "Skipped directories, symlinks and traversal errors"),
    ("Nagłówki IMG", "IMG headers"), ("Odrzucone tekstury", "Rejected textures"),
    ("Pominięte pliki i zasoby", "Skipped files and resources"),
    ("Potwierdzone zapisy tekstur", "Confirmed texture writes"),
    ("Potwierdzono zapis", "Confirmed writing"), ("wybranych tekstur", "selected textures"),
    ("Archiwa IMG", "IMG archives"), ("IMG pominięte w całości", "IMG files skipped entirely"),
    ("IMG z odczytanymi teksturami", "IMG files with readable textures"),
    ("Pominięte zasoby WTD i WDR", "Skipped WTD and WDR resources"),
    ("Inne typy wpisów IMG, poza licznikiem tekstur", "Other IMG entry types outside the texture count"),
    ("Pozostałe pominięcia", "Other skipped items"),
    ("Brak zapisanej skali. Do oceny limitów przyjęto 2×.", "No saved scale. 2× was used to assess limits."),
    ("Instalacja lub cofanie nie zostały zakończone. Raport pokazuje aktualny stan plików.", "Installation or undoing did not finish. The report shows the current file state."),
    ("Nie udało się potwierdzić całego wyniku ze skanu.", "The full scan result could not be confirmed."),
)

_LETTERS = re.compile("[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")
_PATTERNS = [
    (re.compile("(.+?)".join(map(re.escape, polish.split("{}"))), re.DOTALL), english)
    for polish, english in sorted(TEMPLATES.items(), key=lambda pair: -len(pair[0]))
]


def translate(text: str) -> str:
    """Translate service text for the active UI, preserving paths and numbers."""

    value = str(text)
    # a name or a path has no spaces to speak of; dictionary words of one part are exact
    if _language == "pl" or not value or (" " not in value and value not in _EXACT):
        return value
    if "\n" in value:
        return "\n".join(translate(line) for line in value.split("\n"))
    if (text := value.strip()) != value:
        return value.replace(text, translate(text), 1) if text else value
    exact = _EXACT.get(value) or TEMPLATES.get(value)
    if exact is not None:
        return say(exact, value)
    match = re.fullmatch(r"(\d+) z (\d+) tekstur można ulepszyć", value)
    if match:
        return say(f"{match[1]} of {match[2]} textures can be improved", value)
    match = re.fullmatch(
        r"Skala (\d+)× · pliki do zmiany: (\d+)\. Na wynik i kopie do (.+), "
        r"na dysku gry dodatkowo do (.+)\.", value)
    if match:
        return say(
            f"Scale {match[1]}× · files to change: {match[2]}. "
            f"Result and backups up to {match[3]}; additional game-disk space up to {match[4]}.",
            value,
        )
    for pattern, english in _PATTERNS:
        match = pattern.fullmatch(value)
        # a value never holds a whole sentence, only the text in front of a closing remark does
        if match and (english.startswith("{} ") or not any(". " in part for part in match.groups())):
            return english.format(*map(translate, match.groups()))
    for separator in (" · ", " — "):
        if separator in value:
            return separator.join(map(translate, value.split(separator)))
    sentences = re.split(r"(?<=[.!?]) (?=[A-ZĄĆĘŁŃÓŚŹŻ])", value)
    if len(sentences) > 1:
        translated = " ".join(map(translate, sentences))
        if not _LETTERS.search(translated):
            return translated
    translated = value
    for polish, english in _REPLACEMENTS:
        translated = translated.replace(polish, english)
    # An unknown message stays as it is: the reason matters more than its language.
    return value if _LETTERS.search(translated) else re.sub(r"(\d+) s\b", r"\1 sec", translated)


def localize(value: Any) -> Any:
    """Recursively localize user-visible service result dictionaries."""

    if isinstance(value, str):
        return translate(value)
    if isinstance(value, dict):
        return {key: localize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [localize(item) for item in value]
    if isinstance(value, tuple):
        return tuple(localize(item) for item in value)
    return value


__all__ = ["localize", "say", "set_language", "translate"]
