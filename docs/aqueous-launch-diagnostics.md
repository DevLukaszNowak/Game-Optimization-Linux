# Diagnostyka startu Aqueous przez Steam

Użyj Flatpaka Game-Optimization-Linux z obsługą tego raportu, natywnego Steama i aktualnego profilu Cyberpunka 2077 z włączonym Aqueous. Jeśli porównujesz dwie próby na Fedorze z rzeczywistym GPU, zachowaj bieżące opcje startowe Steama i profile gry oraz użyj tej samej sesji graficznej.

1. Utwórz plik włączający raport w katalogu gry. Ta ścieżka dotyczy pełnego Flatpaka stable i AppID `1091500`.

   ```sh
   profile="$HOME/.var/app/io.github.DevVoidPL.GameOptimizationLinux/config/game-optimization-linux/games/1091500"
   test -f "$profile/scope.json" && touch "$profile/scope-launch-diagnostics.enabled"
   ```

2. Naciśnij **Graj** w Steamie jak zwykle. Poczekaj na błąd lub zamknij grę po potwierdzeniu obrazu. Po zakończeniu runner dopisze sumy kontrolne zaobserwowanych bibliotek.

3. Odczytaj raport poleceniem poniżej. Sprawdź `recordedAt`, aby potwierdzić, że pochodzi z bieżącej próby. Każde uruchomienie z włączoną diagnostyką zastępuje plik. Zachowaj osobną kopię każdej porównywanej próby.

   ```sh
   python3 -m json.tool "$profile/scope-launch-diagnostics.json"
   ```

4. Wyłącz zapis kolejnych raportów.

   ```sh
   rm "$profile/scope-launch-diagnostics.enabled"
   ```

Raport ma uprawnienia `0600`. Obejmuje ścieżkę i SHA-256 wybranego Aqueous, argumenty kompozytora z zastępczą wartością dla polecenia gry, wybrane zmienne przekazane Aqueous po izolacji Steam Overlay, wygenerowane reguły i ustawienia wyjścia oraz etapy startu. Ścieżki mogą zawierać nazwę użytkownika. Przy ręcznie nadpisanej konfiguracji Aqueous raport pokaże wskazaną ścieżkę. Do JSON trafia treść wyłącznie TOML wygenerowanego dla tej sesji przez Game-Optimization-Linux.

`openRenderNodes` i `mappedLibraries` pochodzą z próbek `/proc` z początku startu. Przy natychmiastowym zakończeniu lub braku dostępu listy mogą być puste. `renderNodesInLog` zawiera węzły wymienione w logu, a `presentationFailures` rozpoznane błędy inicjalizacji wyjść zagnieżdżonych. Raport odczytuje sumę biblioteki pod jej ścieżką po zakończeniu procesu i wymaga zgodności urządzenia oraz inode z zaobserwowanym mapowaniem. Pusta suma oznacza, że pliku nie można było tak zweryfikować.

Przy porównaniu uruchomień zwróć uwagę na `AQUEOUS_VULKAN_PRESENTATION`, `AQUEOUS_RENDER_GPU_PREFERENCE`, `WLR_RENDER_DRM_DEVICE`, wskazane pliki konfiguracji, sumy binarki i bibliotek oraz `presentationFailures`. Wejście na ten sam węzeł DRM potwierdza użycie urządzenia, a dopiero stan kompozytora i komunikaty inicjalizacji pokazują wynik tworzenia wyjścia. W Aqueous 1.2.1 błąd `PresentationCopyUnavailable` oznacza nieudaną próbę włączenia kopiowania, gdy wymusza je ustawienie `copy` lub wymaga go renderer. [Kod Aqueous 1.2.1](https://github.com/Seafoam-Labs/Aqueous/blob/0c0dc7635c51ff2c95aacf26e33c09bf2a4fd5bb/compositor/aqueous/render/Presentation.zig)
